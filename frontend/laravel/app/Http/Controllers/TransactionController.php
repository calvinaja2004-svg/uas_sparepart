<?php

namespace App\Http\Controllers;

use App\Exceptions\BackendApiException;
use App\Services\BackendApi;
use Illuminate\Contracts\View\View;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Validator;
use Illuminate\Support\Str;

/**
 * Form pembuatan transaksi dan riwayat transaksi dari FastAPI /transactions.
 */
class TransactionController extends Controller
{
    private const PER_PAGE = 10;

    private const STATUSES = ['pending', 'processing', 'completed', 'failed'];

    public function __construct(private readonly BackendApi $api)
    {
    }

    public function index(Request $request): View
    {
        $status = (string) $request->query('status', '');
        if (! in_array($status, self::STATUSES, true)) {
            $status = '';
        }

        $page = max(1, (int) $request->query('page', 1));
        $products = [];
        $productNames = [];
        $transactions = [];
        $ringkasan = null;
        $hasNext = false;
        $error = null;

        try {
            // Daftar produk dipakai untuk pilihan form dan penerjemahan item_id -> nama.
            $productsResponse = $this->api->get('/products', ['skip' => 0, 'limit' => 100]);

            if ($productsResponse->successful()) {
                $products = $productsResponse->json();
                $products = is_array($products) ? $products : [];

                foreach ($products as $product) {
                    if (isset($product['id'], $product['nama'])) {
                        $productNames[(int) $product['id']] = (string) $product['nama'];
                    }
                }
            } else {
                $error = $this->api->errorDetail($productsResponse, 'Gagal memuat daftar produk untuk form transaksi.');
            }

            // Ringkasan dipakai untuk badge jumlah transaksi per status.
            $ringkasanResponse = $this->api->get('/reports/ringkasan');
            if ($ringkasanResponse->successful()) {
                $ringkasan = $ringkasanResponse->json();
                $ringkasan = is_array($ringkasan) ? $ringkasan : null;
            }

            // Batasi nomor halaman berdasarkan jumlah transaksi pada filter aktif.
            if ($ringkasan !== null) {
                $totalFiltered = $status === ''
                    ? (int) ($ringkasan['total_transaksi'] ?? 0)
                    : (int) ($ringkasan['transaksi_'.$status] ?? 0);
                $lastPage = max(1, (int) ceil($totalFiltered / self::PER_PAGE));
                $page = min($page, $lastPage);
            }

            $skip = ($page - 1) * self::PER_PAGE;
            $query = [
                'skip' => $skip,
                'limit' => self::PER_PAGE + 1,
            ];
            if ($status !== '') {
                $query['status'] = $status;
            }

            $transactionsResponse = $this->api->get('/transactions', $query);

            if ($transactionsResponse->successful()) {
                $rows = $transactionsResponse->json();
                $rows = is_array($rows) ? $rows : [];
                $hasNext = count($rows) > self::PER_PAGE;
                $transactions = array_slice($rows, 0, self::PER_PAGE);
            } else {
                $error = $error ?? $this->api->errorDetail($transactionsResponse, 'Gagal memuat riwayat transaksi.');
            }
        } catch (BackendApiException $exception) {
            $error = $exception->getMessage();
        }

        return view('transactions.index', [
            'products' => $products,
            'productNames' => $productNames,
            'transactions' => $transactions,
            'ringkasan' => $ringkasan,
            'status' => $status,
            'statuses' => self::STATUSES,
            'page' => $page,
            'hasNext' => $hasNext,
            'error' => $error,
            // UUID dibuat otomatis untuk mencegah transaksi ganda saat tombol diklik ulang.
            'idempotencyKey' => (string) Str::uuid(),
        ]);
    }

    public function store(Request $request): RedirectResponse
    {
        // Pastikan selalu ada idempotency_key, termasuk bila field tersembunyi tidak terkirim.
        if (! $request->filled('idempotency_key')) {
            $request->merge(['idempotency_key' => (string) Str::uuid()]);
        }

        $validator = Validator::make(
            $request->all(),
            [
                'item_id' => ['required', 'integer', 'min:1'],
                'qty' => ['required', 'integer', 'min:1'],
                'idempotency_key' => ['required', 'string', 'max:100'],
            ],
            [
                'item_id.required' => 'Produk wajib dipilih.',
                'item_id.integer' => 'Produk tidak valid.',
                'item_id.min' => 'Produk tidak valid.',
                'qty.required' => 'Jumlah wajib diisi.',
                'qty.integer' => 'Jumlah harus berupa bilangan bulat.',
                'qty.min' => 'Jumlah minimal 1.',
                'idempotency_key.required' => 'Idempotency key wajib tersedia.',
                'idempotency_key.max' => 'Idempotency key maksimal 100 karakter.',
            ]
        );

        if ($validator->fails()) {
            return back()->withErrors($validator)->withInput();
        }

        $data = $validator->validated();
        $payload = [
            'item_id' => (int) $data['item_id'],
            'qty' => (int) $data['qty'],
            'idempotency_key' => trim((string) $data['idempotency_key']),
        ];

        try {
            $response = $this->api->post('/transactions', $payload);

            if ($response->successful()) {
                $transaction = $response->json();
                $id = is_array($transaction) ? ($transaction['id'] ?? '?') : '?';
                $status = is_array($transaction) ? ($transaction['status'] ?? 'pending') : 'pending';

                return redirect()
                    ->route('transactions.index')
                    ->with(
                        'success',
                        "Transaksi #{$id} berhasil dikirim dengan status {$status}. Worker akan memprosesnya; klik Refresh untuk memantau perubahan status."
                    );
            }

            $message = $this->api->errorDetail($response, 'Transaksi gagal dibuat.');

            if ($response->status() === 422) {
                return back()
                    ->withErrors($this->api->validationErrors($response))
                    ->withInput()
                    ->with('error', $message);
            }

            // 404 (produk tidak ada) atau 503 (RabbitMQ bermasalah) tampil sebagai alert jelas.
            return back()->withInput()->with('error', $message);
        } catch (BackendApiException $exception) {
            return back()->withInput()->with('error', $exception->getMessage());
        }
    }
}
