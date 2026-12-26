Video Demo YouTube (Unlisted): [akan diisi setelah video diunggah]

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
