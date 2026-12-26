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
