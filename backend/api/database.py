"""
database.py
Connection pool asyncpg serta inisialisasi skema PostgreSQL untuk API sparepart.
"""
from typing import Optional

import asyncpg

from config import settings

# Pool global dibuat sekali secara lazy dan dipakai ulang oleh seluruh request.
_pool: Optional[asyncpg.Pool] = None

CREATE_PRODUCTS_TABLE = """
CREATE TABLE IF NOT EXISTS products (
    id         SERIAL PRIMARY KEY,
    nama       VARCHAR(100) NOT NULL,
    kategori   VARCHAR(50)  NOT NULL,
    merek      VARCHAR(50)  NOT NULL,
    harga      NUMERIC(12, 2) NOT NULL CHECK (harga > 0),
    stok       INTEGER NOT NULL CHECK (stok >= 0),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
"""

CREATE_TRANSACTIONS_TABLE = """
CREATE TABLE IF NOT EXISTS transactions (
    id              SERIAL PRIMARY KEY,
    item_id         INTEGER NOT NULL
                    REFERENCES products(id)
                    ON DELETE RESTRICT
                    ON UPDATE CASCADE,
    qty             INTEGER NOT NULL CHECK (qty >= 1),
    total_harga     NUMERIC(12, 2) NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'processing', 'completed', 'failed')),
    idempotency_key VARCHAR(100) UNIQUE,
    error_message   TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
"""

CREATE_INDEX_TRANSACTIONS_ITEM_ID = """
CREATE INDEX IF NOT EXISTS idx_transactions_item_id
ON transactions (item_id);
"""

CREATE_INDEX_TRANSACTIONS_STATUS = """
CREATE INDEX IF NOT EXISTS idx_transactions_status
ON transactions (status);
"""


async def create_pool() -> asyncpg.Pool:
    """Buat connection pool global bila belum ada, lalu kembalikan pool-nya."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            host=settings.postgres_host,
            port=settings.postgres_port,
            user=settings.postgres_user,
            password=settings.postgres_password,
            database=settings.postgres_db,
            min_size=1,
            max_size=10,
            command_timeout=60,
        )
    return _pool


async def get_pool() -> asyncpg.Pool:
    """Ambil pool yang sedang aktif; buat terlebih dahulu jika belum tersedia."""
    if _pool is None:
        return await create_pool()
    return _pool


async def close_pool() -> None:
    """Tutup seluruh koneksi pool dengan rapi saat aplikasi berhenti."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def init_db() -> None:
    """Buat tabel dan index yang dibutuhkan secara idempotent dalam satu transaksi."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(CREATE_PRODUCTS_TABLE)
            await conn.execute(CREATE_TRANSACTIONS_TABLE)
            await conn.execute(CREATE_INDEX_TRANSACTIONS_ITEM_ID)
            await conn.execute(CREATE_INDEX_TRANSACTIONS_STATUS)
