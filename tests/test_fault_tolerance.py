#!/usr/bin/env python3
"""
test_fault_tolerance.py
Uji fault tolerance worker RabbitMQ:
  1. Worker dihentikan dengan 'docker compose stop worker'.
  2. API tetap membalas 202 Accepted/pending dan pesan menumpuk di transaksi_queue.
  3. Worker dinyalakan kembali dengan 'docker compose start worker'.
  4. Transaksi otomatis selesai, stok berkurang akurat, dan antrean kembali kosong.

Cara menjalankan (dari root proyek, saat 7 container aktif):
    .venv\\Scripts\\python.exe tests\\test_fault_tolerance.py
    .venv/bin/python tests/test_fault_tolerance.py

Opsi:
    --keep       Pertahankan produk dan transaksi uji (tidak dibersihkan).
    --count N    Jumlah transaksi yang dikirim saat worker mati (default 3).
    --timeout N  Batas waktu tiap penantian dalam detik (default 60).
    --api-url U  Base URL API (default http://localhost/api).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

import httpx

try:
    from ._common import (
        DEFAULT_API_URL,
        DEFAULT_TIMEOUT,
        Gagal,
        buat_klien_api,
        bersihkan_cache_produk,
        cetak_info,
        cetak_judul,
        cetak_langkah,
        cetak_ok,
        cetak_penutup_lulus,
        format_rupiah,
        hapus_produk_uji,
        hitung_database,
        jalankan_compose,
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        tunggu_transaksi_selesai,
        waktu_wib,
        wajibkan_env,
    )
except ImportError:  # Dijalankan langsung sebagai skrip: python tests/test_fault_tolerance.py
    from _common import (  # type: ignore[no-redef]
        DEFAULT_API_URL,
        DEFAULT_TIMEOUT,
        Gagal,
        buat_klien_api,
        bersihkan_cache_produk,
        cetak_info,
        cetak_judul,
        cetak_langkah,
        cetak_ok,
        cetak_penutup_lulus,
        format_rupiah,
        hapus_produk_uji,
        hitung_database,
        jalankan_compose,
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        tunggu_transaksi_selesai,
        waktu_wib,
        wajibkan_env,
    )

HARGA_UJI = 20000
QTY_UJI = 1
SERVICE_WAJIB = ("api", "laravel", "nginx", "postgres", "rabbitmq", "redis", "worker")


@dataclass(frozen=True)
class StatistikQueue:
    """Potongan statistik RabbitMQ Management API yang relevan untuk pengujian."""

    consumers: int
    messages: int
    messages_ready: int
    messages_unacknowledged: int

    def ringkas(self) -> str:
        return (
            f"consumers={self.consumers}, "
            f"messages_ready={self.messages_ready}, "
            f"messages_unacknowledged={self.messages_unacknowledged}, "
            f"total_messages={self.messages}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Uji alur pemulihan worker RabbitMQ menggunakan Docker Compose "
            "dan API di http://localhost/api."
        )
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Jangan hapus produk/transaksi uji setelah pengujian selesai.",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=3,
        help="Jumlah transaksi yang dikirim saat worker mati (default 3, maks 20).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Batas waktu tiap penantian dalam detik (default {DEFAULT_TIMEOUT:.0f}).",
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("TEST_API_URL", DEFAULT_API_URL),
        help=f"Base URL API (default {DEFAULT_API_URL}).",
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout harus lebih besar dari 0")
    if not 1 <= args.count <= 20:
        parser.error("--count harus berada pada rentang 1-20")
    return args


async def ambil_statistik_queue(
    rabbit: httpx.AsyncClient,
    queue_url: str,
    auth: httpx.BasicAuth,
) -> StatistikQueue:
    """Baca statistik queue transaksi_queue dari RabbitMQ Management API."""
    response = await rabbit.get(queue_url, auth=auth)
    if response.status_code == 401:
        raise Gagal(
            "Autentikasi RabbitMQ Management gagal (HTTP 401). Periksa "
            "RABBITMQ_USER dan RABBITMQ_PASSWORD di .env."
        )
    if response.status_code == 404:
        raise Gagal(
            "Queue 'transaksi_queue' belum terdaftar di RabbitMQ. Pastikan "
            "API sudah berjalan dan menginisialisasi queue."
        )
    if response.status_code != 200:
        raise Gagal(
            f"Gagal membaca statistik RabbitMQ: HTTP {response.status_code}."
        )
    data = response.json()
    ready = int(data.get("messages_ready") or 0)
    unacked = int(data.get("messages_unacknowledged") or 0)
    total_mentah = data.get("messages")
    total = int(total_mentah) if total_mentah is not None else ready + unacked
    return StatistikQueue(
        consumers=int(data.get("consumers") or 0),
        messages=total,
        messages_ready=ready,
        messages_unacknowledged=unacked,
    )


async def tunggu_statistik_queue(
    rabbit: httpx.AsyncClient,
    queue_url: str,
    auth: httpx.BasicAuth,
    syarat: Callable[[StatistikQueue], bool],
    deskripsi: str,
    timeout: float,
    jeda: float = 0.4,
) -> tuple[StatistikQueue, float]:
    """Polling RabbitMQ Management API sampai kondisi queue terpenuhi."""
    mulai = time.monotonic()
    terakhir: StatistikQueue | None = None
    while True:
        terakhir = await ambil_statistik_queue(rabbit, queue_url, auth)
        if syarat(terakhir):
            return terakhir, time.monotonic() - mulai
        terlewati = time.monotonic() - mulai
        if terlewati >= timeout:
            raise Gagal(
                f"Batas waktu {timeout:.1f} dtk terlampaui saat menunggu "
                f"{deskripsi}. Statistik terakhir: {terakhir.ringkas()}"
            )
        await asyncio.sleep(jeda)


def cetak_keluaran_compose(hasil: subprocess.CompletedProcess[str]) -> None:
    """Tampilkan keluaran perintah Docker Compose dengan indentasi rapi."""
    gabungan = "\n".join(
        bagian for bagian in (hasil.stdout or "", hasil.stderr or "") if bagian
    )
    for baris in gabungan.splitlines():
        if baris.strip():
            cetak_info(baris.strip())


async def bersihkan_data_uji(
    env: dict[str, str],
    api: httpx.AsyncClient,
    product_id: int,
    jumlah_transaksi: int,
) -> None:
    """Hapus produk/transaksi uji lewat SQL lalu bersihkan cache Redis produk."""
    transaksi_dihapus, produk_dihapus = await hapus_produk_uji(env, product_id)
    cache_dihapus = await bersihkan_cache_produk(env)

    pastikan(
        produk_dihapus == 1,
        f"Pembersihan: diharapkan 1 produk uji terhapus, ditemukan {produk_dihapus}.",
    )
    pastikan(
        transaksi_dihapus == jumlah_transaksi,
        f"Pembersihan: diharapkan {jumlah_transaksi} transaksi uji terhapus, "
        f"ditemukan {transaksi_dihapus}.",
    )
    cetak_ok(
        f"Data uji dihapus dari PostgreSQL: {transaksi_dihapus} transaksi, "
        f"{produk_dihapus} produk (id={product_id})."
    )
    cetak_ok(f"Cache Redis products:* dibersihkan: {cache_dihapus} key.")

    response = await api.get(f"products/{product_id}")
    pastikan(
        response.status_code == 404,
        f"Produk uji id={product_id} masih dapat diakses setelah pembersihan "
        f"(HTTP {response.status_code}).",
    )
    cetak_ok(
        f"Verifikasi: GET /products/{product_id} -> HTTP 404 "
        "(produk uji sudah tidak ada)."
    )
    cetak_ok("Worker dibiarkan tetap berjalan setelah pengujian.")

    total_produk, total_transaksi = await hitung_database(env)
    cetak_info(
        f"Kondisi database sekarang: products={total_produk}, "
        f"transactions={total_transaksi}."
    )


async def main() -> None:
    args = parse_args()
    env = muat_env()
    wajibkan_env(env, ["RABBITMQ_USER", "RABBITMQ_PASSWORD"])
    if not args.keep:
        wajibkan_env(
            env,
            ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "REDIS_PASSWORD"],
        )

    cetak_judul(
        "UJI FAULT TOLERANCE WORKER (RABBITMQ + POSTGRESQL)",
        [
            "Skenario   : worker dimatikan -> transaksi menumpuk di queue -> "
            "worker dinyalakan kembali",
            f"API target : {args.api_url}",
            f"Waktu      : {waktu_wib()}",
            "Mode       : "
            + (
                "--keep (produk & transaksi uji dipertahankan)"
                if args.keep
                else "default (produk & transaksi uji dibersihkan otomatis)"
            ),
            f"Transaksi  : {args.count} transaksi x qty {QTY_UJI} @ "
            f"{format_rupiah(HARGA_UJI)}",
            f"Timeout    : {args.timeout:.0f} detik",
        ],
    )

    port_management = int(env.get("RABBITMQ_MANAGEMENT_PORT") or "15672")
    queue_url = (
        f"http://127.0.0.1:{port_management}/api/queues/%2F/transaksi_queue"
    )
    auth_rabbit = httpx.BasicAuth(
        env["RABBITMQ_USER"],
        env["RABBITMQ_PASSWORD"],
    )

    stok_awal = args.count + 2  # Sisakan 2 unit agar pengurangan stok terlihat jelas.
    stok_harapan = stok_awal - args.count * QTY_UJI
    product_id: int | None = None
    nama_produk = ""
    tx_ids: list[int] = []
    semua_key: list[str] = []
    worker_stopped = False
    sudah_dibersihkan = False

    async with (
        buat_klien_api(args.api_url) as api,
        httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0)) as rabbit,
    ):
        try:
            # ------------------------------------------------------------------
            # 1. Preflight: API, container, dan queue awal
            # ------------------------------------------------------------------
            cetak_langkah(
                1,
                6,
                "Preflight: kesehatan API, container aktif, dan antrean awal...",
            )
            response = await api.get("health")
            sehat = minta_json(response, 200, "GET /health")
            pastikan(
                sehat.get("status") == "ok",
                f"Health check API tidak sehat: {sehat}",
            )
            cetak_ok(
                f"GET {response.url} -> HTTP 200 | "
                f"status={sehat.get('status')} service={sehat.get('service')}"
            )

            hasil_ps = await jalankan_compose(
                "ps",
                "--status",
                "running",
                "--services",
            )
            aktif = {
                baris.strip()
                for baris in hasil_ps.stdout.splitlines()
                if baris.strip()
            }
            hilang = [nama for nama in SERVICE_WAJIB if nama not in aktif]
            pastikan(
                not hilang,
                "Service Docker Compose berikut belum berjalan: "
                + ", ".join(hilang)
                + ". Jalankan 'docker compose up -d' terlebih dahulu.",
            )
            cetak_ok(
                f"{len(SERVICE_WAJIB)} service Docker Compose aktif: "
                + ", ".join(SERVICE_WAJIB)
                + "."
            )

            cetak_info(
                "Memeriksa queue transaksi_queue (consumer aktif dan kosong)..."
            )
            queue_awal, elapsed_awal = await tunggu_statistik_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: (
                    q.consumers >= 1
                    and q.messages == 0
                    and q.messages_ready == 0
                    and q.messages_unacknowledged == 0
                ),
                "kondisi awal queue (consumer >= 1 dan kosong)",
                timeout=min(args.timeout, 20.0),
            )
            cetak_ok(
                f"Queue awal siap: {queue_awal.ringkas()} "
                f"(terdeteksi {elapsed_awal:.1f} dtk)."
            )

            # ------------------------------------------------------------------
            # 2. Hentikan worker
            # ------------------------------------------------------------------
            cetak_langkah(
                2,
                6,
                "Menghentikan worker: docker compose stop worker...",
            )
            cetak_info("$ docker compose stop worker")
            hasil_stop = await jalankan_compose("stop", "worker")
            worker_stopped = True
            cetak_keluaran_compose(hasil_stop)

            cetak_info("Menunggu RabbitMQ mencatat consumer worker menjadi 0...")
            q_mati, elapsed_mati = await tunggu_statistik_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: q.consumers == 0 and q.messages == 0,
                "worker berhenti (consumers=0)",
                timeout=args.timeout,
            )
            cetak_ok(
                f"Worker terhenti. Queue: {q_mati.ringkas()} "
                f"(terdeteksi {elapsed_mati:.1f} dtk)."
            )

            # ------------------------------------------------------------------
            # 3. Buat produk uji sementara
            # ------------------------------------------------------------------
            cetak_langkah(
                3,
                6,
                f"Membuat produk uji sementara (stok={stok_awal}, "
                f"harga={HARGA_UJI})...",
            )
            run_id = uuid.uuid4().hex[:8]
            nama_produk = f"UJI FAULT {run_id}"
            response = await api.post(
                "products",
                json={
                    "nama": nama_produk,
                    "kategori": "Pengujian",
                    "merek": "Otomasi",
                    "harga": HARGA_UJI,
                    "stok": stok_awal,
                },
            )
            produk = minta_json(response, 201, "POST /products")
            product_id = int(produk["id"])
            pastikan(
                int(produk["stok"]) == stok_awal
                and abs(float(produk["harga"]) - HARGA_UJI) < 0.01,
                f"Data produk uji tidak sesuai: stok={produk['stok']} "
                f"harga={produk['harga']}",
            )
            cetak_ok(
                f"Produk uji dibuat: id={product_id} | {nama_produk} | "
                f"stok={produk['stok']} | harga={format_rupiah(produk['harga'])}"
            )

            # ------------------------------------------------------------------
            # 4. Kirim transaksi saat worker mati
            # ------------------------------------------------------------------
            cetak_langkah(
                4,
                6,
                f"Mengirim {args.count} transaksi qty={QTY_UJI} saat worker MATI...",
            )
            for nomor in range(1, args.count + 1):
                key = f"uji-fault-{run_id}-{nomor}"
                semua_key.append(key)
                response = await api.post(
                    "transactions",
                    json={
                        "item_id": product_id,
                        "qty": QTY_UJI,
                        "idempotency_key": key,
                    },
                )
                baris = minta_json(
                    response,
                    202,
                    f"POST /transactions (key={key})",
                )
                tx_ids.append(int(baris["id"]))
                pastikan(
                    baris["status"] == "pending",
                    f"Transaksi baru dengan key={key} seharusnya pending, "
                    f"diterima {baris['status']}.",
                )
                cetak_info(
                    f"key={key} -> HTTP 202 | tx_id={baris['id']} | "
                    f"status={baris['status']}"
                )

            pastikan(
                len(set(tx_ids)) == args.count,
                f"Setiap transaksi harus memiliki tx_id unik; diterima {tx_ids}.",
            )
            cetak_ok(
                f"Semua {args.count} request dibalas HTTP 202 Accepted dan "
                "berstatus pending."
            )

            cetak_info(
                "Menunggu statistik RabbitMQ menunjukkan pesan menumpuk di queue..."
            )
            q_menumpuk, elapsed_menumpuk = await tunggu_statistik_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: (
                    q.consumers == 0
                    and q.messages_ready == args.count
                    and q.messages_unacknowledged == 0
                    and q.messages == args.count
                ),
                f"{args.count} pesan ready di transaksi_queue",
                timeout=args.timeout,
            )
            cetak_ok(
                f"Pesan menumpuk di transaksi_queue: {q_menumpuk.ringkas()} "
                f"(terdeteksi {elapsed_menumpuk:.1f} dtk)."
            )

            for tx_id in tx_ids:
                response = await api.get(f"transactions/{tx_id}")
                baris = minta_json(
                    response,
                    200,
                    f"GET /transactions/{tx_id} (saat worker mati)",
                )
                pastikan(
                    baris["status"] == "pending",
                    f"Transaksi #{tx_id} seharusnya masih pending saat worker "
                    f"mati, ditemukan {baris['status']}.",
                )
            cetak_ok(
                "Status seluruh transaksi di API tetap 'pending' selama worker mati."
            )

            response = await api.get(f"products/{product_id}")
            produk_mati = minta_json(
                response,
                200,
                f"GET /products/{product_id} (saat worker mati)",
            )
            pastikan(
                int(produk_mati["stok"]) == stok_awal,
                f"Stok seharusnya belum berubah ({stok_awal}) saat worker mati, "
                f"ditemukan {produk_mati['stok']}.",
            )
            cetak_ok(
                f"Stok produk belum berkurang: {produk_mati['stok']} "
                f"(tetap {stok_awal})."
            )

            # ------------------------------------------------------------------
            # 5. Nyalakan worker dan verifikasi pemulihan otomatis
            # ------------------------------------------------------------------
            cetak_langkah(
                5,
                6,
                "Menyalakan kembali worker: docker compose start worker...",
            )
            cetak_info("$ docker compose start worker")
            hasil_start = await jalankan_compose("start", "worker")
            worker_stopped = False
            cetak_keluaran_compose(hasil_start)

            cetak_info(
                f"Menunggu worker memproses {args.count} transaksi yang tertunda..."
            )
            rows_by_id, elapsed_proses = await tunggu_transaksi_selesai(
                api,
                tx_ids,
                timeout=args.timeout,
            )
            for tx_id in tx_ids:
                baris = rows_by_id[tx_id]
                cetak_info(
                    f"tx #{tx_id}: status={baris['status']} | "
                    f"qty={baris['qty']} | "
                    f"total={format_rupiah(baris['total_harga'])} | "
                    f"error_message={baris['error_message']!r}"
                )

            tidak_completed = [
                baris
                for baris in rows_by_id.values()
                if baris["status"] != "completed"
            ]
            pastikan(
                not tidak_completed,
                "Tidak semua transaksi selesai completed setelah worker hidup: "
                + ", ".join(
                    f"#{baris['id']}={baris['status']} "
                    f"({baris['error_message']!r})"
                    for baris in tidak_completed
                ),
            )
            pastikan(
                all(baris["error_message"] is None for baris in rows_by_id.values()),
                "Transaksi completed seharusnya tidak memiliki error_message.",
            )
            salah_total = [
                baris
                for baris in rows_by_id.values()
                if abs(float(baris["total_harga"]) - HARGA_UJI * QTY_UJI) >= 0.01
            ]
            pastikan(
                not salah_total,
                "Total harga transaksi tidak sesuai: "
                + ", ".join(
                    f"#{baris['id']}={baris['total_harga']}"
                    for baris in salah_total
                ),
            )
            cetak_ok(
                f"Semua transaksi otomatis diproses menjadi completed dalam "
                f"{elapsed_proses:.2f} dtk."
            )

            response = await api.get(f"products/{product_id}")
            produk_akhir = minta_json(
                response,
                200,
                f"GET /products/{product_id} (setelah worker hidup)",
            )
            stok_akhir = int(produk_akhir["stok"])
            cetak_info(
                f"Stok produk: {stok_awal} - ({args.count} x {QTY_UJI}) = "
                f"{stok_akhir} (harapan {stok_harapan})."
            )
            pastikan(
                stok_akhir == stok_harapan,
                f"Stok akhir tidak akurat: diharapkan {stok_harapan}, "
                f"ditemukan {stok_akhir}.",
            )
            cetak_ok(f"Stok berkurang akurat: {stok_awal} -> {stok_akhir}.")

            cetak_info(
                "Menunggu antrean kembali kosong dan consumer worker aktif..."
            )
            q_pulih, elapsed_pulih = await tunggu_statistik_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: (
                    q.consumers >= 1
                    and q.messages == 0
                    and q.messages_ready == 0
                    and q.messages_unacknowledged == 0
                ),
                "antrean kosong kembali dan consumer aktif",
                timeout=args.timeout,
            )
            cetak_ok(
                f"Antrean kembali kosong: {q_pulih.ringkas()} "
                f"(terdeteksi {elapsed_pulih:.1f} dtk)."
            )

            # ------------------------------------------------------------------
            # 6. Pembersihan data uji (default) atau pertahankan (--keep)
            # ------------------------------------------------------------------
            if args.keep:
                cetak_langkah(6, 6, "Mempertahankan data uji (--keep)...")
                cetak_info(
                    f"Produk uji id={product_id} ({nama_produk}) tidak dihapus."
                )
                cetak_info(
                    "Transaksi uji tidak dihapus: "
                    + ", ".join(f"#{tx_id}" for tx_id in tx_ids)
                    + "."
                )
                cetak_info(
                    "Idempotency key uji: " + ", ".join(semua_key) + "."
                )
                cetak_info(
                    "Gunakan 'docker compose exec api python seed.py --reset' "
                    "untuk mengembalikan data awal."
                )
            else:
                cetak_langkah(6, 6, "Membersihkan data uji...")
                await bersihkan_data_uji(env, api, product_id, len(tx_ids))
                sudah_dibersihkan = True

            cetak_penutup_lulus()
        finally:
            # Pulihkan worker lebih dulu bila pengujian gagal saat worker mati.
            if worker_stopped:
                print()
                cetak_info("Memulihkan worker yang masih berhenti...")
                try:
                    hasil_pulih = await jalankan_compose("start", "worker")
                    worker_stopped = False
                    cetak_keluaran_compose(hasil_pulih)
                    cetak_ok("Worker dinyalakan kembali.")
                except Exception as exc:  # pragma: no cover - jalur error
                    cetak_info(
                        f"PERINGATAN: gagal menyalakan kembali worker: {exc}"
                    )

            # Jika gagal sebelum langkah pembersihan, upayakan tetap bersih.
            if (
                product_id is not None
                and not args.keep
                and not sudah_dibersihkan
            ):
                try:
                    transaksi_hapus, produk_hapus = await hapus_produk_uji(
                        env, product_id
                    )
                    cache_hapus = await bersihkan_cache_produk(env)
                    cetak_info(
                        "Pembersihan darurat: "
                        f"{transaksi_hapus} transaksi dan {produk_hapus} produk uji "
                        f"dihapus; cache Redis {cache_hapus} key dihapus."
                    )
                except Exception as exc:  # pragma: no cover - jalur error
                    cetak_info(
                        f"PERINGATAN: pembersihan darurat gagal: {exc}"
                    )


if __name__ == "__main__":
    jalankan_utama(main)
