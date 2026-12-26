<?php

namespace App\Support;

use Carbon\Carbon;
use Throwable;

/**
 * Helper format angka, rupiah, dan waktu untuk tampilan Blade.
 */
final class Format
{
    public static function rupiah(float|int|string|null $value): string
    {
        return 'Rp '.number_format((float) $value, 0, ',', '.');
    }

    public static function angka(float|int|string|null $value): string
    {
        return number_format((float) $value, 0, ',', '.');
    }

    /**
     * Ubah timestamp ISO 8601 dari FastAPI ke zona waktu aplikasi (WIB).
     */
    public static function waktu(?string $iso, string $format = 'd M Y, H:i'): string
    {
        if (! $iso) {
            return '-';
        }

        try {
            $timezone = (string) config('app.timezone', 'Asia/Jakarta');
            $label = $timezone === 'Asia/Jakarta' ? 'WIB' : $timezone;
            $waktu = Carbon::parse($iso)->timezone($timezone)->locale('id')->translatedFormat($format);

            return $label !== '' ? "{$waktu} {$label}" : $waktu;
        } catch (Throwable) {
            return $iso;
        }
    }
}
