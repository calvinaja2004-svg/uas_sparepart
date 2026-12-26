"""
routes/transactions.py
Endpoint pembuatan dan pembacaan transaksi; stok tidak dipotong di API.
"""
import logging
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

import database as db
from models import TransactionCreate, TransactionOut
from rabbitmq_client import publish_transaction

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/transactions", tags=["Transactions"])

TRANSACTION_COLUMNS = (
    "id, item_id, qty, total_harga, status, idempotency_key, "
    "error_message, created_at, updated_at"
)
VALID_STATUSES = ("pending", "processing", "completed", "failed")
HTTP_422 = 422


@router.post("", response_model=TransactionOut, status_code=status.HTTP_202_ACCEPTED)
async def create_transaction(data: TransactionCreate):
    pool = await db.get_pool()

    # 1. Produk harus terdaftar sebelum transaksi dibuat.
    product = await pool.fetchrow(
        "SELECT id, harga FROM products WHERE id = $1",
        data.item_id,
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produk tidak terdaftar",
        )

    # 2. Idempotency: request ulang dengan key yang sama mengembalikan transaksi lama.
    if data.idempotency_key is not None:
        existing = await pool.fetchrow(
            f"SELECT {TRANSACTION_COLUMNS} FROM transactions WHERE idempotency_key = $1",
            data.idempotency_key,
        )
        if existing is not None:
            return dict(existing)

    # 3. Simpan transaksi pending; pemotongan stok dilakukan worker secara atomik.
    total_harga: Decimal = product["harga"] * data.qty
    row = await pool.fetchrow(
        f"""
        INSERT INTO transactions (item_id, qty, total_harga, status, idempotency_key)
        VALUES ($1, $2, $3, 'pending', $4)
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING {TRANSACTION_COLUMNS}
        """,
        data.item_id,
        data.qty,
        total_harga,
        data.idempotency_key,
    )

    # Jika dua request idempotency_key sama datang bersamaan, salah satu akan
    # mendapat row=None dari ON CONFLICT dan mengembalikan transaksi pemenang.
    if row is None:
        existing = await pool.fetchrow(
            f"SELECT {TRANSACTION_COLUMNS} FROM transactions WHERE idempotency_key = $1",
            data.idempotency_key,
        )
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Transaksi dengan idempotency_key tersebut sudah diproses",
            )
        return dict(existing)

    # 4. Kirim tugas ke RabbitMQ; hanya transaksi baru yang dikirim ke queue.
    payload = {
        "transaction_id": row["id"],
        "item_id": row["item_id"],
        "qty": row["qty"],
    }
    try:
        await publish_transaction(payload)
    except Exception as exc:
        logger.exception("Gagal mengirim transaksi %s ke RabbitMQ", row["id"])
        try:
            await pool.execute(
                """
                UPDATE transactions
                SET status = 'failed',
                    error_message = $1,
                    updated_at = NOW()
                WHERE id = $2
                """,
                "Gagal mengirim pesan ke antrean RabbitMQ",
                row["id"],
            )
        except Exception:
            logger.exception("Gagal menandai transaksi %s sebagai failed", row["id"])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gagal mengirim transaksi ke antrean RabbitMQ",
        ) from exc

    return dict(row)


@router.get("", response_model=list[TransactionOut])
async def list_transactions(
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        description="Filter status: pending, processing, completed, atau failed",
    ),
    skip: int = Query(0, ge=0, description="Jumlah data yang dilewati"),
    limit: int = Query(10, ge=1, le=100, description="Jumlah data maksimal"),
):
    # String kosong (?status=) diperlakukan sebagai tanpa filter.
    if status_filter is not None:
        if status_filter.strip() == "":
            status_filter = None
        elif status_filter not in VALID_STATUSES:
            raise HTTPException(
                status_code=HTTP_422,
                detail=(
                    "Status transaksi tidak valid; gunakan salah satu: "
                    + ", ".join(VALID_STATUSES)
                ),
            )

    pool = await db.get_pool()
    if status_filter is not None:
        rows = await pool.fetch(
            f"""
            SELECT {TRANSACTION_COLUMNS}
            FROM transactions
            WHERE status = $1
            ORDER BY id DESC
            LIMIT $2 OFFSET $3
            """,
            status_filter,
            limit,
            skip,
        )
    else:
        rows = await pool.fetch(
            f"""
            SELECT {TRANSACTION_COLUMNS}
            FROM transactions
            ORDER BY id DESC
            LIMIT $1 OFFSET $2
            """,
            limit,
            skip,
        )
    return [dict(row) for row in rows]


@router.get("/{trx_id}", response_model=TransactionOut)
async def get_transaction(trx_id: int):
    pool = await db.get_pool()
    row = await pool.fetchrow(
        f"SELECT {TRANSACTION_COLUMNS} FROM transactions WHERE id = $1",
        trx_id,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transaksi tidak ditemukan",
        )
    return dict(row)
