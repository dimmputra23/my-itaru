# CODEMAP wa-gateway

- `routes/web.php` — `GET /api/v1/status` (flag `whatsapp.configured`); `GET /up` health bawaan (`bootstrap/app.php`).
- `config/services.php` — kunci `wa_sidecar` (url, token).
- `tests/Feature/StatusTest.php` — health, status kosong, tidak bocor URL/token sidecar.
