# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0; satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: PR #1–#34 merged; A1 (PR #33) dan A3 (PR #34) selesai. A2 PR #35 terbuka, belum merge; status tetap `[~]`, claim `aaf5251`.
- Owner-only: Cloudflare Tunnel staging dan rotasi Fonnte/Xendit/aksita. Utang lama: SQLx `query!`, izin DB audit, retensi audit.
- A2 branch: `dimmputra23-api-management-wa-gateway`. Alembic owns domain 17 tables + webhook delivery outbox; API key bearer scopes enforced at security-edge; webhook dispatch uses HMAC and host allowlist. Details in ADR-0030.
- A2 validation: local focused core tests 4 passed/5 skipped, WA Gateway 6 passed, Rust fmt/clippy/tests passed; `TEST_DATABASE_URL` is unset locally.
- CI follow-up for PR #35: migration and all 215 Python tests passed; Alembic metadata mismatch fixed. Gitleaks, PHP, TypeScript, and Rust passed.
- Latest PR checks pass after the metadata fix; DB-backed behavior verified in CI. A2 stays `[~]`; do not merge before owner review.
- B1 diklaim ke main (`12fffbd`), PR #38 terbuka; telemedicine memakai pemeriksaan resep farmasi bersama. Test alergi/interaksi dan dokumentasi diperbarui; pytest `test_telemedicine.py` mengumpulkan 3 tes tetapi melewati semuanya karena `TEST_DATABASE_URL` kosong; Ruff lulus. Klaim `[~]` sampai PR B1 di-merge.
