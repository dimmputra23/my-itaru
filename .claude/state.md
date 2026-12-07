# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: PR #1–#35 merged (A1 #33, A2 #35, A3 #34). A4 Clinical Pathway PR #36 (ADR 0032) — branch feat/clinical-pathway, sudah merge main.
- Alembic: rantai ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19 A4). Satu head.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. Utang: SQLx `query!`, izin DB audit, retensi audit.
- Dev DB: container myitaru-dev-postgres-1. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md.
- Berikut: merge PR #36 setelah CI hijau; lalu tugas berikut di docs/BACKLOG.md, sesi baru dari main.
