@extends('layouts.app')

@use('App\Support\Format')

@section('title', 'Transaksi')

@section('content')
    @php
        $tabs = [
            '' => ['label' => 'Semua', 'count' => $ringkasan['total_transaksi'] ?? null],
            'pending' => ['label' => 'Pending', 'count' => $ringkasan['transaksi_pending'] ?? null],
            'processing' => ['label' => 'Processing', 'count' => $ringkasan['transaksi_processing'] ?? null],
            'completed' => ['label' => 'Completed', 'count' => $ringkasan['transaksi_completed'] ?? null],
            'failed' => ['label' => 'Failed', 'count' => $ringkasan['transaksi_failed'] ?? null],
        ];
        $currentQuery = array_filter([
            'status' => $status,
            'page' => $page > 1 ? $page : null,
        ], fn ($value) => $value !== null && $value !== '');
        $hasProducts = count($products) > 0;
    @endphp

    <div class="page-head">
        <div>
            <p class="eyebrow">Transaksi</p>
            <h1>Transaksi Pembelian</h1>
            <p class="page-subtitle">Buat transaksi stok dan pantau status pemrosesannya oleh worker RabbitMQ.</p>
        </div>
        <div class="page-actions">
            <a href="{{ route('transactions.index', $currentQuery) }}" class="btn btn-secondary">
                @include('partials.icon', ['name' => 'refresh'])
                <span>Refresh</span>
            </a>
        </div>
    </div>

    @if ($error)
        <div class="alert alert-danger" role="alert">
            <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
            <div>
                <strong>Terjadi kendala saat memuat data transaksi.</strong>
                <span>{{ $error }}</span>
            </div>
        </div>
    @endif

    {{-- Form pembuatan transaksi: idempotency_key UUID dibuat otomatis oleh controller. --}}
    <div class="card" id="form-transaksi">
        <div class="card-header">
            <div>
                <h2 class="card-title">Buat Transaksi Pembelian</h2>
                <p class="card-subtitle">Transaksi disimpan berstatus pending, lalu stok dipotong oleh worker secara atomik.</p>
            </div>
            <span class="badge badge-neutral">Asinkron</span>
        </div>

        <div class="card-body">
            @if (! $hasProducts && ! $error)
                <div class="alert alert-info" role="status">
                    <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
                    <div>
                        <strong>Belum ada produk.</strong>
                        <span>Tambahkan produk terlebih dahulu di menu Produk sebelum membuat transaksi.</span>
                    </div>
                </div>
            @endif

            <form method="POST" action="{{ route('transactions.store') }}" novalidate>
                @csrf
                <div class="form-grid cols-3">
                    <div class="field">
                        <label for="item_id">Produk</label>
                        <select
                            id="item_id"
                            name="item_id"
                            class="select @error('item_id') is-invalid @enderror"
                            @disabled(! $hasProducts)
                            required
                        >
                            @if ($hasProducts)
                                <option value="" disabled {{ old('item_id') ? '' : 'selected' }}>Pilih sparepart...</option>
                                @foreach ($products as $product)
                                    <option value="{{ $product['id'] ?? '' }}" @selected((string) old('item_id') === (string) ($product['id'] ?? ''))>
                                        {{ $product['nama'] ?? 'Produk' }} — Stok {{ Format::angka($product['stok'] ?? 0) }} — {{ Format::rupiah($product['harga'] ?? 0) }}
                                    </option>
                                @endforeach
                            @else
                                <option value="">Belum ada produk tersedia</option>
                            @endif
                        </select>
                        @error('item_id')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Harga satuan diambil otomatis dari data produk.</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="qty">Jumlah (qty)</label>
                        <input
                            type="number"
                            id="qty"
                            name="qty"
                            min="1"
                            step="1"
                            inputmode="numeric"
                            class="input @error('qty') is-invalid @enderror"
                            value="{{ old('qty', 1) }}"
                            @disabled(! $hasProducts)
                            required
                        >
                        @error('qty')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Total harga = harga produk × qty.</span>
                        @enderror
                    </div>

                    <div class="field">
                        <label for="idempotency_key">Idempotency Key (UUID)</label>
                        <input
                            type="text"
                            id="idempotency_key"
                            name="idempotency_key"
                            maxlength="100"
                            class="input mono @error('idempotency_key') is-invalid @enderror"
                            value="{{ old('idempotency_key', $idempotencyKey) }}"
                            readonly
                            required
                        >
                        @error('idempotency_key')
                            <span class="error-text">{{ $message }}</span>
                        @else
                            <span class="hint">Dibuat otomatis untuk mencegah transaksi ganda saat tombol diklik ulang.</span>
                        @enderror
                    </div>
                </div>

                <div class="form-actions">
                    <button type="submit" class="btn btn-primary" @disabled(! $hasProducts)>
                        @include('partials.icon', ['name' => 'receipt'])
                        <span>Kirim Transaksi</span>
                    </button>
                    <span class="form-note">
                        Status awal <span class="badge badge-pending">pending</span>
                        <span aria-hidden="true">·</span>
                        stok berkurang setelah status <span class="badge badge-completed">completed</span>
                    </span>
                </div>
            </form>
        </div>
    </div>

    {{-- Riwayat transaksi dengan filter status dan tombol refresh. --}}
    <div class="card">
        <div class="card-header card-header-stack">
            <div class="card-header-row">
                <div>
                    <h2 class="card-title">Riwayat Transaksi</h2>
                    <p class="card-subtitle">
                        @if ($status !== '')
                            Filter status: <strong>{{ ucfirst($status) }}</strong> ·
                        @endif
                        Menampilkan {{ Format::angka(count($transactions)) }} transaksi pada halaman ini
                    </p>
                </div>
                <a href="{{ route('transactions.index', $currentQuery) }}" class="btn btn-secondary btn-sm">
                    @include('partials.icon', ['name' => 'refresh'])
                    <span>Refresh</span>
                </a>
            </div>

            <div class="tabs" role="navigation" aria-label="Filter status transaksi">
                @foreach ($tabs as $key => $meta)
                    <a
                        href="{{ route('transactions.index', $key === '' ? [] : ['status' => $key]) }}"
                        class="tab {{ $status === $key ? 'active' : '' }}"
                        @if ($status === $key) aria-current="page" @endif
                    >
                        <span>{{ $meta['label'] }}</span>
                        @if ($meta['count'] !== null)
                            <span class="count">{{ Format::angka($meta['count']) }}</span>
                        @endif
                    </a>
                @endforeach
            </div>
        </div>

        @if (count($transactions) > 0)
            <div class="table-wrap">
                <table class="data-table data-table-wide">
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Produk</th>
                            <th class="num">Qty</th>
                            <th class="num">Total Harga</th>
                            <th>Status</th>
                            <th>Keterangan</th>
                            <th>Idempotency Key</th>
                            <th>Waktu</th>
                        </tr>
                    </thead>
                    <tbody>
                        @foreach ($transactions as $transaction)
                            @php
                                $trxId = $transaction['id'] ?? '-';
                                $itemId = (int) ($transaction['item_id'] ?? 0);
                                $trxStatus = (string) ($transaction['status'] ?? 'pending');
                                $statusClass = in_array($trxStatus, $statuses, true) ? $trxStatus : 'neutral';
                            @endphp
                            <tr>
                                <td class="fw-semibold nowrap">#{{ $trxId }}</td>
                                <td>
                                    <div class="item-title">{{ $productNames[$itemId] ?? 'Produk #'.$itemId }}</div>
                                    <div class="item-sub">item_id {{ $itemId }}</div>
                                </td>
                                <td class="num">{{ Format::angka($transaction['qty'] ?? 0) }}</td>
                                <td class="num fw-semibold">{{ Format::rupiah($transaction['total_harga'] ?? 0) }}</td>
                                <td>
                                    <span class="badge badge-{{ $statusClass }}">{{ ucfirst($trxStatus) }}</span>
                                </td>
                                <td class="error-cell">
                                    @if (! empty($transaction['error_message']))
                                        <span class="error-message">{{ $transaction['error_message'] }}</span>
                                    @else
                                        <span class="muted">—</span>
                                    @endif
                                </td>
                                <td>
                                    @if (! empty($transaction['idempotency_key']))
                                        <code class="key-code" title="{{ $transaction['idempotency_key'] }}">{{ $transaction['idempotency_key'] }}</code>
                                    @else
                                        <span class="muted">—</span>
                                    @endif
                                </td>
                                <td class="nowrap">
                                    <div>{{ Format::waktu($transaction['created_at'] ?? null) }}</div>
                                    <div class="item-sub">Diperbarui {{ Format::waktu($transaction['updated_at'] ?? null, 'd M Y, H:i:s') }}</div>
                                </td>
                            </tr>
                        @endforeach
                    </tbody>
                </table>
            </div>

            <div class="pagination-bar">
                <span>
                    Halaman <strong>{{ $page }}</strong>
                    @if ($status !== '')
                        · Filter <strong>{{ ucfirst($status) }}</strong>
                    @endif
                    · Klik <strong>Refresh</strong> untuk memantau perubahan status terbaru.
                </span>
                <div class="pagination-actions">
                    @if ($page > 1)
                        <a
                            href="{{ route('transactions.index', array_filter(['status' => $status, 'page' => $page - 1], fn ($value) => $value !== '')) }}"
                            class="btn btn-secondary btn-sm"
                        >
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
                        <a
                            href="{{ route('transactions.index', array_filter(['status' => $status, 'page' => $page + 1], fn ($value) => $value !== '')) }}"
                            class="btn btn-secondary btn-sm"
                        >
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
                <span class="empty-icon">@include('partials.icon', ['name' => 'receipt'])</span>
                <h3>{{ $status !== '' ? 'Tidak ada transaksi dengan status '.ucfirst($status) : 'Belum ada transaksi' }}</h3>
                <p>
                    {{ $status !== '' ? 'Coba pilih filter status lain atau kirim transaksi baru melalui form di atas.' : 'Transaksi yang dibuat melalui form di atas akan tampil di sini beserta status pemrosesannya.' }}
                </p>
                @if ($status !== '')
                    <a href="{{ route('transactions.index') }}" class="btn btn-secondary">Lihat Semua Transaksi</a>
                @endif
            </div>
        @endif
    </div>
@endsection
