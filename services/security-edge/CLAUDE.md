# security-edge

- Rust 2024, Axum 0.8, Tokio, SQLx 0.9 (query runtime, tanpa macro `query!`), argon2 0.6, hmac 0.13.
- Modul: `config` (fail-closed), `crypto` (Argon2id, token sesi), `auth` (login/me/logout), `lib.rs` (AppState, router, /health). `main.rs` hanya wiring.
- Wajib env: `SESSION_SECRET` ≥32 byte, `DATABASE_URL`. Tanpa nilai bawaan. Struct berisi rahasia pakai Debug manual `[REDACTED]`, jangan `#[derive(Debug)]`.
- Sesi: token acak 32 byte di cookie `myitaru_session` (HttpOnly, Secure, SameSite=Strict); DB hanya menyimpan HMAC-SHA256(SESSION_SECRET, token).
- Login gagal: pesan sama untuk semua sebab; hash dummy untuk user tidak ada; 5 gagal → kunci 15 menit.
- Log error DB hanya jenisnya (`db_error_kind`), bukan pesan Postgres (bisa memuat data).
- Skema milik Alembic di core-api (ADR-0002); jangan buat migrasi di sini.
- Cek: `cargo test -q` (test integrasi butuh `TEST_DATABASE_URL` ke Postgres yang sudah `alembic upgrade head`, kalau kosong di-skip), `cargo clippy -q --all-targets -- -D warnings`, `cargo fmt --check`.
