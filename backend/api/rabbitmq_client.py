"""
rabbitmq_client.py
Producer RabbitMQ asinkron untuk mengirim tugas transaksi ke worker.
"""
import json
import logging
from typing import Optional

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractQueue, AbstractRobustConnection

from config import settings

logger = logging.getLogger(__name__)

QUEUE_NAME = "transaksi_queue"

_connection: Optional[AbstractRobustConnection] = None
_channel: Optional[AbstractChannel] = None
_queue: Optional[AbstractQueue] = None


async def connect_rabbitmq() -> None:
    """Buat koneksi robust dan deklarasikan queue durable 'transaksi_queue'."""
    global _connection, _channel, _queue
    if (
        _connection is not None
        and not _connection.is_closed
        and _channel is not None
        and not _channel.is_closed
        and _queue is not None
    ):
        return

    if _connection is not None and not _connection.is_closed:
        try:
            await _connection.close()
        except Exception as exc:
            logger.warning("Gagal menutup koneksi RabbitMQ lama: %s", exc)

    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    try:
        channel = await connection.channel(publisher_confirms=True)
        queue = await channel.declare_queue(QUEUE_NAME, durable=True)
    except Exception:
        await connection.close()
        raise

    _connection = connection
    _channel = channel
    _queue = queue
    logger.info("Terhubung ke RabbitMQ; queue '%s' siap.", QUEUE_NAME)


async def close_rabbitmq() -> None:
    """Tutup koneksi RabbitMQ dengan rapi saat aplikasi berhenti."""
    global _connection, _channel, _queue
    if _connection is not None:
        try:
            if not _connection.is_closed:
                await _connection.close()
        except Exception as exc:
            logger.warning("Gagal menutup koneksi RabbitMQ dengan rapi: %s", exc)
    _connection = None
    _channel = None
    _queue = None


async def publish_transaction(payload: dict) -> None:
    """Kirim payload transaksi sebagai pesan persisten ke queue transaksi_queue."""
    if (
        _connection is None
        or _connection.is_closed
        or _channel is None
        or _channel.is_closed
        or _queue is None
    ):
        await connect_rabbitmq()

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    message = aio_pika.Message(
        body=body,
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    # Default exchange mengarahkan pesan ke queue berdasarkan routing_key.
    await _channel.default_exchange.publish(message, routing_key=QUEUE_NAME)
    logger.info(
        "Pesan transaksi dikirim ke RabbitMQ: transaction_id=%s item_id=%s qty=%s",
        payload.get("transaction_id"),
        payload.get("item_id"),
        payload.get("qty"),
    )
