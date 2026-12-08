# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0; zero-PHI audit/log.
- Riwayat: PR #1–#42 merged; A1–A4, B2, C1, C2 selesai. B1 dan B5 masih dipegang sesi lain.
- Alembic: ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19); satu head.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. C2: audit owner/writer NOLOGIN; runtime SELECT/INSERT + sequence USAGE; provisioning `infra/postgres/audit-role.sql`.
- B9: klaim `6d68482` di main; branch `dimmputra23-feat/wa-medication-reminders`; PR #41 open. ADR-0033: pengingat WA satu kali dari staf, persetujuan eksplisit, pesan generik; PRD tidak ada di checkout.
- Validasi B9: Ruff, format, OpenAPI, API-client typecheck/lint lulus; pytest 2 passed/9 skipped (`TEST_DATABASE_URL` kosong). Backlog B9 tetap `[~]` sampai merge.
- C1: branch `dimmputra23-sqlx-compile-time-queries-c1`, PR #42; SQLx macros + metadata `.sqlx`; Alembic tetap pemilik skema (ADR-0002). Validasi PostgreSQL 16: 43 tes lulus, fmt/Clippy/`cargo sqlx prepare --check` lulus.
