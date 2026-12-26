"""
worker.py
Consumer RabbitMQ yang memproses transaksi dan memotong stok secara atomik di PostgreSQL.
"""
import asyncio
import json
import logging
import signal
from typing import Optional

import aio_pika
import asyncpg
import redis.asyncio as aioredis
from aio_pika.abc import AbstractIncomingMessage

from config import settings

logger = logging.getLogger("worker")

QUEUE_NAME = "transaksi_queue"
STATUS_AKHIR = ("completed", "failed")


async def connect_redis() -> aioredis.Redis:
    """Siapkan klien Redis; kegagalan koneksi hanya dicatat sebagai peringatan."""
    client = aioredis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
    )
    try:
        await client.ping()
        logger.info("Worker terhubung ke Redis.")
    except Exception as exc:
        # Worker tetap boleh memproses transaksi; cache hanya gagal diinvalidasi sementara.
        logger.warning(
            "Redis belum dapat dihubungi (%s); worker tetap berjalan.", exc
        )
    return client


async def invalidate_products_cache(
    redis_client: Optional[aioredis.Redis],
) -> int:
    """Hapus semua key berawalan 'products:*' setelah stok berubah."""
    if redis_client is None:
        return 0
    try:
        keys = [key async for key in redis_client.scan_iter(match="products:*")]
        if not keys:
            return 0
        return int(await redis_client.delete(*keys))
    except Exception as exc:
        # Jangan gagalkan ACK hanya karena cache bermasalah; database sudah commit.
        logger.warning("Gagal menghapus cache produk di Redis: %s", exc)
        return 0


async def process_transaction(
    pool: asyncpg.Pool,
    redis_client: Optional[aioredis.Redis],
    transaction_id: int,
    item_id: int,
    qty: int,
) -> str:
    """Proses satu transaksi dalam satu transaksi PostgreSQL dan kembalikan status hasil."""
    stok_berubah = False
    hasil = "ignored"

    async with pool.acquire() as conn:
        async with conn.transaction():
            # Kunci baris transaksi agar pesan ganda tidak memproses data yang sama.
            trx = await conn.fetchrow(
                "SELECT id, status FROM transactions WHERE id = $1 FOR UPDATE",
                transaction_id,
            )
            if trx is None:
                logger.warning(
                    "Transaksi %s tidak ditemukan; pesan diabaikan.", transaction_id
                )
                return "ignored"
            if trx["status"] in STATUS_AKHIR:
                logger.info(
                    "Transaksi %s sudah berstatus %s; tidak diproses ulang.",
                    transaction_id,
                    trx["status"],
                )
                return "ignored"

            # Tandai processing di dalam transaksi yang sama dengan perubahan stok.
            await conn.execute(
                """
                UPDATE transactions
                SET status = 'processing', updated_at = NOW()
                WHERE id = $1
                """,
                transaction_id,
            )

            # Kunci baris produk agar dua transaksi tidak bisa overselling bersamaan.
            produk = await conn.fetchrow(
                "SELECT stok FROM products WHERE id = $1 FOR UPDATE",
                item_id,
            )
            if produk is None:
                await conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'failed',
                        error_message = $1,
                        updated_at = NOW()
                    WHERE id = $2
                    """,
                    "Produk tidak ditemukan",
                    transaction_id,
                )
                hasil = "failed"
            elif produk["stok"] >= qty:
                await conn.execute(
                    """
                    UPDATE products
                    SET stok = stok - $1, updated_at = NOW()
                    WHERE id = $2
                    """,
                    qty,
                    item_id,
                )
                await conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'completed',
                        error_message = NULL,
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    transaction_id,
                )
                stok_berubah = True
                hasil = "completed"
            else:
                await conn.execute(
                    """
                    UPDATE transactions
                    SET status = 'failed',
                        error_message = $1,
                        updated_at = NOW()
                    WHERE id = $2
                    """,
                    "Stok tidak mencukupi",
                    transaction_id,
                )
                hasil = "failed"

    # Cache dihapus setelah commit agar cache tidak mendahului database.
    if stok_berubah:
        jumlah_key = await invalidate_products_cache(redis_client)
        logger.info(
            "Transaksi %s completed; %s key cache produk dihapus.",
            transaction_id,
            jumlah_key,
        )

    return hasil


async def _safe_nack(message: AbstractIncomingMessage, requeue: bool) -> None:
    """Kirim NACK dengan aman meskipun koneksi RabbitMQ sedang bermasalah."""
    try:
        await message.nack(requeue=requeue)
    except Exception as exc:
        logger.warning("Gagal mengirim NACK (requeue=%s): %s", requeue, exc)


async def handle_message(
    message: AbstractIncomingMessage,
    pool: asyncpg.Pool,
    redis_client: Optional[aioredis.Redis],
) -> None:
    """Validasi payload, proses transaksi, lalu ACK atau NACK pesan RabbitMQ."""
    try:
        payload = json.loads(message.body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("payload harus berupa objek JSON")
        transaction_id = int(payload["transaction_id"])
        item_id = int(payload["item_id"])
        qty = int(payload["qty"])
        if transaction_id < 1 or item_id < 1 or qty < 1:
            raise ValueError("transaction_id, item_id, dan qty harus >= 1")
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        # Payload rusak tidak akan berhasil walau diulang, jadi jangan di-requeue.
        logger.error("Payload RabbitMQ tidak valid (%s); pesan di-NACK.", exc)
        await _safe_nack(message, requeue=False)
        return

    try:
        hasil = await process_transaction(
            pool, redis_client, transaction_id, item_id, qty
        )
    except Exception as exc:
        # Error koneksi/DB sementara: kembalikan pesan ke queue agar tidak hilang.
        logger.warning(
            "Gagal memproses transaksi %s (%s: %s); pesan di-NACK dan di-requeue.",
            transaction_id,
            type(exc).__name__,
            exc,
        )
        await _safe_nack(message, requeue=True)
        return

    try:
        # ACK manual hanya diberikan setelah transaksi PostgreSQL berhasil commit.
        await message.ack()
        logger.info("Transaksi %s: status=%s, pesan di-ACK.", transaction_id, hasil)
    except Exception as exc:
        logger.warning(
            "Gagal ACK transaksi %s (%s: %s); pesan akan di-redeliver otomatis.",
            transaction_id,
            type(exc).__name__,
            exc,
        )


def install_signal_handlers(loop: asyncio.AbstractEventLoop, stop_event: asyncio.Event) -> None:
    """Pasang handler SIGINT/SIGTERM untuk shutdown worker dengan rapi."""

    def request_stop(signum: int) -> None:
        try:
            nama = signal.Signals(signum).name
        except ValueError:
            nama = str(signum)
        logger.info("Sinyal %s diterima; menghentikan worker dengan rapi...", nama)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, request_stop, sig)
        except (NotImplementedError, RuntimeError):
            # Fallback untuk platform yang tidak mendukung add_signal_handler (mis. Windows).
            signal.signal(
                sig,
                lambda signum, frame: loop.call_soon_threadsafe(request_stop, signum),
            )


async def main() -> None:
    """Jalankan worker: siapkan koneksi, konsumsi pesan, dan tangani shutdown."""
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    install_signal_handlers(loop, stop_event)

    pool = await asyncpg.create_pool(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password,
        database=settings.postgres_db,
        min_size=1,
        max_size=5,
        command_timeout=60,
    )
    redis_client = await connect_redis()
    connection = None

    try:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
        channel = await connection.channel()
        # Hanya satu pesan belum di-ACK yang boleh dikirim ke worker ini.
        await channel.set_qos(prefetch_count=1)
        queue = await channel.declare_queue(QUEUE_NAME, durable=True)

        processing_lock = asyncio.Lock()

        async def on_message(message: AbstractIncomingMessage) -> None:
            # Lock menjaga agar pesan berikutnya tidak diproses sebelum pesan ini selesai.
            async with processing_lock:
                await handle_message(message, pool, redis_client)

        consumer_tag = await queue.consume(on_message)
        logger.info(
            "Worker siap mendengarkan queue '%s' (prefetch_count=1).", QUEUE_NAME
        )
        await stop_event.wait()

        logger.info("Menghentikan consumer dan menunggu pesan yang sedang diproses...")
        try:
            await queue.cancel(consumer_tag)
        except Exception as exc:
            logger.warning("Gagal membatalkan consumer: %s", exc)

        # Tunggu handler pesan yang mungkin masih berjalan selesai melakukan ACK/NACK.
        async with processing_lock:
            pass
    finally:
        if connection is not None and not connection.is_closed:
            try:
                await connection.close()
            except Exception as exc:
                logger.warning("Gagal menutup koneksi RabbitMQ: %s", exc)
        try:
            await redis_client.aclose()
        except Exception as exc:
            logger.warning("Gagal menutup koneksi Redis: %s", exc)
        await pool.close()
        logger.info("Worker berhenti.")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker dihentikan.")
