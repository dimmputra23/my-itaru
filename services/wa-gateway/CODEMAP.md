# CODEMAP wa-gateway

- `app/Http/Controllers/WhatsAppController.php` — pairing `POST /api/v1/devices/{deviceId}/pair` dan pengiriman `POST /api/v1/messages`; bearer internal wajib; forward hanya ke sidecar terkonfigurasi, respons dibatasi ke field yang diizinkan.
- `config/services.php` — `wa_gateway.token` dari `WA_GATEWAY_TOKEN` untuk akses core-api→Laravel.
- `tests/Feature/WhatsAppControllerTest.php` — 503 tanpa konfigurasi, auth wajib, pairing meneruskan QR sekali dan tidak menyalin field lain.
- `routes/web.php` — `GET /api/v1/status` (flag `whatsapp.configured`); `GET /up` health bawaan (`bootstrap/app.php`).
- `config/services.php` — kunci `wa_sidecar` (url, token).
- `tests/Feature/StatusTest.php` — health, status kosong, tidak bocor URL/token sidecar.
