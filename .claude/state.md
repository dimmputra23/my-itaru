# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0; satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: PR #1–#34 merged; A1 (PR #33) dan A3 (PR #34) selesai. A2 PR #35 terbuka, belum merge; status tetap `[~]`, claim `aaf5251`.
- Owner-only: Cloudflare Tunnel staging dan rotasi Fonnte/Xendit/aksita. Utang lama: SQLx `query!`, izin DB audit, retensi audit.
- A2 branch: `dimmputra23-api-management-wa-gateway`. Alembic owns domain 17 tables + webhook delivery outbox; API key bearer scopes enforced at security-edge; webhook dispatch uses HMAC and host allowlist. Details in ADR-0030.
- A2 validation: focused core tests 4 passed/5 skipped; WA Gateway 6 passed; Rust fmt/clippy/tests passed locally; migration ruff/format/compile passed. `TEST_DATABASE_URL` unset; DB-backed behavior needs CI.
- CI follow-up for PR #35: removed duplicate grants, cast webhook event parameters consistently, and preserved cookie auth with unrelated Bearer headers. Local Rust tests lacked DB coverage.
- PR #35 history is being rewritten from current main so Gitleaks scans only the final diff; checks rerun after push. A2 remains `[~]`; do not merge before owner review.
- Berikut: review PR #35; jangan merge sebelum owner. DB-backed migration/API tests tetap perlu saat `TEST_DATABASE_URL` tersedia.
