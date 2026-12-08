# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0; zero-PHI audit/log.
- Riwayat: PR #1–#42 merged; A1–A4, B2, B5, C1, C2 selesai. B1 masih dipegang sesi lain.
- Alembic: ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19 A4)→7c1e5b9d2a40 (B5); satu head. Skema security-edge berubah → `cargo sqlx prepare`.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. C2: runtime audit SELECT/INSERT + sequence USAGE; provisioning `infra/postgres/audit-role.sql`. Utang: C3 retensi audit.
- B9: klaim `6d68482` di main; branch `dimmputra23-feat/wa-medication-reminders`; PR #41 open. ADR-0033: pengingat WA satu kali dari staf, persetujuan eksplisit, pesan generik; PRD tidak ada di checkout. Backlog B9 tetap `[~]` sampai merge.
- Validasi B9: Ruff, format, OpenAPI, API-client typecheck/lint lulus; pytest 2 passed/9 skipped (`TEST_DATABASE_URL` kosong).
- Berikut dari main: B6 timezone cabang + kunjungan otomatis saat transfer `completed`, B7 OTP portal, C3 retensi audit. Dev DB lokal drift (`webhook_deliveries` hilang); test pakai DB segar.
