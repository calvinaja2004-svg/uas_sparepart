<?php

namespace App\Http\Controllers;

use App\Exceptions\BackendApiException;
use App\Services\BackendApi;
use Illuminate\Contracts\View\View;

/**
 * Menampilkan dashboard ringkasan dari GET /reports/ringkasan.
 */
class DashboardController extends Controller
{
    public function __construct(private readonly BackendApi $api)
    {
    }

    public function index(): View
    {
        $ringkasan = null;
        $error = null;

        try {
            // Semua metrik dashboard berasal dari satu endpoint laporan FastAPI.
            $response = $this->api->get('/reports/ringkasan');

            if ($response->successful()) {
                $ringkasan = $response->json();
            } else {
                $error = $this->api->errorDetail($response, 'Gagal memuat ringkasan laporan.');
            }
        } catch (BackendApiException $exception) {
            $error = $exception->getMessage();
        }

        return view('dashboard', [
            'ringkasan' => is_array($ringkasan) ? $ringkasan : null,
            'error' => $error,
        ]);
    }
}
