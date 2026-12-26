# Image dasar PHP 8.2 FPM Alpine yang ringan untuk menjalankan Laravel.
FROM php:8.2-fpm-alpine

# Optimasi runtime dan izinkan Composer berjalan sebagai root saat build.
ENV PYTHONDONTWRITEBYTECODE=1 \
    COMPOSER_ALLOW_SUPERUSER=1 \
    COMPOSER_NO_INTERACTION=1

WORKDIR /var/www/html

# Ambil binary Composer resmi dari image Composer.
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer

# Install dependensi produksi lebih dulu agar layer cache Docker dapat digunakan ulang.
COPY composer.json composer.lock ./
RUN composer install --no-dev --no-interaction --no-progress --prefer-dist --no-scripts --no-autoloader

# Salin seluruh kode aplikasi Laravel (tanpa vendor/.env dari host).
COPY . .

# Optimasi autoloader, daftarkan paket Laravel, dan siapkan folder tulis untuk www-data.
RUN composer dump-autoload --no-dev --optimize --classmap-authoritative \
    && mkdir -p storage/framework/cache/data storage/framework/sessions storage/framework/views storage/logs bootstrap/cache \
    && chown -R www-data:www-data storage bootstrap/cache

# Port FastCGI internal yang dihubungi Nginx (service laravel:9000).
EXPOSE 9000

# Jalankan PHP-FPM sebagai proses utama container.
CMD ["php-fpm"]
