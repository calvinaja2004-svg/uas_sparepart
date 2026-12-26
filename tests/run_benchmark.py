#!/usr/bin/env python3
"""
run_benchmark.py
Menjalankan benchmark beban Locust secara headless untuk 3 skenario:
  1. GET /api/products?skip=0&limit=10 (cache Redis)
  2. GET /api/reports/ringkasan
  3. POST /api/transactions (tulis asinkron ke RabbitMQ)

Semua request diarahkan ke reverse proxy Nginx (default http://localhost).
Setelah benchmark selesai, produk/transaksi uji dibersihkan sehingga database
kembali ke kondisi awal (products=12, transactions=0), cache Redis bersih, dan
antrean RabbitMQ kosong.

Cara menjalankan (dari root proyek, saat 7 container aktif):
    .venv\\Scripts\\python.exe tests\\run_benchmark.py
    .venv/bin/python tests/run_benchmark.py

Opsi:
    --users N          Jumlah user virtual Locust (default 20).
    --duration N       Durasi tiap skenario dalam detik (default 15).
    --spawn-rate N     Laju spawn user per detik (default sama dengan --users).
    --host URL         Base URL Nginx (default http://localhost).
    --stock N          Stok produk uji sementara untuk skenario tulis (default 50000).
    --drain-timeout N  Batas waktu menunggu worker mengosongkan antrean (default 120).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import importlib.metadata
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

import asyncpg
import httpx

try:
    from ._common import (
        Gagal,
        PROJECT_ROOT,
        bersihkan_cache_produk,
        buat_klien_api,
        cetak_info,
        cetak_judul,
        cetak_langkah,
        cetak_ok,
        cetak_penutup_lulus,
        format_angka,
        hapus_produk_uji,
        hitung_database,
        jalankan_compose,
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        waktu_wib,
        wajibkan_env,
    )
except ImportError:  # Dijalankan langsung sebagai skrip: python tests/run_benchmark.py
    from _common import (  # type: ignore[no-redef]
        Gagal,
        PROJECT_ROOT,
        bersihkan_cache_produk,
        buat_klien_api,
        cetak_info,
        cetak_judul,
        cetak_langkah,
        cetak_ok,
        cetak_penutup_lulus,
        format_angka,
        hapus_produk_uji,
        hitung_database,
        jalankan_compose,
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        waktu_wib,
        wajibkan_env,
    )

LOCUSTFILE = Path(__file__).resolve().parent / "locustfile.py"
DEFAULT_HOST = "http://localhost"
SERVICE_WAJIB = ("api", "laravel", "nginx", "postgres", "rabbitmq", "redis", "worker")
HARGA_PRODUK_UJI = 10000
TARGET_DB_AKHIR = (12, 0)  # products, transactions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark 3 skenario Locust melalui Nginx lalu bersihkan data uji."
        )
    )
    parser.add_argument("--users", type=int, default=20, help="Jumlah user (default 20).")
    parser.add_argument(
        "--duration",
        type=int,
        default=15,
        help="Durasi tiap skenario dalam detik (default 15).",
    )
    parser.add_argument(
        "--spawn-rate",
        type=int,
        default=0,
        help="Spawn user per detik (default sama dengan --users).",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Base URL (default {DEFAULT_HOST}).")
    parser.add_argument(
        "--stock",
        type=int,
        default=50000,
        help="Stok produk uji sementara untuk skenario tulis (default 50000).",
    )
    parser.add_argument(
        "--drain-timeout",
        type=int,
        default=120,
        help="Batas waktu menunggu worker mengosongkan antrean (default 120 dtk).",
    )
    args = parser.parse_args()
    if args.users < 1:
        parser.error("--users minimal 1")
    if args.duration < 1:
        parser.error("--duration minimal 1 detik")
    if args.spawn_rate < 1:
        args.spawn_rate = args.users
    if args.stock < 1:
        parser.error("--stock minimal 1")
    if args.drain_timeout < 1:
        parser.error("--drain-timeout minimal 1 detik")
    args.host = args.host.rstrip("/")
    return args


def cetak_tabel(
    kepala: Sequence[str],
    baris: Sequence[Sequence[str]],
    kolom_kanan: set[int],
) -> None:
    """Cetak tabel ASCII rapi dengan lebar kolom menyesuaikan isi."""
    lebar = [len(teks) for teks in kepala]
    for isi_baris in baris:
        for indeks, sel in enumerate(isi_baris):
            lebar[indeks] = max(lebar[indeks], len(sel))

    def garis() -> str:
        return "+" + "+".join("-" * (nilai + 2) for nilai in lebar) + "+"

    def format_baris(isi: Sequence[str]) -> str:
        bagian = []
        for indeks, sel in enumerate(isi):
            if indeks in kolom_kanan:
                bagian.append(" " + sel.rjust(lebar[indeks]) + " ")
            else:
                bagian.append(" " + sel.ljust(lebar[indeks]) + " ")
        return "|" + "|".join(bagian) + "|"

    print(garis())
    print(format_baris(kepala))
    print(garis())
    for isi_baris in baris:
        print(format_baris(isi_baris))
    print(garis())


def baca_statistik_locust(prefix: Path) -> dict[str, Any]:
    """Baca baris Aggregated dari file <prefix>_stats.csv hasil Locust."""
    file_stats = Path(str(prefix) + "_stats.csv")
    pastikan(
        file_stats.is_file(),
        f"File statistik Locust tidak ditemukan: {file_stats}",
    )
    with file_stats.open("r", encoding="utf-8", newline="") as berkas:
        semua_baris = list(csv.DictReader(berkas))
    agregat = next(
        (baris for baris in semua_baris if baris.get("Name") == "Aggregated"),
        None,
    )
    pastikan(
        agregat is not None,
        f"Baris Aggregated tidak ditemukan di {file_stats.name}.",
    )
    try:
        return {
            "total_request": int(float(agregat["Request Count"])),
            "total_gagal": int(float(agregat["Failure Count"])),
            "rata_latensi_ms": float(agregat["Average Response Time"]),
            "median_ms": float(agregat["Median Response Time"]),
            "maks_ms": float(agregat["Max Response Time"]),
            "throughput_locust": float(agregat["Requests/s"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise Gagal(
            f"Format CSV statistik Locust tidak dikenali: {exc}"
        ) from exc


async def jalankan_locust(
    user_class: str,
    args: argparse.Namespace,
    prefix_csv: Path,
    env_tambahan: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Jalankan satu kelas HttpUser Locust secara headless lewat subprocess."""
    perintah = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        str(LOCUSTFILE),
        "--headless",
        "--host",
        args.host,
        "-u",
        str(args.users),
        "-r",
        str(args.spawn_rate),
        "-t",
        f"{args.duration}s",
        "--only-summary",
        "--csv",
        str(prefix_csv),
        "--loglevel",
        "WARNING",
        "--exit-code-on-error",
        "1",
        user_class,
    ]
    cetak_info(
        f"$ python -m locust -f tests/locustfile.py --headless "
        f"-u {args.users} -r {args.spawn_rate} -t {args.duration}s "
        f"--host {args.host} {user_class}"
    )
    cetak_info(
        f"Menjalankan Locust ({args.users} user, spawn {args.spawn_rate}/dtk, "
        f"durasi {args.duration} dtk)..."
    )

    lingkungan = os.environ.copy()
    # Sembunyikan DeprecationWarning internal Locust saat subprocess berjalan.
    lingkungan["PYTHONWARNINGS"] = "ignore::DeprecationWarning"
    if env_tambahan:
        lingkungan.update(env_tambahan)

    def _jalankan() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            perintah,
            cwd=PROJECT_ROOT,
            env=lingkungan,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=args.duration + 120,
        )

    try:
        hasil = await asyncio.to_thread(_jalankan)
    except subprocess.TimeoutExpired as exc:
        raise Gagal(
            f"Locust melebihi batas waktu proses untuk skenario {user_class}."
        ) from exc
    except FileNotFoundError as exc:
        raise Gagal(
            "Python virtual environment tidak dapat menjalankan modul locust."
        ) from exc

    if hasil.returncode != 0:
        keluaran = "\n".join(
            baris
            for baris in ((hasil.stdout or "") + "\n" + (hasil.stderr or "")).splitlines()
            if baris.strip()
        )
        ekor = "\n".join(keluaran.splitlines()[-25:])
        raise Gagal(
            f"Locust gagal untuk {user_class} (exit {hasil.returncode}). "
            f"Output terakhir:\n{ekor}"
        )

    statistik = baca_statistik_locust(prefix_csv)
    pastikan(
        statistik["total_request"] > 0,
        f"Locust tidak menghasilkan request untuk skenario {user_class}.",
    )
    cetak_ok(
        f"Locust selesai: {format_angka(statistik['total_request'])} request, "
        f"{statistik['total_gagal']} gagal, rata-rata "
        f"{statistik['rata_latensi_ms']:.2f} ms."
    )
    return statistik


async def ambil_queue(
    rabbit: httpx.AsyncClient,
    queue_url: str,
    auth: httpx.BasicAuth,
) -> dict[str, int]:
    """Baca statistik transaksi_queue dari RabbitMQ Management API."""
    response = await rabbit.get(queue_url, auth=auth)
    if response.status_code == 401:
        raise Gagal(
            "Autentikasi RabbitMQ Management gagal (HTTP 401). Periksa "
            "RABBITMQ_USER dan RABBITMQ_PASSWORD di .env."
        )
    if response.status_code == 404:
        raise Gagal(
            "Queue 'transaksi_queue' belum terdaftar di RabbitMQ. Pastikan "
            "stack Docker Compose sudah berjalan."
        )
    if response.status_code != 200:
        raise Gagal(f"Gagal membaca statistik RabbitMQ: HTTP {response.status_code}.")
    data = response.json()
    ready = int(data.get("messages_ready") or 0)
    unacked = int(data.get("messages_unacknowledged") or 0)
    total_mentah = data.get("messages")
    total = int(total_mentah) if total_mentah is not None else ready + unacked
    return {
        "consumers": int(data.get("consumers") or 0),
        "messages": total,
        "messages_ready": ready,
        "messages_unacknowledged": unacked,
    }


def format_queue(statistik: Mapping[str, int]) -> str:
    return (
        f"consumers={statistik['consumers']}, "
        f"messages_ready={statistik['messages_ready']}, "
        f"messages_unacknowledged={statistik['messages_unacknowledged']}, "
        f"total_messages={statistik['messages']}"
    )


async def tunggu_queue(
    rabbit: httpx.AsyncClient,
    queue_url: str,
    auth: httpx.BasicAuth,
    syarat,
    deskripsi: str,
    timeout: float,
    jeda: float = 0.4,
) -> tuple[dict[str, int], float]:
    """Polling statistik RabbitMQ sampai kondisi antrean terpenuhi."""
    mulai = time.monotonic()
    terakhir: dict[str, int] = {}
    while True:
        terakhir = await ambil_queue(rabbit, queue_url, auth)
        if syarat(terakhir):
            return terakhir, time.monotonic() - mulai
        if time.monotonic() - mulai >= timeout:
            raise Gagal(
                f"Batas waktu {timeout:.0f} dtk terlampaui saat menunggu "
                f"{deskripsi}. Statistik terakhir: {format_queue(terakhir)}"
            )
        await asyncio.sleep(jeda)


async def ambil_status_transaksi(
    env: Mapping[str, str],
    product_id: int,
) -> dict[str, int]:
    """Hitung transaksi produk uji per status langsung dari PostgreSQL."""
    port = int(env.get("POSTGRES_PORT") or "5432")
    koneksi = await asyncpg.connect(
        host="127.0.0.1",
        port=port,
        user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"],
        database=env["POSTGRES_DB"],
        timeout=10,
    )
    try:
        baris = await koneksi.fetch(
            """
            SELECT status, COUNT(*)::int AS jumlah
            FROM transactions
            WHERE item_id = $1
            GROUP BY status
            """,
            product_id,
        )
        return {str(item["status"]): int(item["jumlah"]) for item in baris}
    finally:
        await koneksi.close()


async def tunggu_worker_selesai(
    env: Mapping[str, str],
    product_id: int,
    timeout: float,
    jeda: float = 0.5,
) -> tuple[dict[str, int], float]:
    """Tunggu seluruh transaksi produk uji keluar dari pending/processing."""
    mulai = time.monotonic()
    while True:
        status = await ambil_status_transaksi(env, product_id)
        sisa = status.get("pending", 0) + status.get("processing", 0)
        if sisa == 0:
            return status, time.monotonic() - mulai
        if time.monotonic() - mulai >= timeout:
            raise Gagal(
                f"Batas waktu {timeout:.0f} dtk terlampaui saat menunggu worker "
                f"menyelesaikan transaksi. Status saat ini: {status}"
            )
        await asyncio.sleep(jeda)


def format_status_transaksi(status: Mapping[str, int]) -> str:
    return (
        f"completed={status.get('completed', 0)}, "
        f"failed={status.get('failed', 0)}, "
        f"pending={status.get('pending', 0)}, "
        f"processing={status.get('processing', 0)}"
    )


async def main() -> None:
    args = parse_args()
    env = muat_env()
    wajibkan_env(
        env,
        [
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_DB",
            "REDIS_PASSWORD",
            "RABBITMQ_USER",
            "RABBITMQ_PASSWORD",
        ],
    )

    if importlib.util.find_spec("locust") is None:
        raise Gagal(
            "Locust belum terpasang di virtual environment ini. Jalankan: "
            f"{sys.executable} -m pip install locust"
        )
    versi_locust = importlib.metadata.version("locust")
    if not LOCUSTFILE.is_file():
        raise Gagal(f"File Locust tidak ditemukan: {LOCUSTFILE}")

    cetak_judul(
        "BENCHMARK BEBAN LOCUST - 3 SKENARIO MELALUI REVERSE PROXY NGINX",
        [
            f"Target     : {args.host} (Nginx -> FastAPI -> PostgreSQL/Redis/RabbitMQ)",
            f"Konfigurasi: {args.users} user, spawn {args.spawn_rate}/dtk, "
            f"{args.duration} detik per skenario",
            f"Locust     : {versi_locust} | Python {sys.version.split()[0]}",
            f"Waktu      : {waktu_wib()}",
        ],
    )

    port_management = int(env.get("RABBITMQ_MANAGEMENT_PORT") or "15672")
    queue_url = f"http://127.0.0.1:{port_management}/api/queues/%2F/transaksi_queue"
    auth_rabbit = httpx.BasicAuth(env["RABBITMQ_USER"], env["RABBITMQ_PASSWORD"])

    product_id: int | None = None
    nama_produk = ""
    jumlah_tx_uji = 0
    sudah_dibersihkan = False
    sudah_drain = False
    baris_tabel: list[list[str]] = []
    catatan_tambahan: list[str] = []

    prefix_api = args.host + "/api"

    async with (
        buat_klien_api(prefix_api) as api,
        httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=3.0)) as rabbit,
    ):
        try:
            # ------------------------------------------------------------------
            # 1. Preflight
            # ------------------------------------------------------------------
            cetak_langkah(
                1,
                5,
                "Preflight: kesehatan API, container aktif, dan antrean awal...",
            )
            response = await api.get("health")
            sehat = minta_json(response, 200, "GET /api/health")
            pastikan(
                sehat.get("status") == "ok",
                f"Health check API tidak sehat: {sehat}",
            )
            cetak_ok(
                f"GET {response.url} -> HTTP 200 | "
                f"status={sehat.get('status')} service={sehat.get('service')}"
            )

            hasil_ps = await jalankan_compose(
                "ps", "--status", "running", "--services"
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

            queue_awal, elapsed_queue = await tunggu_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: (
                    q["consumers"] >= 1
                    and q["messages"] == 0
                    and q["messages_ready"] == 0
                    and q["messages_unacknowledged"] == 0
                ),
                "kondisi awal antrean (worker aktif dan kosong)",
                timeout=min(args.drain_timeout, 30),
            )
            cetak_ok(
                f"Antrean awal siap: {format_queue(queue_awal)} "
                f"(terdeteksi {elapsed_queue:.1f} dtk)."
            )

            with tempfile.TemporaryDirectory(prefix="uas_benchmark_") as folder_tmp:
                folder = Path(folder_tmp)

                # --------------------------------------------------------------
                # 2. Skenario 1: GET /api/products (Redis)
                # --------------------------------------------------------------
                cetak_langkah(
                    2,
                    5,
                    "Skenario 1: GET /api/products?skip=0&limit=10 (cache Redis)...",
                )
                cache_dihapus = await bersihkan_cache_produk(env)
                cetak_info(
                    f"Cache Redis products:* dikosongkan sebelum pengujian tanpa "
                    f"warm-up: {cache_dihapus} key dihapus."
                )

                # Locust langsung dijalankan tanpa warm-up: request awal dingin
                # (MISS), lalu cache Redis menghangat untuk request berikutnya.
                stat1 = await jalankan_locust(
                    "ReadProductsUser",
                    args,
                    folder / "skenario1_produk",
                )

                # Setelah benchmark, ukur terpisah satu request dingin (MISS) dan
                # satu request hangat (HIT) sebagai bukti efek cache Redis.
                await bersihkan_cache_produk(env)
                mulai = time.perf_counter()
                response_dingin = await api.get(
                    "products", params={"skip": 0, "limit": 10}
                )
                dingin_ms = (time.perf_counter() - mulai) * 1000
                data_dingin = minta_json(response_dingin, 200, "GET /products (dingin)")
                pastikan(
                    isinstance(data_dingin, list) and len(data_dingin) == 10,
                    "Respons produk dingin tidak berisi 10 item.",
                )
                header_dingin = response_dingin.headers.get("X-Cache", "-")

                mulai = time.perf_counter()
                response_hangat = await api.get(
                    "products", params={"skip": 0, "limit": 10}
                )
                hangat_ms = (time.perf_counter() - mulai) * 1000
                minta_json(response_hangat, 200, "GET /products (hangat)")
                header_hangat = response_hangat.headers.get("X-Cache", "-")
                pastikan(
                    header_dingin == "MISS" and header_hangat == "HIT",
                    f"Cache Redis tidak bekerja seperti diharapkan: "
                    f"dingin X-Cache={header_dingin!r}, "
                    f"hangat X-Cache={header_hangat!r}.",
                )
                cetak_ok(
                    f"Efek cache Redis (uji terpisah setelah benchmark): "
                    f"dingin X-Cache={header_dingin} ({dingin_ms:.2f} ms) -> "
                    f"hangat X-Cache={header_hangat} ({hangat_ms:.2f} ms)."
                )
                catatan_tambahan.append(
                    "Redis products:* dikosongkan sebelum Skenario 1 (tanpa warm-up) "
                    f"sehingga Locust mulai dari kondisi dingin. Uji terpisah setelah "
                    f"benchmark: request dingin {dingin_ms:.2f} ms (X-Cache=MISS), "
                    f"request hangat {hangat_ms:.2f} ms (X-Cache=HIT)."
                )

                baris_tabel.append(
                    [
                        "GET /api/products (Redis)",
                        f"{args.users} user, {args.duration} dtk",
                        format_angka(stat1["total_request"]),
                        f"{args.duration}",
                        f"{stat1['total_request'] / args.duration:.2f}",
                        f"{stat1['rata_latensi_ms']:.2f}",
                        format_angka(stat1["total_gagal"]),
                    ]
                )

                # --------------------------------------------------------------
                # 3. Skenario 2: GET /api/reports/ringkasan
                # --------------------------------------------------------------
                cetak_langkah(
                    3,
                    5,
                    "Skenario 2: GET /api/reports/ringkasan...",
                )
                stat2 = await jalankan_locust(
                    "ReadReportsUser",
                    args,
                    folder / "skenario2_laporan",
                )
                baris_tabel.append(
                    [
                        "GET /api/reports/ringkasan",
                        f"{args.users} user, {args.duration} dtk",
                        format_angka(stat2["total_request"]),
                        f"{args.duration}",
                        f"{stat2['total_request'] / args.duration:.2f}",
                        f"{stat2['rata_latensi_ms']:.2f}",
                        format_angka(stat2["total_gagal"]),
                    ]
                )

                # --------------------------------------------------------------
                # 4. Skenario 3: POST /api/transactions (RabbitMQ)
                # --------------------------------------------------------------
                cetak_langkah(
                    4,
                    5,
                    "Skenario 3: POST /api/transactions (tulis asinkron RabbitMQ)...",
                )
                # Pastikan antrean benar-benar kosong sebelum skenario tulis.
                queue_sebelum_tulis, _ = await tunggu_queue(
                    rabbit,
                    queue_url,
                    auth_rabbit,
                    lambda q: q["consumers"] >= 1 and q["messages"] == 0,
                    "antrean kosong sebelum skenario tulis",
                    timeout=min(args.drain_timeout, 30),
                )
                cetak_info(
                    f"Antrean sebelum tulis: {format_queue(queue_sebelum_tulis)}."
                )

                run_id = uuid.uuid4().hex[:8]
                nama_produk = f"BENCH WRITE {run_id}"
                response = await api.post(
                    "products",
                    json={
                        "nama": nama_produk,
                        "kategori": "Benchmark",
                        "merek": "Locust",
                        "harga": HARGA_PRODUK_UJI,
                        "stok": args.stock,
                    },
                )
                produk = minta_json(response, 201, "POST /products (produk uji tulis)")
                product_id = int(produk["id"])
                pastikan(
                    int(produk["stok"]) == args.stock,
                    f"Stok produk uji tidak sesuai: {produk['stok']} "
                    f"(harapan {args.stock}).",
                )
                cetak_ok(
                    f"Produk uji sementara dibuat: id={product_id} | {nama_produk} | "
                    f"stok={format_angka(produk['stok'])} | "
                    f"harga={format_angka(HARGA_PRODUK_UJI)}."
                )

                stat3 = await jalankan_locust(
                    "WriteTransactionUser",
                    args,
                    folder / "skenario3_transaksi",
                    env_tambahan={"BENCH_ITEM_ID": str(product_id)},
                )
                cetak_info(
                    f"Menunggu worker memproses {format_angka(stat3['total_request'])} "
                    f"transaksi uji (timeout {args.drain_timeout} dtk)..."
                )
                status_tx, elapsed_drain = await tunggu_worker_selesai(
                    env,
                    product_id,
                    timeout=args.drain_timeout,
                )
                sudah_drain = True
                jumlah_tx_uji = sum(status_tx.values())
                cetak_ok(
                    f"Worker selesai dalam {elapsed_drain:.2f} dtk: "
                    f"{format_status_transaksi(status_tx)}."
                )
                pastikan(
                    jumlah_tx_uji == stat3["total_request"],
                    f"Jumlah transaksi di database ({jumlah_tx_uji}) tidak sama "
                    f"dengan jumlah request sukses Locust ({stat3['total_request']}).",
                )
                pastikan(
                    status_tx.get("failed", 0) == 0,
                    "Ada transaksi uji yang gagal diproses worker: "
                    f"{format_status_transaksi(status_tx)}. Stok produk uji "
                    "mungkin tidak mencukupi.",
                )

                queue_setelah_tulis, elapsed_queue2 = await tunggu_queue(
                    rabbit,
                    queue_url,
                    auth_rabbit,
                    lambda q: (
                        q["consumers"] >= 1
                        and q["messages"] == 0
                        and q["messages_ready"] == 0
                        and q["messages_unacknowledged"] == 0
                    ),
                    "antrean kosong kembali setelah worker memproses transaksi",
                    timeout=min(args.drain_timeout, 60),
                )
                cetak_ok(
                    f"Antrean kosong kembali: {format_queue(queue_setelah_tulis)} "
                    f"(terdeteksi {elapsed_queue2:.1f} dtk)."
                )

                catatan_tambahan.append(
                    f"Produk uji tulis id={product_id} ({nama_produk}) berstok awal "
                    f"{format_angka(args.stock)}; worker memproses "
                    f"{format_status_transaksi(status_tx)} dalam {elapsed_drain:.2f} dtk."
                )

                baris_tabel.append(
                    [
                        "POST /api/transactions",
                        f"{args.users} user, {args.duration} dtk",
                        format_angka(stat3["total_request"]),
                        f"{args.duration}",
                        f"{stat3['total_request'] / args.duration:.2f}",
                        f"{stat3['rata_latensi_ms']:.2f}",
                        format_angka(stat3["total_gagal"]),
                    ]
                )

            # ------------------------------------------------------------------
            # 5. Pembersihan data uji dan tabel hasil
            # ------------------------------------------------------------------
            cetak_langkah(5, 5, "Membersihkan data uji dan memverifikasi kondisi akhir...")
            if product_id is not None:
                transaksi_hapus, produk_hapus = await hapus_produk_uji(env, product_id)
                cache_hapus = await bersihkan_cache_produk(env)
                sudah_dibersihkan = True
                pastikan(
                    produk_hapus == 1,
                    f"Pembersihan: diharapkan 1 produk uji terhapus, "
                    f"ditemukan {produk_hapus}.",
                )
                pastikan(
                    transaksi_hapus == jumlah_tx_uji,
                    f"Pembersihan: diharapkan {jumlah_tx_uji} transaksi uji "
                    f"terhapus, ditemukan {transaksi_hapus}.",
                )
                cetak_ok(
                    f"Data uji dihapus dari PostgreSQL: "
                    f"{format_angka(transaksi_hapus)} transaksi, "
                    f"{produk_hapus} produk (id={product_id})."
                )
                cetak_ok(f"Cache Redis products:* dibersihkan: {cache_hapus} key.")
                response = await api.get(f"products/{product_id}")
                pastikan(
                    response.status_code == 404,
                    f"Produk uji id={product_id} masih ada setelah pembersihan "
                    f"(HTTP {response.status_code}).",
                )
                cetak_ok(
                    f"Verifikasi: GET /api/products/{product_id} -> HTTP 404 "
                    "(produk uji sudah tidak ada)."
                )
            else:
                cache_hapus = await bersihkan_cache_produk(env)
                sudah_dibersihkan = True
                cetak_ok(
                    f"Tidak ada produk uji tulis; cache Redis dibersihkan: "
                    f"{cache_hapus} key."
                )

            total_produk, total_transaksi = await hitung_database(env)
            pastikan(
                (total_produk, total_transaksi) == TARGET_DB_AKHIR,
                f"Database belum bersih: products={total_produk}, "
                f"transactions={total_transaksi} (diharapkan products=12, "
                "transactions=0).",
            )
            cetak_ok(
                f"Kondisi database akhir bersih: products={total_produk}, "
                f"transactions={total_transaksi}."
            )

            queue_akhir, _ = await tunggu_queue(
                rabbit,
                queue_url,
                auth_rabbit,
                lambda q: (
                    q["consumers"] >= 1
                    and q["messages"] == 0
                    and q["messages_ready"] == 0
                    and q["messages_unacknowledged"] == 0
                ),
                "antrean RabbitMQ tetap kosong setelah pembersihan",
                timeout=min(args.drain_timeout, 30),
            )
            cetak_ok(f"Antrean RabbitMQ akhir: {format_queue(queue_akhir)}.")

            # ------------------------------------------------------------------
            # Tabel ringkasan hasil benchmark
            # ------------------------------------------------------------------
            print("\nTABEL HASIL BENCHMARK LOCUST")
            print(f"Target: {args.host} | Waktu pengujian: {waktu_wib()}")
            cetak_tabel(
                [
                    "Skenario",
                    "Konfigurasi",
                    "Total Request",
                    "Total Waktu (s)",
                    "Throughput (req/s)",
                    "Rata-rata Latensi (ms)",
                    "Jumlah Gagal",
                ],
                baris_tabel,
                kolom_kanan={2, 3, 4, 5, 6},
            )
            print("Catatan:")
            for catatan in catatan_tambahan:
                print(f"- {catatan}")
            print(
                f"- Throughput dihitung dari Total Request dibagi Total Waktu "
                f"({args.duration} detik per skenario)."
            )
            print(
                "- Data uji sudah dibersihkan: products=12, transactions=0, "
                "cache Redis products:* bersih, antrean RabbitMQ kosong."
            )

            cetak_penutup_lulus()
        finally:
            # Jalur darurat: pastikan worker hidup, antrean kosong, dan data uji
            # tetap dibersihkan meskipun pengujian gagal di tengah jalan.
            if product_id is not None and not sudah_dibersihkan:
                try:
                    if not sudah_drain:
                        try:
                            await tunggu_worker_selesai(
                                env,
                                product_id,
                                timeout=min(args.drain_timeout, 30),
                            )
                        except Exception:
                            pass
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
            if not sudah_dibersihkan:
                try:
                    await bersihkan_cache_produk(env)
                except Exception:  # pragma: no cover - jalur error
                    pass
            if not sudah_drain:
                try:
                    await tunggu_queue(
                        rabbit,
                        queue_url,
                        auth_rabbit,
                        lambda q: q["messages"] == 0 and q["consumers"] >= 1,
                        "antrean kosong setelah pembersihan darurat",
                        timeout=min(args.drain_timeout, 30),
                    )
                except Exception as exc:  # pragma: no cover - jalur error
                    cetak_info(
                        f"PERINGATAN: antrean belum terverifikasi kosong: {exc}"
                    )


if __name__ == "__main__":
    jalankan_utama(main)
