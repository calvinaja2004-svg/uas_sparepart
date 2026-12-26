"""
redis_client.py
Klien cache Redis asinkron dengan fallback aman saat Redis tidak merespons.
"""
import json
import logging
from typing import Any, Optional

import redis.asyncio as aioredis

from config import settings

logger = logging.getLogger(__name__)

_client: Optional[aioredis.Redis] = None


async def connect_redis() -> None:
    """Siapkan klien Redis; kegagalan koneksi hanya dicatat sebagai peringatan."""
    global _client
    if _client is not None:
        return

    client = aioredis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
    )
    # Klien tetap disimpan agar redis.asyncio dapat mencoba reconnect otomatis.
    _client = client
    try:
        await client.ping()
        logger.info("Terhubung ke Redis.")
    except Exception as exc:
        logger.warning(
            "Redis belum dapat dihubungi (%s). API tetap berjalan tanpa cache.", exc
        )


async def close_redis() -> None:
    """Tutup koneksi Redis dengan rapi; error saat menutup hanya dicatat."""
    global _client
    if _client is None:
        return
    try:
        await _client.aclose()
    except Exception as exc:
        logger.warning("Gagal menutup koneksi Redis dengan rapi: %s", exc)
    finally:
        _client = None


async def get_cache(key: str) -> Optional[str]:
    """Ambil nilai cache; kembalikan None bila key tidak ada atau Redis bermasalah."""
    if _client is None:
        return None
    try:
        return await _client.get(key)
    except Exception as exc:
        logger.warning("Gagal membaca cache Redis untuk key %s: %s", key, exc)
        return None


async def set_cache(key: str, value: Any, ttl: int = 60) -> bool:
    """Simpan nilai cache dengan TTL; nilai non-string disimpan sebagai JSON."""
    if _client is None:
        return False
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    try:
        await _client.set(key, value, ex=ttl)
        return True
    except Exception as exc:
        logger.warning("Gagal menyimpan cache Redis untuk key %s: %s", key, exc)
        return False


async def invalidate_products_cache() -> int:
    """Hapus semua key berawalan 'products:'; kembalikan jumlah key yang dihapus."""
    if _client is None:
        return 0
    try:
        keys = [key async for key in _client.scan_iter(match="products:*")]
        if not keys:
            return 0
        return int(await _client.delete(*keys))
    except Exception as exc:
        logger.warning("Gagal menghapus cache produk di Redis: %s", exc)
        return 0
