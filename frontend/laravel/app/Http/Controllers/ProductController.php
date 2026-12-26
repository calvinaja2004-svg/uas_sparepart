<?php

namespace App\Http\Controllers;

use App\Exceptions\BackendApiException;
use App\Services\BackendApi;
use Illuminate\Contracts\View\View;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Validator;
use Illuminate\Validation\Validator as ValidationValidator;

/**
 * CRUD produk sparepart melalui endpoint FastAPI /products.
 */
class ProductController extends Controller
{
    private const PER_PAGE = 10;

    public function __construct(private readonly BackendApi $api)
    {
    }

    public function index(Request $request): View
    {
        $page = max(1, (int) $request->query('page', 1));
        $products = [];
        $total = null;
        $hasNext = false;
        $error = null;
        $skip = ($page - 1) * self::PER_PAGE;

        try {
            // Ambil total produk untuk mengetahui jumlah halaman dan batas paginasi.
            $ringkasanResponse = $this->api->get('/reports/ringkasan');

            if ($ringkasanResponse->successful()) {
                $total = (int) $ringkasanResponse->json('total_produk', 0);
                $lastPage = max(1, (int) ceil($total / self::PER_PAGE));
                $page = min($page, $lastPage);
                $skip = ($page - 1) * self::PER_PAGE;
            }

            // Minta satu baris ekstra untuk mendeteksi apakah halaman berikutnya ada.
            $response = $this->api->get('/products', [
                'skip' => $skip,
                'limit' => self::PER_PAGE + 1,
            ]);

            if ($response->successful()) {
                $rows = $response->json();
                $rows = is_array($rows) ? $rows : [];
                $hasNext = count($rows) > self::PER_PAGE;
                $products = array_slice($rows, 0, self::PER_PAGE);
            } else {
                $error = $this->api->errorDetail($response, 'Gagal memuat daftar produk.');
            }
        } catch (BackendApiException $exception) {
            $error = $exception->getMessage();
        }

        return view('products.index', [
            'products' => $products,
            'total' => $total,
            'lastPage' => $total !== null ? max(1, (int) ceil($total / self::PER_PAGE)) : null,
            'page' => $page,
            'skip' => $skip,
            'hasNext' => $hasNext,
            'error' => $error,
        ]);
    }

    public function create(): View
    {
        return view('products.form', [
            'product' => null,
        ]);
    }

    public function store(Request $request): RedirectResponse
    {
        $validator = $this->validator($request);

        if ($validator->fails()) {
            return back()->withErrors($validator)->withInput();
        }

        try {
            $response = $this->api->post('/products', $this->payload($validator));

            if ($response->successful()) {
                $nama = (string) $response->json('nama', 'Produk');

                return redirect()
                    ->route('products.index')
                    ->with('success', "Produk \"{$nama}\" berhasil ditambahkan.");
            }

            $message = $this->api->errorDetail($response, 'Produk gagal ditambahkan.');

            if ($response->status() === 422) {
                return back()
                    ->withErrors($this->api->validationErrors($response))
                    ->withInput()
                    ->with('error', $message);
            }

            return back()->withInput()->with('error', $message);
        } catch (BackendApiException $exception) {
            return back()->withInput()->with('error', $exception->getMessage());
        }
    }

    public function edit(string $id): View|RedirectResponse
    {
        try {
            $response = $this->api->get('/products/'.rawurlencode($id));

            if (! $response->successful()) {
                return redirect()
                    ->route('products.index')
                    ->with('error', $this->api->errorDetail($response, 'Produk tidak ditemukan.'));
            }

            $product = $response->json();

            if (! is_array($product)) {
                return redirect()
                    ->route('products.index')
                    ->with('error', 'Respons detail produk dari backend tidak valid.');
            }

            return view('products.form', [
                'product' => $product,
            ]);
        } catch (BackendApiException $exception) {
            return redirect()->route('products.index')->with('error', $exception->getMessage());
        }
    }

    public function update(Request $request, string $id): RedirectResponse
    {
        $validator = $this->validator($request);

        if ($validator->fails()) {
            return back()->withErrors($validator)->withInput();
        }

        try {
            $response = $this->api->put('/products/'.rawurlencode($id), $this->payload($validator));

            if ($response->successful()) {
                $nama = (string) $response->json('nama', 'Produk');

                return redirect()
                    ->route('products.index')
                    ->with('success', "Produk \"{$nama}\" berhasil diperbarui.");
            }

            $message = $this->api->errorDetail($response, 'Produk gagal diperbarui.');

            if ($response->status() === 422) {
                return back()
                    ->withErrors($this->api->validationErrors($response))
                    ->withInput()
                    ->with('error', $message);
            }

            if ($response->status() === 404) {
                return redirect()->route('products.index')->with('error', $message);
            }

            return back()->withInput()->with('error', $message);
        } catch (BackendApiException $exception) {
            return back()->withInput()->with('error', $exception->getMessage());
        }
    }

    public function destroy(Request $request, string $id): RedirectResponse
    {
        $page = max(1, (int) $request->input('page', 1));

        try {
            $response = $this->api->delete('/products/'.rawurlencode($id));

            if ($response->successful()) {
                return redirect()
                    ->route('products.index', ['page' => $page])
                    ->with('success', 'Produk berhasil dihapus permanen.');
            }

            $message = $this->api->errorDetail($response, 'Produk gagal dihapus.');

            // 409 berarti produk sudah memiliki riwayat transaksi (FK RESTRICT).
            if ($response->status() === 409) {
                $message = 'Produk tidak dapat dihapus: '.$message;
            }

            return redirect()
                ->route('products.index', ['page' => $page])
                ->with('error', $message);
        } catch (BackendApiException $exception) {
            return redirect()
                ->route('products.index', ['page' => $page])
                ->with('error', $exception->getMessage());
        }
    }

    /**
     * Validasi input produk di sisi frontend sebelum dikirim ke FastAPI.
     */
    private function validator(Request $request): ValidationValidator
    {
        return Validator::make(
            $request->all(),
            [
                'nama' => ['required', 'string', 'max:100'],
                'kategori' => ['required', 'string', 'max:50'],
                'merek' => ['required', 'string', 'max:50'],
                'harga' => ['required', 'numeric', 'gt:0'],
                'stok' => ['required', 'integer', 'min:0'],
            ],
            [
                'nama.required' => 'Nama produk wajib diisi.',
                'nama.max' => 'Nama produk maksimal 100 karakter.',
                'kategori.required' => 'Kategori wajib diisi.',
                'kategori.max' => 'Kategori maksimal 50 karakter.',
                'merek.required' => 'Merek wajib diisi.',
                'merek.max' => 'Merek maksimal 50 karakter.',
                'harga.required' => 'Harga wajib diisi.',
                'harga.numeric' => 'Harga harus berupa angka.',
                'harga.gt' => 'Harga harus lebih besar dari 0.',
                'stok.required' => 'Stok wajib diisi.',
                'stok.integer' => 'Stok harus berupa bilangan bulat.',
                'stok.min' => 'Stok tidak boleh negatif.',
            ]
        );
    }

    /**
     * Susun payload JSON sesuai model ProductCreate/ProductUpdate FastAPI.
     */
    private function payload(ValidationValidator $validator): array
    {
        $data = $validator->validated();

        return [
            'nama' => trim((string) $data['nama']),
            'kategori' => trim((string) $data['kategori']),
            'merek' => trim((string) $data['merek']),
            'harga' => (float) $data['harga'],
            'stok' => (int) $data['stok'],
        ];
    }
}
