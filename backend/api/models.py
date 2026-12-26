"""
models.py
Skema Pydantic v2 untuk validasi request dan serialisasi response API.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

StatusTransaksi = Literal["pending", "processing", "completed", "failed"]


class ProductBase(BaseModel):
    """Atribut dasar produk yang dipakai untuk create, update, dan output."""

    model_config = ConfigDict(str_strip_whitespace=True)

    nama: str = Field(
        ..., min_length=1, max_length=100, examples=["Kampas Rem Depan Beat"]
    )
    kategori: str = Field(..., min_length=1, max_length=50, examples=["Rem"])
    merek: str = Field(
        ..., min_length=1, max_length=50, examples=["Honda Genuine Parts"]
    )
    harga: float = Field(..., gt=0, examples=[45000])
    stok: int = Field(..., ge=0, examples=[150])


class ProductCreate(ProductBase):
    """Payload untuk membuat produk baru (POST /products)."""


class ProductUpdate(ProductBase):
    """Payload untuk memperbarui produk secara penuh (PUT /products/{id})."""


class ProductOut(ProductBase):
    """Representasi produk yang dikembalikan oleh API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class TransactionCreate(BaseModel):
    """Payload untuk membuat transaksi pembelian (POST /transactions)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    item_id: int = Field(..., ge=1, examples=[1])
    qty: int = Field(..., ge=1, examples=[1])
    idempotency_key: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100,
        examples=["trx-2026-0001"],
    )


class TransactionOut(BaseModel):
    """Representasi transaksi yang dikembalikan oleh API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    qty: int
    total_harga: float
    status: StatusTransaksi
    idempotency_key: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RingkasanLaporanOut(BaseModel):
    """Ringkasan agregat untuk endpoint GET /reports/ringkasan."""

    total_produk: int = Field(..., ge=0)
    total_stok: int = Field(..., ge=0)
    total_nilai_stok: float = Field(..., ge=0)
    total_transaksi: int = Field(..., ge=0)
    transaksi_pending: int = Field(..., ge=0)
    transaksi_processing: int = Field(..., ge=0)
    transaksi_completed: int = Field(..., ge=0)
    transaksi_failed: int = Field(..., ge=0)
    total_pendapatan: float = Field(..., ge=0)
