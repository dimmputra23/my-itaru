# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: PR #1–#36 merged (A1–A4). B2 alergi RME PR #37 (branch feat/rme-allergy-banner, UI saja).
- Alembic: rantai ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19 A4). Satu head.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. Utang: SQLx `query!`, izin DB audit, retensi audit.
- Dev DB: container myitaru-dev-postgres-1. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md.
- Tugas aktif: B9 pengingat obat WA; klaim commit `6d68482` di main; branch `dimmputra23-feat/wa-medication-reminders`. ADR-0033: reminder satu kali dari staf, consent eksplisit, pesan generik via outbox; PRD tidak ada di checkout.
- Validasi: Ruff, format, OpenAPI, API-client typecheck/lint lulus; pytest 2 passed/9 skipped (TEST_DATABASE_URL kosong). Berikut: commit + PR B9; backlog tetap `[~]` sampai merge.
