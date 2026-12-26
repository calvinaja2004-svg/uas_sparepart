<?php

use App\Http\Controllers\DashboardController;
use App\Http\Controllers\ProductController;
use App\Http\Controllers\TransactionController;
use Illuminate\Support\Facades\Route;

// Dashboard: ringkasan stok dan transaksi dari FastAPI.
Route::get('/', [DashboardController::class, 'index'])->name('dashboard');

// Produk: daftar, tambah, edit, dan hapus sparepart.
Route::get('/products', [ProductController::class, 'index'])->name('products.index');
Route::get('/products/create', [ProductController::class, 'create'])->name('products.create');
Route::post('/products', [ProductController::class, 'store'])->name('products.store');
Route::get('/products/{id}/edit', [ProductController::class, 'edit'])->whereNumber('id')->name('products.edit');
Route::put('/products/{id}', [ProductController::class, 'update'])->whereNumber('id')->name('products.update');
Route::delete('/products/{id}', [ProductController::class, 'destroy'])->whereNumber('id')->name('products.destroy');

// Transaksi: form pembelian asinkron dan riwayat dengan filter status.
Route::get('/transactions', [TransactionController::class, 'index'])->name('transactions.index');
Route::post('/transactions', [TransactionController::class, 'store'])->name('transactions.store');
