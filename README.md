## Video Demo UAS
Tonton demonstrasi aplikasi di YouTube: https://youtu.be/VTngVY1GlN4

# Sistem Manajemen Stok Sparepart Bengkel

Sistem terdistribusi untuk membantu bengkel mengelola stok sparepart, mencatat barang masuk dan keluar, serta memproses transaksi pembelian secara terpusat. Proyek ini disusun bertahap untuk memenuhi tugas UAS Komputasi Paralel dan Terdistribusi.

Pada Tahap 1, repositori ini menyiapkan fondasi infrastruktur lokal:

- **PostgreSQL 16** untuk penyimpanan data utama.
- **Redis 7** untuk cache dan data sementara.
- **RabbitMQ 3 Management** untuk antrean pesan dan tugas latar belakang.
- Kerangka folder `backend/`, `frontend/`, dan `docs/` untuk pengembangan tahap berikutnya.

## Menjalankan Infrastruktur

1. Pastikan Docker Desktop sudah berjalan.
2. Salin `.env.example` menjadi `.env` dan sesuaikan kredensial lokal bila diperlukan.
3. Jalankan layanan:

   ```bash
   docker compose up -d
   ```

4. Periksa status kesehatan layanan:

   ```bash
   docker compose ps
   ```

File `.env` berisi kredensial lokal dan tidak boleh di-commit ke Git.

## Menjalankan Seluruh Layanan (Tahap 5)

Jalankan seluruh stack dengan:

```bash
docker compose up -d --build
docker compose ps
```

Tujuh container yang berjalan: `postgres`, `redis`, `rabbitmq`, `api`, `worker`, `laravel`, dan `nginx`.

- **Web UI Laravel:** <http://localhost/> (Dashboard, Produk, Transaksi, dan tautan API Docs).
- **Swagger UI melalui reverse proxy Nginx:** <http://localhost/api/docs>.
- **FastAPI langsung:** <http://127.0.0.1:8000/docs>.
- **RabbitMQ Management:** <http://127.0.0.1:15672/>.

Frontend Laravel tidak memakai database lokal: sesi dan cache Laravel disimpan sebagai file, sedangkan seluruh data diambil dari FastAPI melalui `BACKEND_API_URL=http://api:8000`. Pastikan `.env` memiliki `APP_KEY` Laravel yang unik; nilai contoh di `.env.example` hanya untuk pengembangan lokal dan harus diganti sebelum produksi. Kunci baru dapat dibuat dengan:

```bash
docker compose run --rm --no-deps laravel php artisan key:generate --show
```

Untuk mengembalikan data ke kondisi awal (12 produk, 0 transaksi):

```bash
docker compose exec api python seed.py --reset
```

## Pengujian Konsistensi dan Fault Tolerance (Tahap 6)

Skrip pengujian dapat dijalankan ulang selama 7 container aktif dan file `.env` tersedia. Jika `.venv` di root belum ada, buat terlebih dahulu dengan `python -m venv .venv` lalu pasang dependensi `backend/api/requirements.txt`.

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe tests\test_race.py
.\.venv\Scripts\python.exe tests\test_fault_tolerance.py
```

Linux/macOS:

```bash
.venv/bin/python tests/test_race.py
.venv/bin/python tests/test_fault_tolerance.py
```

- `tests/test_race.py` membuat produk uji sementara (stok 1, harga 10.000), mengirim 5 transaksi serentak dengan `idempotency_key` berbeda untuk memastikan hanya 1 transaksi `completed` dan stok akhir 0 (tidak negatif), lalu menguji 2 request dengan `idempotency_key` identik agar hanya 1 transaksi dibuat. Secara default produk/transaksi uji dihapus dan cache Redis `products:*` dibersihkan; gunakan `--keep` untuk mempertahankan data uji.
- `tests/test_fault_tolerance.py` menghentikan worker dengan `docker compose stop worker`, memastikan `POST /transactions` tetap dibalas `202 Accepted` berstatus `pending` dan pesan menumpuk di `transaksi_queue`, lalu menyalakan worker kembali dengan `docker compose start worker` dan memverifikasi seluruh transaksi `completed`, stok berkurang akurat, serta antrean kosong. Opsi yang tersedia: `--keep`, `--count N` (default 3), dan `--timeout` (default 60 detik).

## Benchmark Beban dengan Locust (Tahap 7)

Pasang Locust ke virtual environment root bila belum tersedia:

```powershell
.\.venv\Scripts\python.exe -m pip install "locust>=2.20"
```

Linux/macOS: `.venv/bin/python -m pip install "locust>=2.20"`.

Pastikan 7 container aktif, lalu jalankan benchmark headless untuk 3 skenario (20 user, 15 detik per skenario) melalui reverse proxy Nginx `http://localhost`:

```powershell
.\.venv\Scripts\python.exe tests\run_benchmark.py
```

```bash
.venv/bin/python tests/run_benchmark.py
```

Skrip akan menguji `GET /api/products` (cache Redis, dimulai dari cache dingin tanpa warm-up), `GET /api/reports/ringkasan`, dan `POST /api/transactions` (produk uji sementara berstok besar), mencetak tabel ringkasan, lalu membersihkan produk/transaksi uji serta cache Redis sehingga database kembali `products=12`, `transactions=0`. Opsi: `--users N`, `--duration N`, `--spawn-rate N`, `--host URL`, `--stock N`, dan `--drain-timeout N`.

Mode web UI Locust di <http://localhost:8089>:

```powershell
.\.venv\Scripts\python.exe -m locust -f tests\locustfile.py --host http://localhost
```

```bash
.venv/bin/python -m locust -f tests/locustfile.py --host http://localhost
```

Di web UI, pilih kelas `ReadProductsUser` atau `ReadReportsUser`. Untuk `WriteTransactionUser`, siapkan produk uji berstok besar terlebih dahulu dan set `BENCH_ITEM_ID` ke id produk tersebut (misalnya `$env:BENCH_ITEM_ID="13"` di PowerShell atau `export BENCH_ITEM_ID=13` di Linux/macOS). Benchmark headless per skenario juga dapat dijalankan langsung, misalnya:

```powershell
.\.venv\Scripts\python.exe -m locust -f tests\locustfile.py --headless -u 20 -r 20 -t 15s --host http://localhost ReadProductsUser
```

Data uji mode web UI tidak dibersihkan otomatis; hapus transaksi/produk uji atau jalankan `docker compose exec api python seed.py --reset` setelah selesai.
