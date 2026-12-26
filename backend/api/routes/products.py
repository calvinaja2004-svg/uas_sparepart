"""
routes/products.py
Endpoint CRUD produk sparepart dengan cache Redis pada daftar produk.
"""
import json
import logging
from decimal import Decimal
from typing import Any

from asyncpg.exceptions import ForeignKeyViolationError
from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import ValidationError

import database as db
from models import ProductCreate, ProductOut, ProductUpdate
from redis_client import get_cache, invalidate_products_cache, set_cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/products", tags=["Products"])

CACHE_TTL = 60
PRODUCT_COLUMNS = "id, nama, kategori, merek, harga, stok, created_at, updated_at"


def _harga_numeric(harga: float) -> Decimal:
    """Konversi harga float dari Pydantic menjadi Decimal untuk kolom NUMERIC."""
    return Decimal(str(harga))


def _produk_json(row: Any) -> dict:
    """Validasi baris database melalui ProductOut lalu ubah ke bentuk JSON-safe."""
    return ProductOut.model_validate(dict(row)).model_dump(mode="json")


@router.get("", response_model=list[ProductOut])
async def list_products(
    response: Response,
    skip: int = Query(0, ge=0, description="Jumlah data yang dilewati"),
    limit: int = Query(10, ge=1, le=100, description="Jumlah data maksimal"),
):
    # Cache hanya untuk daftar produk dengan kombinasi skip dan limit tertentu.
    cache_key = f"products:{skip}:{limit}"
    cached = await get_cache(cache_key)
    if cached is not None:
        try:
            raw_items = json.loads(cached)
            if not isinstance(raw_items, list):
                raise ValueError("format cache bukan list")
            items = [
                ProductOut.model_validate(item).model_dump(mode="json")
                for item in raw_items
            ]
            response.headers["X-Cache"] = "HIT"
            return items
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
            logger.warning(
                "Cache %s tidak valid, mengambil ulang dari database: %s",
                cache_key,
                exc,
            )

    pool = await db.get_pool()
    rows = await pool.fetch(
        f"SELECT {PRODUCT_COLUMNS} FROM products ORDER BY id LIMIT $1 OFFSET $2",
        limit,
        skip,
    )
    items = [_produk_json(row) for row in rows]
    await set_cache(cache_key, json.dumps(items, ensure_ascii=False), ttl=CACHE_TTL)
    response.headers["X-Cache"] = "MISS"
    return items


@router.get("/{product_id}", response_model=ProductOut)
async def get_product(product_id: int):
    pool = await db.get_pool()
    row = await pool.fetchrow(
        f"SELECT {PRODUCT_COLUMNS} FROM products WHERE id = $1",
        product_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produk tidak ditemukan",
        )
    return dict(row)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(data: ProductCreate):
    pool = await db.get_pool()
    row = await pool.fetchrow(
        f"""
        INSERT INTO products (nama, kategori, merek, harga, stok)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING {PRODUCT_COLUMNS}
        """,
        data.nama,
        data.kategori,
        data.merek,
        _harga_numeric(data.harga),
        data.stok,
    )
    await invalidate_products_cache()
    return dict(row)


@router.put("/{product_id}", response_model=ProductOut)
async def update_product(product_id: int, data: ProductUpdate):
    pool = await db.get_pool()
    row = await pool.fetchrow(
        f"""
        UPDATE products
        SET nama = $1,
            kategori = $2,
            merek = $3,
            harga = $4,
            stok = $5,
            updated_at = NOW()
        WHERE id = $6
        RETURNING {PRODUCT_COLUMNS}
        """,
        data.nama,
        data.kategori,
        data.merek,
        _harga_numeric(data.harga),
        data.stok,
        product_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produk tidak ditemukan",
        )
    await invalidate_products_cache()
    return dict(row)


@router.delete("/{product_id}")
async def delete_product(product_id: int):
    pool = await db.get_pool()
    try:
        # FK RESTRICT pada transactions.item_id menjadi pengaman utama integritas data.
        row = await pool.fetchrow(
            "DELETE FROM products WHERE id = $1 RETURNING id",
            product_id,
        )
    except ForeignKeyViolationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Produk sudah memiliki riwayat transaksi dan tidak dapat dihapus",
        )

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produk tidak ditemukan",
        )
    await invalidate_products_cache()
    return {"message": f"Produk {product_id} berhasil dihapus permanen"}
