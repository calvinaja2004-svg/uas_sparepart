/**
 * Interaksi ringan frontend: konfirmasi hapus dan fallback UUID idempotency.
 */
(() => {
    'use strict';

    // Tampilkan konfirmasi sebelum submit form hapus produk.
    document.querySelectorAll('form[data-confirm]').forEach((form) => {
        form.addEventListener('submit', (event) => {
            const message = form.getAttribute('data-confirm') || 'Lanjutkan tindakan ini?';
            if (!window.confirm(message)) {
                event.preventDefault();
            }
        });
    });

    // Cadangkan pembuatan UUID di browser bila input idempotency_key kosong.
    const idempotencyInput = document.getElementById('idempotency_key');
    if (idempotencyInput && !idempotencyInput.value && window.crypto && typeof window.crypto.randomUUID === 'function') {
        idempotencyInput.value = window.crypto.randomUUID();
    }
})();
