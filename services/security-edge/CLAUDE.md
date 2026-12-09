# security-edge

- Rust 2024, Axum 0.8, Tokio, SQLx 0.9 (`query!` macros), argon2 0.6, hmac 0.13.
- Modul: `config` (fail-closed), `crypto` (Argon2id, token sesi), `auth` (login/me/logout), `rbac` (izin efektif, extractor `CurrentUser`, override admin), `users` (kelola akun staf D3: buat/ubah peran/nonaktif/reset sandi, `admin.users.manage`, akun sendiri ditolak, nonaktif/reset mencabut sesi), `bootstrap` (admin pertama), `audit` (penulis + verifier audit trail), `documents` (registry + QR Ed25519, ADR-0010-b), `lib.rs` (AppState, router, /health). `main.rs` hanya wiring + CLI.
- Wajib env: `SESSION_SECRET` ≥32 byte, `DATABASE_URL`. Tanpa nilai bawaan. Struct berisi rahasia pakai Debug manual `[REDACTED]`, jangan `#[derive(Debug)]`.
- Sesi: token acak 32 byte di cookie `myitaru_session` (HttpOnly, Secure, SameSite=Strict); DB hanya menyimpan HMAC-SHA256(SESSION_SECRET, token).
- Login gagal: pesan sama untuk semua sebab; hash dummy untuk user tidak ada; 5 gagal → kunci 15 menit.
- Log error DB hanya jenisnya (`db_error_kind`), bukan pesan Postgres (bisa memuat data).
- RBAC: izin efektif = peran ∪ override allow − override deny (belum kedaluwarsa); deny menang. Endpoint baru wajib `user.require("izin")`. Katalog izin = isi `role_permissions` dari seed Alembic; override hanya untuk izin yang dikenal; override diri sendiri ditolak.
- Audit (ADR-0010-a): aksi penting wajib `audit::record` di transaksi yang sama dengan perubahannya. `details` hanya ID/kode; jangan masukkan username yang dicoba, password, token, alasan teks bebas, atau PHI. Hash/urutan/waktu diisi trigger DB.
- Produksi: `DATABASE_URL` memakai login runtime layanan; DBA memberi `myitaru_audit_writer` hak audit saja, tanpa mengganti grant aplikasi non-audit. Provisioning ada di `infra/postgres/audit-role.sql`. Jangan gunakan login migrasi, pemilik objek, atau superuser sebagai runtime.
- QR dokumen: `QR_SIGNING_KEY`, `QR_SIGNING_KEY_ID`, `FACILITY_NAME` wajib saat start. `GET /v/{token}` publik: satu jawaban 404 `invalid` untuk semua kegagalan, field minimal tanpa PHI.
- Gateway (ADR-0013/0030): `/api/*` menerima cookie sesi atau Bearer API key `myi_`; key harus aktif, belum kedaluwarsa, pemilik aktif, dan scope valid. Identitas API key diteruskan hanya dengan HMAC `INTERNAL_AUTH_SECRET` (wajib saat start), bukan token mentah. Format kanonik harus sama dengan `core_api.edge_auth`; ubah keduanya bersamaan (ada vektor uji bersama).
- Portal pasien (ADR-0036): OTP WA (No. RM + tgl lahir → `patients.phone`), HMAC terikat tantangan, 5 menit, 5 percobaan, 3/akun/15 menit; 202 seragam (anti-enumerasi). Sesi `patient_sessions` + cookie `myitaru_patient_session`, terpisah total dari staf. Tanpa `WA_GATEWAY_URL`+`WA_GATEWAY_TOKEN` → 503. No. RM/tgl lahir/HP/kode tidak ke log/audit. Gateway `/api/v1/patient/*` hanya sesi pasien, tanda tangan `patient-v1` (ADR-0040); ubah format = ubah `core_api.edge_auth` juga.
- Jangkar audit: `security-edge verify-audit <file>` menambahkan hash terakhir ke file; file itu ikut backup off-site.
- Admin pertama: `security-edge create-admin <username> "<nama>"`, password dari stdin, hanya bila belum ada staf. Tidak ada seed akun.
- Skema milik Alembic di core-api (ADR-0002); jangan buat migrasi di sini.
- Semua SQL memakai macro SQLx dan metadata `.sqlx/`; setelah perubahan query, perbarui dengan `cargo sqlx prepare -- --all-targets` terhadap DB yang sudah `alembic upgrade head`. CI menjalankan `cargo sqlx prepare --check -- --all-targets --locked`.
- Cek: `cargo test -q` (test integrasi butuh `TEST_DATABASE_URL` ke Postgres yang sudah `alembic upgrade head`, kalau kosong di-skip), `cargo clippy -q --all-targets -- -D warnings`, `cargo fmt --check`.
- Kontrak: rute baru wajib dicantumkan di `contracts/openapi/security-edge.yaml` (`tests/contract.rs` membandingkan).
