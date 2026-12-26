<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="csrf-token" content="{{ csrf_token() }}">
    <title>@yield('title', 'Dashboard') · Sparepart Bengkel</title>
    <link rel="icon" type="image/svg+xml" href="{{ asset('favicon.svg') }}">
    <link rel="stylesheet" href="{{ asset('css/app.css') }}">
</head>
<body>
    {{-- Navbar utama dengan empat menu: Dashboard, Produk, Transaksi, dan API Docs. --}}
    <header class="navbar">
        <div class="container navbar-inner">
            <a class="brand" href="{{ route('dashboard') }}">
                <span class="brand-mark" aria-hidden="true">
                    @include('partials.icon', ['name' => 'wrench'])
                </span>
                <span class="brand-text">
                    <strong>Sparepart Bengkel</strong>
                    <small>Manajemen Stok &amp; Transaksi</small>
                </span>
            </a>

            <nav class="nav-links" aria-label="Navigasi utama">
                <a href="{{ route('dashboard') }}" class="nav-link {{ request()->routeIs('dashboard') ? 'active' : '' }}">
                    @include('partials.icon', ['name' => 'dashboard'])
                    <span>Dashboard</span>
                </a>
                <a href="{{ route('products.index') }}" class="nav-link {{ request()->routeIs('products.*') ? 'active' : '' }}">
                    @include('partials.icon', ['name' => 'box'])
                    <span>Produk</span>
                </a>
                <a href="{{ route('transactions.index') }}" class="nav-link {{ request()->routeIs('transactions.*') ? 'active' : '' }}">
                    @include('partials.icon', ['name' => 'receipt'])
                    <span>Transaksi</span>
                </a>
                {{-- Tautan cepat ke Swagger UI melalui reverse proxy Nginx /api/. --}}
                <a href="{{ url('/api/docs') }}" target="_blank" rel="noopener" class="nav-link nav-link-external">
                    @include('partials.icon', ['name' => 'code'])
                    <span>API Docs</span>
                    @include('partials.icon', ['name' => 'external', 'class' => 'icon-external'])
                </a>
            </nav>
        </div>
    </header>

    <main class="container main-content">
        @if (session('success'))
            <div class="alert alert-success" role="status">
                <span class="alert-icon">@include('partials.icon', ['name' => 'check-circle'])</span>
                <div>
                    <strong>Berhasil.</strong>
                    <span>{{ session('success') }}</span>
                </div>
            </div>
        @endif

        @if (session('error'))
            <div class="alert alert-danger" role="alert">
                <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
                <div>
                    <strong>Terjadi kendala.</strong>
                    <span>{{ session('error') }}</span>
                </div>
            </div>
        @endif

        @if ($errors->any() && ! session('error'))
            <div class="alert alert-danger" role="alert">
                <span class="alert-icon">@include('partials.icon', ['name' => 'alert'])</span>
                <div>
                    <strong>Periksa kembali isian form.</strong>
                    <ul class="alert-list">
                        @foreach ($errors->all() as $message)
                            <li>{{ $message }}</li>
                        @endforeach
                    </ul>
                </div>
            </div>
        @endif

        @yield('content')
    </main>

    <footer class="footer">
        <div class="container footer-inner">
            <span>Sistem Manajemen Stok Sparepart Bengkel</span>
            <span>Laravel → FastAPI · PostgreSQL · Redis · RabbitMQ</span>
        </div>
    </footer>

    <script src="{{ asset('js/app.js') }}" defer></script>
</body>
</html>
