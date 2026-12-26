#!/usr/bin/env python3
"""
test_race.py
Uji konsistensi stok saat banyak transaksi bersaing (race condition) dan
uji idempotency_key pada sistem manajemen stok sparepart.

Cara menjalankan (dari root proyek, saat 7 container aktif):
    .venv\\Scripts\\python.exe tests\\test_race.py
    .venv/bin/python tests/test_race.py

Opsi:
    --keep       Pertahankan produk dan transaksi uji (tidak dibersihkan).
    --timeout N  Batas waktu menunggu worker dalam detik (default 60).
    --api-url U  Base URL API (default http://localhost/api).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import uuid
from typing import Any

import httpx

try:
    from ._common import (
        DEFAULT_API_URL,
        DEFAULT_TIMEOUT,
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
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        tunggu_transaksi_selesai,
        waktu_wib,
        wajibkan_env,
    )
except ImportError:  # Dijalankan langsung sebagai skrip: python tests/test_race.py
    from _common import (  # type: ignore[no-redef]
        DEFAULT_API_URL,
        DEFAULT_TIMEOUT,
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
        jalankan_utama,
        minta_json,
        muat_env,
        pastikan,
        tunggu_transaksi_selesai,
        waktu_wib,
        wajibkan_env,
    )

HARGA_UJI = 10000
STOK_UJI = 1
QTY_UJI = 1
JUMLAH_REQUEST_RACE = 5


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Uji race condition stok dan idempotency_key transaksi melalui "
            "http://localhost/api."
        )
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Jangan hapus produk/transaksi uji setelah pengujian selesai.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Batas waktu menunggu worker dalam detik (default {DEFAULT_TIMEOUT:.0f}).",
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("TEST_API_URL", DEFAULT_API_URL),
        help=f"Base URL API (default {DEFAULT_API_URL}).",
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout harus lebih besar dari 0")
    return args


async def cari_transaksi_dengan_key(
    client: httpx.AsyncClient,
    key: str,
) -> list[dict[str, Any]]:
    """Ambil seluruh transaksi (paginasi) yang memakai idempotency_key tertentu."""
    cocok: list[dict[str, Any]] = []
    skip = 0
    while True:
        response = await client.get(
            "transactions",
            params={"skip": skip, "limit": 100},
        )
        halaman = minta_json(response, 200, "GET /transactions")
        cocok.extend(
            baris for baris in halaman if baris.get("idempotency_key") == key
        )
        if len(halaman) < 100:
            return cocok
        skip += 100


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

    total_produk, total_transaksi = await hitung_database(env)
    cetak_info(
        f"Kondisi database sekarang: products={total_produk}, "
        f"transactions={total_transaksi}."
    )


async def main() -> None:
    args = parse_args()
    env = muat_env()
    if not args.keep:
        wajibkan_env(
            env,
            ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "REDIS_PASSWORD"],
        )

    cetak_judul(
        "UJI KONSISTENSI RACE CONDITION & IDEMPOTENCY TRANSAKSI",
        [
            f"API target : {args.api_url}",
            f"Waktu      : {waktu_wib()}",
            "Mode       : "
            + (
                "--keep (produk & transaksi uji dipertahankan)"
                if args.keep
                else "default (produk & transaksi uji dibersihkan otomatis)"
            ),
            f"Timeout    : {args.timeout:.0f} detik",
        ],
    )

    product_id: int | None = None
    tx_ids: list[int] = []
    semua_key: list[str] = []
    sudah_dibersihkan = False

    async with buat_klien_api(args.api_url) as api:
        try:
            # ------------------------------------------------------------------
            # 1. Preflight kesehatan API
            # ------------------------------------------------------------------
            cetak_langkah(1, 5, "Memeriksa kesehatan API...")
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

            # ------------------------------------------------------------------
            # 2. Buat produk uji sementara dengan stok 1 dan harga 10000
            # ------------------------------------------------------------------
            cetak_langkah(
                2,
                5,
                f"Membuat produk uji sementara (stok={STOK_UJI}, "
                f"harga={HARGA_UJI})...",
            )
            run_id = uuid.uuid4().hex[:8]
            nama_produk = f"UJI RACE {run_id}"
            response = await api.post(
                "products",
                json={
                    "nama": nama_produk,
                    "kategori": "Pengujian",
                    "merek": "Otomasi",
                    "harga": HARGA_UJI,
                    "stok": STOK_UJI,
                },
            )
            produk = minta_json(response, 201, "POST /products")
            product_id = int(produk["id"])
            pastikan(
                int(produk["stok"]) == STOK_UJI
                and abs(float(produk["harga"]) - HARGA_UJI) < 0.01,
                f"Data produk uji tidak sesuai: stok={produk['stok']} "
                f"harga={produk['harga']}",
            )
            cetak_ok(
                f"Produk uji dibuat: id={product_id} | {nama_produk} | "
                f"stok={produk['stok']} | harga={format_rupiah(produk['harga'])}"
            )

            # ------------------------------------------------------------------
            # 3. Race condition: 5 request serentak dengan key berbeda
            # ------------------------------------------------------------------
            cetak_langkah(
                3,
                5,
                f"UJI RACE: mengirim {JUMLAH_REQUEST_RACE} transaksi qty={QTY_UJI} "
                "serentak dengan idempotency_key berbeda...",
            )
            keys_race = [
                f"uji-race-{run_id}-{nomor}"
                for nomor in range(1, JUMLAH_REQUEST_RACE + 1)
            ]

            async def kirim_transaksi(key: str) -> dict[str, Any]:
                resp = await api.post(
                    "transactions",
                    json={
                        "item_id": product_id,
                        "qty": QTY_UJI,
                        "idempotency_key": key,
                    },
                )
                return minta_json(resp, 202, f"POST /transactions (key={key})")

            respons_race = await asyncio.gather(
                *(kirim_transaksi(key) for key in keys_race)
            )
            for key, baris in zip(keys_race, respons_race):
                pastikan(
                    baris["status"] == "pending",
                    f"Transaksi baru dengan key={key} seharusnya pending, "
                    f"diterima {baris['status']}.",
                )
                cetak_info(
                    f"key={key} -> HTTP 202 | tx_id={baris['id']} | "
                    f"status={baris['status']}"
                )

            ids_race = [int(baris["id"]) for baris in respons_race]
            semua_key.extend(keys_race)
            tx_ids.extend(ids_race)
            pastikan(
                len(set(ids_race)) == JUMLAH_REQUEST_RACE,
                "Setiap idempotency_key berbeda harus menghasilkan transaksi "
                f"berbeda; tx_id yang diterima: {ids_race}.",
            )

            cetak_info(
                f"Menunggu {JUMLAH_REQUEST_RACE} transaksi selesai diproses worker "
                f"(timeout {args.timeout:.0f} dtk)..."
            )
            rows_by_id, elapsed = await tunggu_transaksi_selesai(
                api,
                ids_race,
                timeout=args.timeout,
            )
            hasil_race = [rows_by_id[tx_id] for tx_id in ids_race]
            completed = [
                baris for baris in hasil_race if baris["status"] == "completed"
            ]
            failed = [baris for baris in hasil_race if baris["status"] == "failed"]
            cetak_ok(
                f"Seluruh transaksi mencapai status akhir dalam {elapsed:.2f} dtk."
            )

            cetak_info("Ringkasan race condition:")
            cetak_info(f"  Jumlah completed : {len(completed)}")
            cetak_info(f"  Jumlah failed    : {len(failed)}")
            cetak_info("  Transaksi completed:")
            for baris in completed:
                cetak_info(
                    f"    - tx #{baris['id']} | qty={baris['qty']} | "
                    f"total={format_rupiah(baris['total_harga'])} | "
                    f"status={baris['status']}"
                )
            if not completed:
                cetak_info("    (tidak ada)")
            cetak_info("  Transaksi failed:")
            for baris in failed:
                cetak_info(
                    f"    - tx #{baris['id']} | qty={baris['qty']} | "
                    f"total={format_rupiah(baris['total_harga'])} | "
                    f"status={baris['status']} | "
                    f"error_message={baris['error_message']!r}"
                )
            if not failed:
                cetak_info("    (tidak ada)")

            pastikan(
                len(completed) == 1,
                "Race condition: diharapkan tepat 1 transaksi completed, "
                f"ditemukan {len(completed)}.",
            )
            pastikan(
                len(failed) == JUMLAH_REQUEST_RACE - 1,
                f"Race condition: diharapkan {JUMLAH_REQUEST_RACE - 1} transaksi "
                f"failed, ditemukan {len(failed)}.",
            )
            pastikan(
                all(bool(baris["error_message"]) for baris in failed),
                "Setiap transaksi failed harus memiliki error_message yang jelas.",
            )
            pastikan(
                abs(float(completed[0]["total_harga"]) - HARGA_UJI) < 0.01,
                f"Total harga transaksi completed tidak sesuai: "
                f"{completed[0]['total_harga']} (harapan {HARGA_UJI}).",
            )

            response = await api.get(f"products/{product_id}")
            produk_akhir = minta_json(
                response, 200, f"GET /products/{product_id}"
            )
            stok_akhir = int(produk_akhir["stok"])
            cetak_info(f"  Stok awal         : {STOK_UJI}")
            cetak_info(f"  Stok akhir        : {stok_akhir}")
            pastikan(
                stok_akhir >= 0,
                f"Stok tidak boleh negatif, ditemukan {stok_akhir}.",
            )
            pastikan(
                stok_akhir == 0,
                f"Stok akhir harus 0 setelah tepat 1 transaksi berhasil, "
                f"ditemukan {stok_akhir}.",
            )
            cetak_ok(
                "Stok akhir 0 (tidak negatif): tidak terjadi overselling."
            )

            # ------------------------------------------------------------------
            # 4. Idempotency: 2 request dengan idempotency_key sama
            # ------------------------------------------------------------------
            cetak_langkah(
                4,
                5,
                "UJI IDEMPOTENCY: mengisi ulang stok uji menjadi 1, lalu "
                "mengirim 2 request dengan idempotency_key identik...",
            )
            response = await api.put(
                f"products/{product_id}",
                json={
                    "nama": produk["nama"],
                    "kategori": produk["kategori"],
                    "merek": produk["merek"],
                    "harga": produk["harga"],
                    "stok": STOK_UJI,
                },
            )
            produk = minta_json(
                response, 200, f"PUT /products/{product_id} (isi ulang stok)"
            )
            pastikan(
                int(produk["stok"]) == STOK_UJI,
                f"Gagal mengisi ulang stok uji menjadi {STOK_UJI}: "
                f"stok={produk['stok']}",
            )
            cetak_info(
                f"Stok uji diisi ulang menjadi {produk['stok']} melalui "
                f"PUT /products/{product_id}."
            )

            key_sama = f"uji-idem-{run_id}"

            async def kirim_idem() -> dict[str, Any]:
                resp = await api.post(
                    "transactions",
                    json={
                        "item_id": product_id,
                        "qty": QTY_UJI,
                        "idempotency_key": key_sama,
                    },
                )
                return minta_json(
                    resp,
                    202,
                    f"POST /transactions (key identik={key_sama})",
                )

            respons_idem = await asyncio.gather(kirim_idem(), kirim_idem())
            for label, baris in zip(("Request A", "Request B"), respons_idem):
                pastikan(
                    baris["status"] == "pending",
                    f"{label} seharusnya mendapat transaksi pending, "
                    f"diterima {baris['status']}.",
                )
                cetak_info(
                    f"{label} (key={key_sama}) -> HTTP 202 | "
                    f"tx_id={baris['id']} | status={baris['status']}"
                )

            id_pertama = int(respons_idem[0]["id"])
            id_kedua = int(respons_idem[1]["id"])
            pastikan(
                id_pertama == id_kedua,
                "Idempotency gagal: dua request dengan key sama menghasilkan "
                f"tx_id berbeda ({id_pertama} vs {id_kedua}).",
            )
            cetak_ok(
                f"Kedua respons menunjuk transaksi yang sama: tx_id={id_pertama}."
            )

            semua_key.append(key_sama)
            if id_pertama not in tx_ids:
                tx_ids.append(id_pertama)

            cetak_info("Menunggu transaksi idempotency selesai diproses worker...")
            rows_idem, elapsed_idem = await tunggu_transaksi_selesai(
                api,
                [id_pertama],
                timeout=args.timeout,
            )
            baris_idem = rows_idem[id_pertama]
            pastikan(
                baris_idem["status"] == "completed",
                f"Transaksi idempotency #{id_pertama} berstatus "
                f"{baris_idem['status']} (error_message="
                f"{baris_idem['error_message']!r}); diharapkan completed.",
            )
            cetak_ok(
                f"Transaksi #{id_pertama} selesai dengan status completed dalam "
                f"{elapsed_idem:.2f} dtk."
            )

            cocok = await cari_transaksi_dengan_key(api, key_sama)
            cetak_info(
                f"Jumlah transaksi dengan key tersebut: {len(cocok)} "
                "(diharapkan 1)."
            )
            pastikan(
                len(cocok) == 1,
                f"Idempotency gagal: ditemukan {len(cocok)} transaksi dengan "
                f"key={key_sama} (diharapkan tepat 1).",
            )
            pastikan(
                int(cocok[0]["id"]) == id_pertama,
                "Transaksi yang tersimpan dengan key idempotency tidak sama "
                f"dengan respons API (tersimpan #{cocok[0]['id']}, "
                f"respons #{id_pertama}).",
            )

            response = await api.get(f"products/{product_id}")
            produk_idem = minta_json(
                response, 200, f"GET /products/{product_id} (setelah idempotency)"
            )
            stok_idem = int(produk_idem["stok"])
            cetak_info(
                f"Stok akhir setelah 2 request dengan key identik: {stok_idem}"
            )
            pastikan(
                stok_idem == 0,
                f"Stok seharusnya berkurang tepat 1 kali menjadi 0, "
                f"ditemukan {stok_idem}.",
            )
            cetak_ok(
                "Idempotency bekerja: hanya 1 transaksi dibuat dan stok hanya "
                "berkurang 1 kali."
            )

            # ------------------------------------------------------------------
            # 5. Pembersihan data uji (default) atau pertahankan (--keep)
            # ------------------------------------------------------------------
            if args.keep:
                cetak_langkah(5, 5, "Mempertahankan data uji (--keep)...")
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
                cetak_langkah(5, 5, "Membersihkan data uji...")
                await bersihkan_data_uji(env, api, product_id, len(tx_ids))
                sudah_dibersihkan = True

            cetak_penutup_lulus()
        finally:
            # Jika pengujian gagal sebelum langkah pembersihan, tetap upayakan
            # pembersihan data uji agar database tidak meninggalkan sisa.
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
