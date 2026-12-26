@extends('layouts.app')

@use('App\Support\Format')

@section('title', 'Produk')

@section('content')
    <div class="page-head">
        <div>
            <p class="eyebrow">Persediaan</p>
            <h1>Produk Sparepart</h1>
            <p class="page-subtitle">Kelola daftar sparepart, harga, dan stok bengkel.</p>
        </div>
        <div class="page-actions">
            <a href="{{ route('products.create') }}" class="btn btn-primary">
                @include('partials.icon', ['name' => 'plus'])
                <span>Tambah Produk</span>
            </a>
        </div>
    </div>

    @if ($error)
        <div class="alert alert-danger" role="alert">
            <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
            <div>
                <strong>Gagal memuat produk.</strong>
                <span>{{ $error }}</span>
            </div>
        </div>
    @endif

    <div class="card">
        <div class="card-header">
            <div>
                <h2 class="card-title">Daftar Produk</h2>
                <p class="card-subtitle">
                    @if (count($products) > 0)
                        Menampilkan data ke-{{ Format::angka($skip + 1) }}–{{ Format::angka($skip + count($products)) }}@if ($total !== null) dari {{ Format::angka($total) }} produk @endif
                    @else
                        Belum ada produk yang dapat ditampilkan
                    @endif
                </p>
            </div>
            <a href="{{ route('products.index', ['page' => $page]) }}" class="btn btn-secondary btn-sm">
                @include('partials.icon', ['name' => 'refresh'])
                <span>Refresh</span>
            </a>
        </div>

        @if (count($products) > 0)
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>Nama Produk</th>
                            <th>Kategori</th>
                            <th>Merek</th>
                            <th class="num">Harga</th>
                            <th class="num">Stok</th>
                            <th class="actions-col">Aksi</th>
                        </tr>
                    </thead>
                    <tbody>
                        @foreach ($products as $index => $product)
                            @php
                                $id = $product['id'] ?? null;
                                $stok = (int) ($product['stok'] ?? 0);
                            @endphp
                            <tr>
                                <td class="muted">{{ $skip + $index + 1 }}</td>
                                <td>
                                    <div class="item-title">{{ $product['nama'] ?? '-' }}</div>
                                    <div class="item-sub">ID Produk #{{ $id ?? '-' }}</div>
                                </td>
                                <td><span class="chip">{{ $product['kategori'] ?? '-' }}</span></td>
                                <td>{{ $product['merek'] ?? '-' }}</td>
                                <td class="num fw-semibold">{{ Format::rupiah($product['harga'] ?? 0) }}</td>
                                <td class="num">
                                    <span class="stock-pill {{ $stok <= 10 ? 'stock-low' : 'stock-ok' }}">{{ Format::angka($stok) }}</span>
                                </td>
                                <td class="actions-col">
                                    <div class="row-actions">
                                        <a href="{{ route('products.edit', ['id' => $id]) }}" class="btn btn-secondary btn-sm">
                                            @include('partials.icon', ['name' => 'edit'])
                                            <span>Edit</span>
                                        </a>
                                        <form
                                            method="POST"
                                            action="{{ route('products.destroy', ['id' => $id]) }}"
                                            data-confirm="Hapus produk &quot;{{ $product['nama'] ?? '' }}&quot;? Produk yang memiliki riwayat transaksi akan ditolak."
                                        >
                                            @csrf
                                            @method('DELETE')
                                            <input type="hidden" name="page" value="{{ $page }}">
                                            <button type="submit" class="btn btn-ghost-danger btn-sm">
                                                @include('partials.icon', ['name' => 'trash'])
                                                <span>Hapus</span>
                                            </button>
                                        </form>
                                    </div>
                                </td>
                            </tr>
                        @endforeach
                    </tbody>
                </table>
            </div>

            <div class="pagination-bar">
                <span>Halaman <strong>{{ $page }}</strong>@if ($lastPage !== null) dari <strong>{{ $lastPage }}</strong>@endif</span>
                <div class="pagination-actions">
                    @if ($page > 1)
                        <a href="{{ route('products.index', ['page' => $page - 1]) }}" class="btn btn-secondary btn-sm">
                            @include('partials.icon', ['name' => 'arrow-left'])
                            <span>Sebelumnya</span>
                        </a>
                    @else
                        <span class="btn btn-secondary btn-sm is-disabled" aria-disabled="true">
                            @include('partials.icon', ['name' => 'arrow-left'])
                            <span>Sebelumnya</span>
                        </span>
                    @endif

                    @if ($hasNext)
                        <a href="{{ route('products.index', ['page' => $page + 1]) }}" class="btn btn-secondary btn-sm">
                            <span>Berikutnya</span>
                            @include('partials.icon', ['name' => 'arrow-right'])
                        </a>
                    @else
                        <span class="btn btn-secondary btn-sm is-disabled" aria-disabled="true">
                            <span>Berikutnya</span>
                            @include('partials.icon', ['name' => 'arrow-right'])
                        </span>
                    @endif
                </div>
            </div>
        @elseif (! $error)
            <div class="empty-state">
                <span class="empty-icon">@include('partials.icon', ['name' => 'box'])</span>
                <h3>Belum ada produk</h3>
                <p>Tambahkan sparepart pertama agar dapat digunakan pada transaksi pembelian.</p>
                <a href="{{ route('products.create') }}" class="btn btn-primary">
                    @include('partials.icon', ['name' => 'plus'])
                    <span>Tambah Produk</span>
                </a>
            </div>
        @endif
    </div>
@endsection
