# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: PR #1–#39 merged (A1–A4, B2, C2: `myitaru_audit_writer`, ADR-0010-a). C1 SQLx compile-time di security-edge (PR #42, metadata `.sqlx`, Alembic tetap pemilik skema). B5 multi-branch PR #40 (feat/multi-branch-scope, ADR-0033).
- Alembic: rantai ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19 A4)→7c1e5b9d2a40 (B5). Satu head. Ubah skema yang dipakai security-edge → `cargo sqlx prepare`.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. Utang: retensi audit (C3).
- Dev DB: container myitaru-dev-postgres-1. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md.
- Berikut: merge PR #40 setelah CI hijau; lalu sesi baru dari main: B6 (tunggu B5) / B7 / B9 / C3. Dev DB lokal drift (webhook_deliveries hilang) — test pakai DB segar.
