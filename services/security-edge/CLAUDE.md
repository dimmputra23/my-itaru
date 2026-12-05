# security-edge

- Rust 2024, Axum 0.8, Tokio. Logika di `src/lib.rs`, `src/main.rs` hanya wiring.
- Config fail-closed: `SESSION_SECRET` wajib ≥32 byte, tanpa nilai bawaan. `Config` punya Debug manual yang menyamarkan secret; jangan pakai `#[derive(Debug)]` di struct berisi rahasia.
- SQLx nanti hanya untuk query; skema dimiliki Alembic di core-api (ADR-0002), jangan buat migrasi di sini.
- Cek: `cargo test -q`, `cargo clippy -q --all-targets -- -D warnings`, `cargo fmt --check`.
