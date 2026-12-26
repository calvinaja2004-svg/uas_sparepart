"""
config.py
Memuat konfigurasi API dari variabel lingkungan/file .env di root proyek.

Kredensial tidak ditulis di kode dan host koneksi antar-container tidak diberi
default "localhost"; semua nilai wajib berasal dari lingkungan atau .env.
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

def _muat_env_lokal() -> None:
    """Muat .env dari folder induk kode atau direktori kerja (untuk pengembangan lokal)."""
    kandidat = [*Path(__file__).resolve().parents, Path.cwd()]
    for folder in kandidat:
        file_env = folder / ".env"
        if file_env.is_file():
            load_dotenv(file_env)
            return


# Di container, konfigurasi disuntikkan lewat env_file sehingga fungsi ini no-op.
_muat_env_lokal()


def _wajib(nama: str) -> str:
    """Ambil variabel lingkungan wajib; gagal cepat jika kosong atau tidak ada."""
    nilai = os.getenv(nama)
    if nilai is None or not nilai.strip():
        raise RuntimeError(
            f"Variabel lingkungan {nama} belum diatur. Periksa file .env."
        )
    return nilai.strip()


def _port(nama: str) -> int:
    """Ambil variabel port dan pastikan berupa angka pada rentang 1-65535."""
    nilai = _wajib(nama)
    try:
        port = int(nilai)
    except ValueError as exc:
        raise RuntimeError(
            f"Variabel {nama} harus berupa angka, bukan {nilai!r}."
        ) from exc
    if not 1 <= port <= 65535:
        raise RuntimeError(f"Variabel {nama} harus berada pada rentang 1-65535.")
    return port


@dataclass(frozen=True)
class Settings:
    """Nilai konfigurasi yang sudah tervalidasi."""

    postgres_host: str
    postgres_port: int
    postgres_user: str
    postgres_password: str
    postgres_db: str
    rabbitmq_url: str
    redis_url: str
    backend_api_url: str


def load_settings() -> Settings:
    """Bangun konfigurasi dari environment; dipanggil saat modul dimuat."""
    return Settings(
        postgres_host=_wajib("POSTGRES_HOST"),
        postgres_port=_port("POSTGRES_PORT"),
        postgres_user=_wajib("POSTGRES_USER"),
        postgres_password=_wajib("POSTGRES_PASSWORD"),
        postgres_db=_wajib("POSTGRES_DB"),
        rabbitmq_url=_wajib("RABBITMQ_URL"),
        redis_url=_wajib("REDIS_URL"),
        backend_api_url=_wajib("BACKEND_API_URL"),
    )


settings = load_settings()
