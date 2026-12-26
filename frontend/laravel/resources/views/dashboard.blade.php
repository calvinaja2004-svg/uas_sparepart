@extends('layouts.app')

@use('App\Support\Format')

@section('title', 'Dashboard')

@section('content')
    <div class="page-head">
        <div>
            <p class="eyebrow">Ringkasan</p>
            <h1>Dashboard Bengkel</h1>
            <p class="page-subtitle">Pantau persediaan sparepart dan status transaksi dari satu halaman.</p>
        </div>
        <div class="page-actions">
            <a href="{{ route('dashboard') }}" class="btn btn-secondary">
                @include('partials.icon', ['name' => 'refresh'])
                <span>Refresh</span>
            </a>
            <a href="{{ route('transactions.index') }}" class="btn btn-primary">
                @include('partials.icon', ['name' => 'plus'])
                <span>Buat Transaksi</span>
            </a>
        </div>
    </div>

    @if ($error)
        <div class="alert alert-danger" role="alert">
            <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
            <div>
                <strong>Gagal memuat ringkasan.</strong>
                <span>{{ $error }}</span>
            </div>
        </div>
    @endif

    @if ($ringkasan)
        <div class="section-head">
            <div>
                <h2>Ringkasan Persediaan</h2>
                <p>Kondisi stok sparepart saat ini.</p>
            </div>
            <span class="section-note">Sumber: GET /api/reports/ringkasan</span>
        </div>

        <div class="stats-grid">
            <article class="stat-card accent-blue">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Total Produk</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['total_produk'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-blue">@include('partials.icon', ['name' => 'box'])</span>
                </div>
                <p class="stat-note">Jenis sparepart terdaftar</p>
            </article>

            <article class="stat-card accent-teal">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Total Stok</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['total_stok'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-teal">@include('partials.icon', ['name' => 'layers'])</span>
                </div>
                <p class="stat-note">Total unit barang di gudang</p>
            </article>

            <article class="stat-card accent-violet">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Nilai Persediaan</p>
                        <p class="stat-value money">{{ Format::rupiah($ringkasan['total_nilai_stok'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-violet">@include('partials.icon', ['name' => 'wallet'])</span>
                </div>
                <p class="stat-note">Akumulasi harga × stok seluruh produk</p>
            </article>
        </div>

        <div class="section-head">
            <div>
                <h2>Ringkasan Transaksi</h2>
                <p>Jumlah transaksi per status dan omzet dari transaksi selesai.</p>
            </div>
        </div>

        <div class="stats-grid stats-grid-compact">
            <article class="stat-card accent-slate">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Total Transaksi</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['total_transaksi'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-slate">@include('partials.icon', ['name' => 'receipt'])</span>
                </div>
                <p class="stat-note">Seluruh transaksi tercatat</p>
            </article>

            <article class="stat-card accent-orange">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Pending</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['transaksi_pending'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-orange">@include('partials.icon', ['name' => 'clock'])</span>
                </div>
                <p class="stat-note">Menunggu diproses worker</p>
            </article>

            <article class="stat-card accent-blue">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Processing</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['transaksi_processing'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-blue">@include('partials.icon', ['name' => 'refresh'])</span>
                </div>
                <p class="stat-note">Sedang diproses</p>
            </article>

            <article class="stat-card accent-green">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Completed</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['transaksi_completed'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-green">@include('partials.icon', ['name' => 'check-circle'])</span>
                </div>
                <p class="stat-note">Stok sudah dipotong</p>
            </article>

            <article class="stat-card accent-red">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Failed</p>
                        <p class="stat-value">{{ Format::angka($ringkasan['transaksi_failed'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-red">@include('partials.icon', ['name' => 'x-circle'])</span>
                </div>
                <p class="stat-note">Gagal, misalnya stok kurang</p>
            </article>

            <article class="stat-card accent-green">
                <div class="stat-top">
                    <div>
                        <p class="stat-label">Total Omzet</p>
                        <p class="stat-value money">{{ Format::rupiah($ringkasan['total_pendapatan'] ?? 0) }}</p>
                    </div>
                    <span class="stat-icon icon-green">@include('partials.icon', ['name' => 'wallet'])</span>
                </div>
                <p class="stat-note">Dari transaksi berstatus completed</p>
            </article>
        </div>

        <div class="section-head">
            <div>
                <h2>Akses Cepat</h2>
                <p>Kelola data atau buka dokumentasi API melalui reverse proxy Nginx.</p>
            </div>
        </div>

        <div class="quick-grid">
            <a class="quick-card" href="{{ route('products.create') }}">
                <span class="quick-icon icon-blue">@include('partials.icon', ['name' => 'plus'])</span>
                <span>
                    <strong>Tambah Produk</strong>
                    <small>Daftarkan sparepart baru ke persediaan.</small>
                </span>
            </a>
            <a class="quick-card" href="{{ route('transactions.index') }}">
                <span class="quick-icon icon-green">@include('partials.icon', ['name' => 'receipt'])</span>
                <span>
                    <strong>Transaksi Pembelian</strong>
                    <small>Kirim transaksi dan pantau statusnya.</small>
                </span>
            </a>
            <a class="quick-card" href="{{ url('/api/docs') }}" target="_blank" rel="noopener">
                <span class="quick-icon icon-violet">@include('partials.icon', ['name' => 'code'])</span>
                <span>
                    <strong>Swagger UI · /api/docs</strong>
                    <small>Dokumentasi interaktif FastAPI via Nginx.</small>
                </span>
            </a>
        </div>
    @elseif (! $error)
        <div class="card">
            <div class="empty-state">
                <span class="empty-icon">@include('partials.icon', ['name' => 'activity'])</span>
                <h3>Ringkasan belum tersedia</h3>
                <p>Data laporan belum dapat ditampilkan. Coba muat ulang halaman.</p>
            </div>
        </div>
    @endif
@endsection
