"""
locustfile.py
Skenario benchmark beban Locust untuk proyek UAS sparepart.

Semua request melewati reverse proxy Nginx di http://localhost:
  - ReadProductsUser   : GET /api/products?skip=0&limit=10 (cache Redis)
  - ReadReportsUser    : GET /api/reports/ringkasan (agregasi PostgreSQL)
  - WriteTransactionUser: POST /api/transactions (tulis asinkron ke RabbitMQ)

Contoh menjalankan per skenario (headless):
  .venv\\Scripts\\python.exe -m locust -f tests\\locustfile.py --headless ^
      -u 20 -r 20 -t 15s --host http://localhost ReadProductsUser
  .venv\\Scripts\\python.exe -m locust -f tests\\locustfile.py --headless ^
      -u 20 -r 20 -t 15s --host http://localhost ReadReportsUser

Untuk WriteTransactionUser, runner tests/run_benchmark.py menyiapkan produk uji
dan mengatur variabel lingkungan BENCH_ITEM_ID. Jika dijalankan manual:
  set BENCH_ITEM_ID=<id_produk_stok_besar>   (Windows CMD)
  $env:BENCH_ITEM_ID="<id_produk>"           (PowerShell)

Mode web UI (pilih kelas User di http://localhost:8089):
  .venv\\Scripts\\python.exe -m locust -f tests\\locustfile.py --host http://localhost
"""
from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task

DEFAULT_HOST = "http://localhost"

# Path endpoint yang diuji melalui reverse proxy Nginx.
PRODUCTS_PATH = "/api/products?skip=0&limit=10"
REPORTS_PATH = "/api/reports/ringkasan"
TRANSACTIONS_PATH = "/api/transactions"

# Nama statistik Locust agar mudah dibaca pada CSV dan ringkasan.
NAME_PRODUCTS = "GET /api/products?skip=0&limit=10"
NAME_REPORTS = "GET /api/reports/ringkasan"
NAME_TRANSACTIONS = "POST /api/transactions"


class ReadProductsUser(HttpUser):
    """Skenario baca daftar produk; request berulang dilayani cache Redis."""

    host = DEFAULT_HOST
    weight = 1
    # Jeda antar-request per user: rata-rata 0,1 detik.
    wait_time = between(0.05, 0.15)

    @task
    def baca_produk(self):
        with self.client.get(
            PRODUCTS_PATH,
            name=NAME_PRODUCTS,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )
                return
            try:
                data = response.json()
            except ValueError:
                response.failure("Respons bukan JSON yang valid")
                return
            if not isinstance(data, list):
                response.failure("Respons daftar produk bukan array JSON")
                return
            response.success()


class ReadReportsUser(HttpUser):
    """Skenario baca ringkasan laporan stok dan transaksi."""

    host = DEFAULT_HOST
    weight = 1
    # Jeda antar-request per user: rata-rata 0,1 detik.
    wait_time = between(0.05, 0.15)

    @task
    def baca_ringkasan(self):
        with self.client.get(
            REPORTS_PATH,
            name=NAME_REPORTS,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )
                return
            try:
                data = response.json()
            except ValueError:
                response.failure("Respons bukan JSON yang valid")
                return
            kolom_wajib = ("total_produk", "total_stok", "total_transaksi")
            if not isinstance(data, dict) or any(
                kolom not in data for kolom in kolom_wajib
            ):
                response.failure(f"Format ringkasan tidak sesuai: {data!r}")
                return
            response.success()


class WriteTransactionUser(HttpUser):
    """Skenario tulis transaksi asinkron ke RabbitMQ dengan idempotency UUID."""

    host = DEFAULT_HOST
    weight = 1
    # Jeda lebih longgar agar laju tulis tidak membanjiri antrean RabbitMQ.
    wait_time = between(0.25, 0.5)

    def on_start(self):
        """Ambil item_id produk uji dari environment yang disiapkan runner."""
        nilai = os.environ.get("BENCH_ITEM_ID", "").strip()
        if not nilai:
            raise RuntimeError(
                "BENCH_ITEM_ID belum diatur. Jalankan lewat "
                "tests/run_benchmark.py atau set BENCH_ITEM_ID ke id produk "
                "uji dengan stok besar."
            )
        try:
            self.item_id = int(nilai)
        except ValueError as exc:
            raise RuntimeError(
                f"BENCH_ITEM_ID harus berupa angka, diterima {nilai!r}."
            ) from exc
        if self.item_id < 1:
            raise RuntimeError("BENCH_ITEM_ID harus lebih besar dari 0.")
        self.qty = 1

    @task
    def tulis_transaksi(self):
        payload = {
            "item_id": self.item_id,
            "qty": self.qty,
            # UUID unik per request mencegah duplikasi transaksi.
            "idempotency_key": str(uuid.uuid4()),
        }
        with self.client.post(
            TRANSACTIONS_PATH,
            json=payload,
            name=NAME_TRANSACTIONS,
            catch_response=True,
        ) as response:
            if response.status_code != 202:
                response.failure(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )
                return
            try:
                data = response.json()
            except ValueError:
                response.failure("Respons bukan JSON yang valid")
                return
            if data.get("status") != "pending" or not data.get("id"):
                response.failure(f"Respons transaksi tidak sesuai: {data!r}")
                return
            response.success()
