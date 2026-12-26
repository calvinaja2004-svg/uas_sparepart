# Image dasar Python slim untuk layanan REST API.
FROM python:3.12-slim

# Optimasi runtime Python dan pip di dalam container.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependensi lebih dulu agar layer cache Docker dapat digunakan ulang.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Salin seluruh kode backend/api ke dalam image.
COPY . .

# Port internal yang didengarkan Uvicorn.
EXPOSE 8000

# Jalankan API pada semua interface container.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
