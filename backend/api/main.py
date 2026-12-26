"""
main.py
Inisialisasi aplikasi FastAPI, lifespan koneksi, dan registrasi seluruh router.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

import database as db
from rabbitmq_client import close_rabbitmq, connect_rabbitmq
from redis_client import close_redis, connect_redis
from routes import products, reports, transactions


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Buka koneksi saat startup dan tutup semuanya saat shutdown."""
    await db.create_pool()
    try:
        await db.init_db()
        await connect_redis()
        await connect_rabbitmq()
        yield
    finally:
        # Tutup dalam urutan terbalik dari proses pembukaan.
        await close_rabbitmq()
        await close_redis()
        await db.close_pool()


app = FastAPI(
    title="API Manajemen Stok Sparepart Bengkel",
    description=(
        "REST API sparepart bengkel dengan PostgreSQL, cache Redis, "
        "dan antrean transaksi RabbitMQ."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Daftarkan seluruh router API.
app.include_router(products.router)
app.include_router(transactions.router)
app.include_router(reports.router)


@app.get("/", tags=["Root"])
async def root():
    return {
        "app": "API Manajemen Stok Sparepart Bengkel",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok", "service": "api"}
