"""
_common.py
Utilitas bersama untuk skrip pengujian konsistensi dan fault tolerance Tahap 6.

Semua kredensial dibaca dari file .env di root proyek dan tidak pernah dicetak.
Koneksi langsung ke PostgreSQL/Redis memakai host 127.0.0.1 dan port yang
dipublikasikan Docker Compose, sedangkan pengujian fungsional memakai API
melalui reverse proxy Nginx (http://localhost/api).
"""
from __future__ import annotations

import asyncio
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import asyncpg
import httpx
import redis.asyncio as aioredis
from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_API_URL = "http://localhost/api"
DEFAULT_TIMEOUT = 60.0
TERMINAL_STATUSES = frozenset({"completed", "failed"})
WIB = timezone(timedelta(hours=7))


class Gagal(AssertionError):
    """Dilempar ketika sebuah pemeriksaan pengujian tidak terpenuhi."""


def pastikan(kondisi: bool, pesan: str) -> None:
    """Pastikan kondisi bernilai benar; jika tidak, gagalkan pengujian."""
    if not kondisi:
        raise Gagal(pesan)


def jalankan_utama(fungsi) -> None:
    """Jalankan fungsi async utama dengan penanganan error yang ringkas."""
    try:
        asyncio.run(fungsi())
    except Gagal as exc:
        print(f"\n[GAGAL] {exc}")
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print("\n[DIHENTIKAN] Pengujian dibatalkan oleh pengguna.")
        raise SystemExit(130) from None


def waktu_wib() -> str:
    """Waktu lokal Indonesia bagian barat untuk ditampilkan di terminal."""
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")


def format_rupiah(nilai: float) -> str:
    """Format angka menjadi rupiah sederhana, mis. Rp 10.000."""
    return "Rp " + f"{float(nilai):,.0f}".replace(",", ".")


def format_angka(nilai: float) -> str:
    """Format bilangan bulat dengan pemisah ribuan titik."""
    return f"{int(nilai):,}".replace(",", ".")


def cetak_judul(judul: str, keterangan: Sequence[str]) -> None:
    """Cetak banner pembuka pengujian."""
    garis = "=" * 78
    print(garis)
    print(f" {judul}")
    for baris in keterangan:
        print(f" {baris}")
    print(garis)


def cetak_langkah(nomor: int, total: int, judul: str) -> None:
    """Cetak judul langkah pengujian."""
    print(f"\n[{nomor}/{total}] {judul}")


def cetak_info(pesan: str) -> None:
    """Cetak baris informasi di bawah langkah aktif."""
    print(f"      {pesan}")


def cetak_ok(pesan: str) -> None:
    """Cetak baris pemeriksaan yang berhasil."""
    print(f"      OK  {pesan}")


def cetak_penutup_lulus() -> None:
    """Cetak penutup ketika seluruh pemeriksaan lulus."""
    garis = "=" * 78
    print(f"\n{garis}")
    print(" HASIL: SEMUA PEMERIKSAAN LULUS")
    print(garis)


def muat_env() -> dict[str, str]:
    """Baca file .env root proyek tanpa mencetak nilainya."""
    file_env = PROJECT_ROOT / ".env"
    if not file_env.is_file():
        raise Gagal(
            "File .env tidak ditemukan di root proyek. Salin .env.example "
            "menjadi .env lalu sesuaikan kredensial lokal."
        )
    nilai = dotenv_values(file_env)
    return {kunci: nilai for kunci, nilai in nilai.items() if nilai is not None}


def wajibkan_env(env: Mapping[str, str], nama_nama: Sequence[str]) -> None:
    """Pastikan variabel lingkungan yang dibutuhkan tersedia (tanpa menampilkan nilai)."""
    hilang = [nama for nama in nama_nama if not str(env.get(nama, "")).strip()]
    pastikan(
        not hilang,
        "Variabel berikut belum diatur di .env: " + ", ".join(hilang),
    )


def buat_klien_api(api_url: str) -> httpx.AsyncClient:
    """Buat AsyncClient httpx dengan base URL API, mis. http://localhost/api/."""
    return httpx.AsyncClient(
        base_url=api_url.rstrip("/") + "/",
        timeout=httpx.Timeout(20.0, connect=5.0),
    )


def minta_json(response: httpx.Response, status_diharapkan: int, konteks: str) -> Any:
    """Validasi status HTTP lalu kembalikan body JSON dengan pesan error yang jelas."""
    if response.status_code != status_diharapkan:
        potongan = response.text[:300].replace("\n", " ")
        raise Gagal(
            f"{konteks}: diharapkan HTTP {status_diharapkan}, diterima "
            f"{response.status_code}. Respons: {potongan!r}"
        )
    try:
        return response.json()
    except ValueError as exc:
        raise Gagal(f"{konteks}: respons bukan JSON yang valid.") from exc


async def tunggu_transaksi_selesai(
    client: httpx.AsyncClient,
    tx_ids: Sequence[int],
    timeout: float,
    jeda: float = 0.25,
) -> tuple[dict[int, dict[str, Any]], float]:
    """Polling GET /transactions/{id} sampai seluruh transaksi berstatus akhir."""
    if not tx_ids:
        return {}, 0.0

    mulai = time.monotonic()
    while True:
        async def ambil(tx_id: int) -> dict[str, Any]:
            response = await client.get(f"transactions/{tx_id}")
            return minta_json(response, 200, f"GET /transactions/{tx_id}")

        baris = await asyncio.gather(*(ambil(tx_id) for tx_id in tx_ids))
        berdasarkan_id = {int(baris["id"]): baris for baris in baris}
        if all(
            baris["status"] in TERMINAL_STATUSES
            for baris in berdasarkan_id.values()
        ):
            return berdasarkan_id, time.monotonic() - mulai

        terlewati = time.monotonic() - mulai
        if terlewati >= timeout:
            status = ", ".join(
                f"#{tx_id}={berdasarkan_id[tx_id]['status']}" for tx_id in tx_ids
            )
            raise Gagal(
                f"Batas waktu {timeout:.1f} dtk terlampaui saat menunggu transaksi "
                f"selesai diproses worker. Status saat ini: {status}"
            )
        await asyncio.sleep(jeda)


async def _koneksi_postgres(env: Mapping[str, str]) -> asyncpg.Connection:
    """Buka koneksi langsung ke PostgreSQL lokal untuk verifikasi/pembersihan."""
    wajibkan_env(env, ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"])
    port = int(env.get("POSTGRES_PORT") or "5432")
    return await asyncpg.connect(
        host="127.0.0.1",
        port=port,
        user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"],
        database=env["POSTGRES_DB"],
        timeout=10,
    )


def _jumlah_baris_dihapus(status_perintah: str) -> int:
    """Ambil angka dari status perintah asyncpg seperti 'DELETE 6'."""
    try:
        return int(status_perintah.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


async def hapus_produk_uji(
    env: Mapping[str, str],
    product_id: int,
) -> tuple[int, int]:
    """Hapus transaksi milik produk uji lalu produknya dalam satu transaksi SQL."""
    koneksi = await _koneksi_postgres(env)
    try:
        async with koneksi.transaction():
            status_transaksi = await koneksi.execute(
                "DELETE FROM transactions WHERE item_id = $1",
                product_id,
            )
            status_produk = await koneksi.execute(
                "DELETE FROM products WHERE id = $1",
                product_id,
            )
        return (
            _jumlah_baris_dihapus(status_transaksi),
            _jumlah_baris_dihapus(status_produk),
        )
    finally:
        await koneksi.close()


async def hitung_database(env: Mapping[str, str]) -> tuple[int, int]:
    """Kembalikan jumlah baris products dan transactions saat ini."""
    koneksi = await _koneksi_postgres(env)
    try:
        total_produk = await koneksi.fetchval("SELECT COUNT(*) FROM products")
        total_transaksi = await koneksi.fetchval("SELECT COUNT(*) FROM transactions")
        return int(total_produk), int(total_transaksi)
    finally:
        await koneksi.close()


async def bersihkan_cache_produk(env: Mapping[str, str]) -> int:
    """Hapus seluruh key cache 'products:*' di Redis agar data tidak basi."""
    wajibkan_env(env, ["REDIS_PASSWORD"])
    port = int(env.get("REDIS_PORT") or "6379")
    klien = aioredis.Redis(
        host="127.0.0.1",
        port=port,
        password=env["REDIS_PASSWORD"],
        db=0,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    try:
        keys = [key async for key in klien.scan_iter(match="products:*")]
        if not keys:
            return 0
        return int(await klien.delete(*keys))
    finally:
        await klien.aclose()


async def jalankan_compose(
    *args: str,
    timeout: float = 90.0,
) -> subprocess.CompletedProcess[str]:
    """Jalankan 'docker compose ...' dari root proyek tanpa menampilkan kredensial."""
    perintah = ["docker", "compose", *args]

    def _jalankan() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            perintah,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )

    try:
        hasil = await asyncio.to_thread(_jalankan)
    except FileNotFoundError as exc:
        raise Gagal(
            "Perintah 'docker' tidak ditemukan. Pastikan Docker Desktop "
            "terpasang dan tersedia di PATH."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise Gagal(
            f"Perintah 'docker compose {' '.join(args)}' melebihi batas waktu "
            f"{timeout:.0f} dtk."
        ) from exc

    if hasil.returncode != 0:
        keluaran = (hasil.stderr or hasil.stdout or "").strip()
        raise Gagal(
            f"Perintah 'docker compose {' '.join(args)}' gagal "
            f"(exit {hasil.returncode}): {keluaran[:400]}"
        )
    return hasil
