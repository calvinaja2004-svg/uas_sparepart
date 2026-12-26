@extends('layouts.app')

@section('title', $product ? 'Edit Produk' : 'Tambah Produk')

@section('content')
    <div class="page-head">
        <div>
            <p class="eyebrow">Persediaan</p>
            <h1>{{ $product ? 'Edit Produk' : 'Tambah Produk' }}</h1>
            <p class="page-subtitle">
                {{ $product ? 'Perbarui data sparepart lalu simpan perubahan ke FastAPI.' : 'Lengkapi data sparepart baru untuk ditambahkan ke persediaan.' }}
            </p>
        </div>
        <div class="page-actions">
            <a href="{{ route('products.index') }}" class="btn btn-secondary">
                @include('partials.icon', ['name' => 'arrow-left'])
                <span>Kembali</span>
            </a>
        </div>
    </div>

    <div class="card form-card">
        <div class="card-header">
            <div>
                <h2 class="card-title">{{ $product ? 'Form Edit Produk' : 'Form Produk Baru' }}</h2>
                <p class="card-subtitle">
                    @if ($product)
                        ID Produk #{{ $product['id'] ?? '-' }} · Data dikirim ke endpoint PUT /products/{{ $product['id'] ?? '' }}
                    @else
                        Data dikirim ke endpoint POST /products melalui backend FastAPI
                    @endif
                </p>
            </div>
        </div>

        <div class="card-body">
            <form
                method="POST"
                action="{{ $product ? route('products.update', ['id' => $product['id']]) : route('products.store') }}"
                novalidate
            >
                @csrf
                @if ($product)
                    @method('PUT')
                @endif

                <div class="form-grid">
                    <div class="field full">
                        <label for="nama">Nama Produk</label>
                        <input
                            type="text"
                            id="nama"
                            name="nama"
                            maxlength="100"
                            class="input @error('nama') is-invalid @enderror"
                            placeholder="Contoh: Kampas Rem Depan Beat"
                            value="{{ old('nama', $product['nama'] ?? '') }}"
                            required
                        >
                        @error('nama')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Nama sparepart yang tampil di daftar produk dan transaksi.</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="kategori">Kategori</label>
                        <input
                            type="text"
                            id="kategori"
                            name="kategori"
                            maxlength="50"
                            class="input @error('kategori') is-invalid @enderror"
                            placeholder="Contoh: Rem, Pelumas, Kelistrikan"
                            value="{{ old('kategori', $product['kategori'] ?? '') }}"
                            required
                        >
                        @error('kategori')
                            <span class="error-text">{{ $message }}</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="merek">Merek</label>
                        <input
                            type="text"
                            id="merek"
                            name="merek"
                            maxlength="50"
                            class="input @error('merek') is-invalid @enderror"
                            placeholder="Contoh: Honda Genuine Parts"
                            value="{{ old('merek', $product['merek'] ?? '') }}"
                            required
                        >
                        @error('merek')
                            <span class="error-text">{{ $message }}</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="harga">Harga (Rp)</label>
                        <input
                            type="number"
                            id="harga"
                            name="harga"
                            min="1"
                            step="0.01"
                            inputmode="decimal"
                            class="input @error('harga') is-invalid @enderror"
                            placeholder="Contoh: 45000"
                            value="{{ old('harga', $product['harga'] ?? '') }}"
                            required
                        >
                        @error('harga')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Gunakan angka tanpa titik pemisah ribuan.</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="stok">Stok (unit)</label>
                        <input
                            type="number"
                            id="stok"
                            name="stok"
                            min="0"
                            step="1"
                            inputmode="numeric"
                            class="input @error('stok') is-invalid @enderror"
                            placeholder="Contoh: 150"
                            value="{{ old('stok', $product['stok'] ?? '') }}"
                            required
                        >
                        @error('stok')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Stok awal atau stok terkini, tidak boleh negatif.</span>
                        @enderror
                    </div>
                </div>

                <div class="form-actions">
                    <button type="submit" class="btn btn-primary">
                        @include('partials.icon', ['name' => $product ? 'check-circle' : 'plus'])
                        <span>{{ $product ? 'Simpan Perubahan' : 'Tambah Produk' }}</span>
                    </button>
                    <a href="{{ route('products.index') }}" class="btn btn-secondary">Batal</a>
                </div>
            </form>
        </div>
    </div>
@endsection
