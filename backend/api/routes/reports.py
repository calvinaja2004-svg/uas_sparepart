"""
routes/reports.py
Endpoint laporan agregat stok dan transaksi.
"""
from fastapi import APIRouter

import database as db
from models import RingkasanLaporanOut

router = APIRouter(prefix="/reports", tags=["Reports"])

# Satu query agregat untuk produk dan transaksi agar laporan konsisten.
RINGKASAN_SQL = """
WITH ringkasan_produk AS (
    SELECT
        COUNT(*)::int AS total_produk,
        COALESCE(SUM(stok), 0)::bigint AS total_stok,
        COALESCE(SUM(harga * stok), 0) AS total_nilai_stok
    FROM products
),
ringkasan_transaksi AS (
    SELECT
        COUNT(*)::int AS total_transaksi,
        COUNT(*) FILTER (WHERE status = 'pending')::int AS transaksi_pending,
        COUNT(*) FILTER (WHERE status = 'processing')::int AS transaksi_processing,
        COUNT(*) FILTER (WHERE status = 'completed')::int AS transaksi_completed,
        COUNT(*) FILTER (WHERE status = 'failed')::int AS transaksi_failed,
        COALESCE(
            SUM(total_harga) FILTER (WHERE status = 'completed'), 0
        ) AS total_pendapatan
    FROM transactions
)
SELECT *
FROM ringkasan_produk
CROSS JOIN ringkasan_transaksi;
"""


@router.get("/ringkasan", response_model=RingkasanLaporanOut)
async def get_ringkasan():
    pool = await db.get_pool()
    row = await pool.fetchrow(RINGKASAN_SQL)
    return dict(row)
