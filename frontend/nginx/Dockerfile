# Image dasar Nginx Alpine untuk web server dan reverse proxy.
FROM nginx:alpine

# Hapus konfigurasi default bawaan image.
RUN rm -f /etc/nginx/conf.d/default.conf

# Salin konfigurasi server Laravel + reverse proxy /api/ ke FastAPI.
COPY default.conf /etc/nginx/conf.d/default.conf

# Port HTTP publik yang dipetakan ke 127.0.0.1:80 di host.
EXPOSE 80
