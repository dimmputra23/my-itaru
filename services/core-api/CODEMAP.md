# CODEMAP core-api

- `src/core_api/config.py` — `Settings` (env), `get_settings()`, properti `satusehat_configured`, `bpjs_vclaim_configured`, `ai_configured`.
- `src/core_api/main.py` — `app`; `GET /health` (ping DB nyata, 503 bila unconfigured/error); `GET /api/v1/integrations/status`; `run()`.
- `src/core_api/models/identity.py` — domain 01: `Role`, `RolePermission`, `StaffUser` (Argon2id wajib, username unik case-insensitive), `UserPermissionOverride` (allow/deny + alasan), `ActiveSession` (SHA-256 token, bukan token mentah).
- `migrations/versions/bff19bcce6e0_*` — migrasi domain 01.
- `src/core_api/models/audit.py` — `AuditEvent` (kolom saja; hash/urutan diisi trigger).
- `migrations/versions/b057d05727c8_*` — `audit_events`, sequence, `audit_event_hash()`, trigger rantai + blokir UPDATE/DELETE/TRUNCATE, `audit_verify()`.
- `src/core_api/models/documents.py` — `DocumentRegistry` (ADR-0010-b; tanpa PHI, pencabutan wajib lengkap).
- `migrations/versions/c3d9e1f27a40_*` — `document_registry` + izin `document.issue` / `document.revoke`.
- `migrations/versions/4ac394675d6b_*` — seed 14 peran (PRD §5 + ADR-0008) dan izin bawaan; tanpa akun.
- `src/core_api/db.py` — `Base` (naming convention), `get_engine(url)`, `ping(url)` → ok/unconfigured/error.
- `migrations/env.py` — Alembic, URL dari `DATABASE_URL`, fail-closed bila kosong.
- `tests/test_identity_schema.py` — constraint domain 01 di Postgres nyata (skip tanpa `TEST_DATABASE_URL`).
- `tests/test_audit_chain.py` — trigger mengisi rantai, mutasi diblokir, manipulasi oleh pemilik tabel terdeteksi.
- `tests/test_document_registry.py` — unik per jenis, check constraint, pencabutan lengkap, seed izin.
- `tests/conftest.py` — isolasi env developer; `tests/test_app.py` — health, status integrasi, tidak bocor rahasia.
