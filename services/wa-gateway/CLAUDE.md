# wa-gateway

- PHP 8.4, Laravel 13, API saja (frontend, SQLite, model User, migrasi bawaan dihapus).
- Tidak memigrasi DB utama (ADR-0002); tabel milik gateway butuh ADR turunan dulu.
- Sidecar: `config('services.wa_sidecar.url|token')` dari `WA_SIDECAR_URL`/`WA_SIDECAR_TOKEN`. Kosong → `configured:false`; endpoint kirim nanti balas 503, tanpa mock.
- Isi pesan WA tanpa diagnosis; jangan log nomor HP/nama pasien.
- Cek: `php artisan test --compact`, `vendor/bin/pint --test`.
