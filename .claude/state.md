# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli di ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md, 306 baris; §7 = 19 domain).
- Keputusan: ADR 0001–0011 (docs/adr/). Kredensial kosong → 503, tanpa mock. Tabel di luar PRD §7 butuh ADR 0010-x dulu.
- Fase 0 selesai (PR #1, #2 merge): monorepo, core-api, security-edge, wa-gateway, Postgres compose, CI 5 job. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- PR #3, #4 sudah merge.
- Fase 1a (branch feat/identity-schema, dibuat dari feat/health-db-check): model + migrasi domain 01 (roles, role_permissions, staff_users, user_permission_overrides, active_sessions); 11 test (6 constraint di Postgres via TEST_DATABASE_URL); upgrade/downgrade/check bersih; CI diperbarui. PR #4 (+ ADR 0010-a Diterima).
- Toolchain: refresh PATH di PowerShell tiap perintah; deny rule memblokir baca lockfile (pakai git status).
- ADR 0010-a audit: jangkar backup off-site terenkripsi; masa simpan ditunda sampai Fase 10.
- Fase 1b (branch feat/staff-auth dari feat/identity-schema): security-edge login/me/logout, Argon2id, sesi HMAC, lockout 5x/15m, /health ping DB; 12 unit + 5 integrasi Postgres lulus, clippy bersih; CI Rust + Postgres. PR #5. Catatan: SQLx query runtime, belum `query!`/`sqlx prepare` (ADR-0002 menyebut prepare --check).
- Fase 1c (branch feat/rbac dari feat/staff-auth): seed 14 peran + izin (migrasi 4ac394675d6b), RBAC efektif + override admin, CLI create-admin; py 14 + rust 22 test lulus. Belum commit.
- Berikut: 1d audit → 1e QR signing → 1f seed → 1g domain lain → 1h OpenAPI+client TS.
