# CODEMAP security-edge

- `src/config.rs` — `Config` (`from_env`, `from_lookup`, `database_url()`, `session_secret()`, `session_ttl_hours`, `qr: QrConfig`), `ConfigError`.
- `src/crypto.rs` — `hash_password`, `verify_password`, `DUMMY_HASH`, `new_session_token`, `hash_cookie_value`.
- `src/auth.rs` — `routes()`: `POST /auth/login`, `GET /auth/me` (profil + `permissions`), `POST /auth/logout`; `ApiError` (`{"error":{code,message}}`), `COOKIE_NAME`, `MAX_FAILED_LOGINS`, `LOCK_MINUTES`.
- `src/rbac.rs` — `CurrentUser` (extractor, `require()`), `effective_permissions`, `routes()`: `GET /admin/users/{id}/overrides`, `PUT|DELETE /admin/users/{id}/overrides/{permission}`; `MANAGE_OVERRIDES`.
- `src/bootstrap.rs` — `create_first_admin` (hanya bila staf kosong, kunci tabel), `BootstrapError`, `MIN_PASSWORD_CHARS`.
- `src/audit.rs` — `record(exec, Entry)`, `verify(exec)` → `VerifyReport`, `routes()`: `GET /admin/audit/verify` (`audit.read`); produksi memakai login runtime role `myitaru_audit_writer`.
- `src/documents.rs` — `DocSigner` (Ed25519, `token()`, `verify()`), `parse_token`, `routes()`: `POST /documents` (`document.issue`), `POST /documents/{id}/revoke` (`document.revoke`), publik `GET /v/{token}`.
- `src/gateway.rs` — `routes()`: `ANY /api/{*rest}` → core-api dengan header identitas bertanda tangan; autentikasi cookie sesi atau Bearer API key ber-scope; token mentah dibuang; `canonical`, `sign`, `MAX_BODY_BYTES`; allowlist header request/response.
- `src/portal.rs` — `routes()`: `POST /portal/auth/otp`, `POST /portal/auth/verify`, `GET /portal/auth/me`, `POST /portal/auth/logout`; `authenticate_patient` (dipakai gateway `/api/v1/patient/*`, ADR-0040), `PATIENT_COOKIE`, konstanta OTP.
- `src/lib.rs` — `AppState`, `lazy_pool`, `router()`, `GET /health` (ping DB nyata).
- `src/main.rs` — tracing, serve, subcommand `create-admin`, `verify-audit [file-jangkar]`; error dicetak via Display.
- `tests/auth_flow.rs` — login/me/logout, anti-enumerasi, lockout, cookie palsu, user nonaktif (Postgres nyata).
- `tests/rbac.rs` — izin tiap 14 peran, allow/deny/delete override, override kedaluwarsa, validasi request, bootstrap.
- `tests/audit.rs` — event login/logout/override tercatat tanpa rahasia, verify butuh `audit.read`, manipulasi terdeteksi (di transaksi rollback).
- `tests/gateway.rs` — core tiruan lokal: header klien dibuang, tanda tangan valid, scope API key saja diteruskan, tanpa kredensial valid tidak sampai core, core mati → 503.
- `tests/portal.rs` — WA tiruan lokal: OTP→sesi→me→logout, sesi pasien ≠ staf, kode sekali pakai, habis percobaan, kode lama gugur, rate limit, WA kosong/503/502 jujur, audit tanpa PHI.
- `tests/documents.rs` — terbit/verifikasi/cabut, field publik minimal, token diubah/kunci lain/acak → invalid, izin + validasi input.
