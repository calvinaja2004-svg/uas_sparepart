"""
seed.py
Seeder idempotent untuk 12 produk awal sparepart bengkel.

Pemakaian (dari folder backend/api):
    python seed.py          # tambahkan produk yang belum ada, tanpa duplikasi
    python seed.py --reset  # kosongkan transactions & products, lalu isi ulang
"""
import asyncio
import sys
from decimal import Decimal

import database as db

# (nama, kategori, merek, harga, stok)
PRODUCTS = [
    ("Kampas Rem Depan Beat", "Rem", "Honda Genuine Parts", Decimal("45000.00"), 150),
    ("Kampas Rem Belakang Vario", "Rem", "Honda Genuine Parts", Decimal("38000.00"), 120),
    ("Oli Mesin 0.8L", "Pelumas", "Yamalube", Decimal("52000.00"), 200),
    ("Oli Gardan 120ml", "Pelumas", "Federal", Decimal("15000.00"), 180),
    ("Busi Iridium", "Kelistrikan", "NGK", Decimal("85000.00"), 100),
    ("Aki Kering 12V 5Ah", "Kelistrikan", "GS Astra", Decimal("210000.00"), 100),
    ("Filter Udara Mio", "Mesin", "Yamaha Genuine Parts", Decimal("40000.00"), 130),
    ("Rantai Keteng 428H", "Penggerak", "SSS", Decimal("120000.00"), 100),
    ("Ban Tubeless 80/90-14", "Roda", "FDR", Decimal("175000.00"), 110),
    ("V-Belt Nmax", "Penggerak", "Yamaha Genuine Parts", Decimal("185000.00"), 100),
    ("Lampu Depan LED", "Kelistrikan", "Osram", Decimal("95000.00"), 140),
    ("Kabel Gas Universal", "Kontrol", "Aspira", Decimal("25000.00"), 160),
]

# Insert hanya jika nama belum ada; skema tidak memberi UNIQUE pada kolom nama.
INSERT_PRODUCT_IF_MISSING = """
INSERT INTO products (nama, kategori, merek, harga, stok)
SELECT $1::varchar(100), $2::varchar(50), $3::varchar(50),
       $4::numeric(12, 2), $5::integer
WHERE NOT EXISTS (
    SELECT 1 FROM products WHERE nama = $1::varchar(100)
)
"""


async def seed_products(reset: bool = False) -> tuple[int, int]:
    """Isi produk awal dan kembalikan (jumlah_ditambahkan, jumlah_dilewati)."""
    await db.init_db()
    pool = await db.get_pool()
    ditambahkan = 0
    dilewati = 0

    async with pool.acquire() as conn:
        async with conn.transaction():
            if reset:
                # TRUNCATE kedua tabel sekaligus aman terhadap foreign key transactions.
                await conn.execute(
                    "TRUNCATE TABLE transactions, products RESTART IDENTITY"
                )
            else:
                # Kunci tabel agar dua proses seeder tidak menyisipkan data ganda.
                await conn.execute(
                    "LOCK TABLE products IN SHARE ROW EXCLUSIVE MODE"
                )

            for produk in PRODUCTS:
                status = await conn.execute(INSERT_PRODUCT_IF_MISSING, *produk)
                if status.endswith(" 1"):
                    ditambahkan += 1
                else:
                    dilewati += 1

    return ditambahkan, dilewati


async def main() -> None:
    argumen = set(sys.argv[1:])
    argumen_tidak_dikenal = argumen - {"--reset"}
    if argumen_tidak_dikenal:
        raise SystemExit(
            "Argumen tidak dikenal: " + ", ".join(sorted(argumen_tidak_dikenal))
        )

    reset = "--reset" in argumen
    try:
        ditambahkan, dilewati = await seed_products(reset=reset)
        pool = await db.get_pool()
        total_produk = await pool.fetchval("SELECT COUNT(*) FROM products")
        total_transaksi = await pool.fetchval("SELECT COUNT(*) FROM transactions")
        label = "Reset dan seed" if reset else "Seed"
        print(
            f"{label} selesai: {ditambahkan} produk ditambahkan, {dilewati} dilewati. "
            f"Total produk={total_produk}, transaksi={total_transaksi}."
        )
    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
