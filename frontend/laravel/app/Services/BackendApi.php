<?php

namespace App\Services;

use App\Exceptions\BackendApiException;
use Closure;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Http\Client\PendingRequest;
use Illuminate\Http\Client\Response;
use Illuminate\Support\Facades\Http;
use Throwable;

/**
 * Klien HTTP tunggal untuk seluruh komunikasi frontend ke FastAPI.
 * Semua data diambil dari BACKEND_API_URL; Laravel tidak memakai database lokal.
 */
class BackendApi
{
    /**
     * Bangun request dasar dengan base URL dari konfigurasi services.backend.
     */
    private function client(): PendingRequest
    {
        $baseUrl = rtrim((string) config('services.backend.base_url'), '/');

        if ($baseUrl === '') {
            throw new BackendApiException(
                'Konfigurasi BACKEND_API_URL belum diatur. Periksa file .env.'
            );
        }

        return Http::baseUrl($baseUrl)
            ->acceptJson()
            ->asJson()
            ->connectTimeout((int) config('services.backend.connect_timeout', 3))
            ->timeout((int) config('services.backend.timeout', 15));
    }

    /**
     * Jalankan request dan ubah kegagalan koneksi menjadi pesan yang ramah pengguna.
     */
    private function send(Closure $request): Response
    {
        try {
            return $request($this->client());
        } catch (ConnectionException $exception) {
            throw new BackendApiException(
                'Layanan backend FastAPI tidak dapat dihubungi. Pastikan container api berjalan.',
                previous: $exception
            );
        } catch (Throwable $exception) {
            throw new BackendApiException(
                'Permintaan ke backend gagal: '.$exception->getMessage(),
                previous: $exception
            );
        }
    }

    public function get(string $path, array $query = []): Response
    {
        return $this->send(fn (PendingRequest $client) => $client->get($path, $query));
    }

    public function post(string $path, array $payload = []): Response
    {
        return $this->send(fn (PendingRequest $client) => $client->post($path, $payload));
    }

    public function put(string $path, array $payload = []): Response
    {
        return $this->send(fn (PendingRequest $client) => $client->put($path, $payload));
    }

    public function delete(string $path): Response
    {
        return $this->send(fn (PendingRequest $client) => $client->delete($path));
    }

    /**
     * Ambil pesan error dari response FastAPI (string detail atau error validasi).
     */
    public function errorDetail(Response $response, string $fallback = 'Permintaan ke backend gagal diproses.'): string
    {
        $data = $response->json();

        if (is_array($data)) {
            if (array_key_exists('detail', $data)) {
                $detail = $data['detail'];

                if (is_string($detail) && trim($detail) !== '') {
                    return $detail;
                }

                if (is_array($detail)) {
                    $messages = [];

                    foreach ($detail as $item) {
                        if (is_string($item) && trim($item) !== '') {
                            $messages[] = $item;
                        } elseif (is_array($item)) {
                            $location = $item['loc'] ?? [];
                            $field = is_array($location)
                                ? implode('.', array_slice($location, 1))
                                : '';
                            $message = (string) ($item['msg'] ?? 'nilai tidak valid');
                            $messages[] = $field !== '' ? "{$field}: {$message}" : $message;
                        }
                    }

                    if ($messages !== []) {
                        return implode('; ', $messages);
                    }
                }
            }

            if (isset($data['message']) && is_string($data['message']) && trim($data['message']) !== '') {
                return $data['message'];
            }
        }

        return "{$fallback} (HTTP {$response->status()})";
    }

    /**
     * Petakan error validasi 422 FastAPI ke format error bag Laravel.
     */
    public function validationErrors(Response $response): array
    {
        $detail = $response->json('detail');
        $errors = [];

        if (! is_array($detail)) {
            return $errors;
        }

        foreach ($detail as $item) {
            if (! is_array($item)) {
                continue;
            }

            $location = $item['loc'] ?? [];
            $field = is_array($location) ? end($location) : null;

            if (is_string($field) && $field !== '') {
                $errors[$field][] = (string) ($item['msg'] ?? 'Nilai tidak valid');
            }
        }

        return $errors;
    }
}
