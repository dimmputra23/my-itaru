# ADR-0002: Alembic pemilik tunggal migrasi skema

- Status: Diterima · 2026-12-04 · owner

## Keputusan
Semua migrasi 19 domain (PRD §7) dan tabel tambahan ditulis dengan Alembic di `services/core-api`. Rust (`services/security-edge`) memakai SQLx hanya untuk query, dengan cek compile-time (`sqlx prepare`) terhadap skema hasil Alembic. Laravel (`services/wa-gateway`) tidak menjalankan `php artisan migrate` ke DB utama.

## Konsekuensi
- CI: `alembic upgrade head` dulu, baru `cargo sqlx prepare --check` dan test Rust.
- Perubahan tabel milik domain Security (01) tetap lewat Alembic, direview bersama layanan Rust.
