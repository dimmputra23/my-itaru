# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: A1–A4, B1 (#38), B2, B5 ADR-0033, B7 (#45 ADR-0036), C1 SQLx `.sqlx`, C2 `myitaru_audit_writer` selesai. B9 dipegang sesi lain.
- Alembic: rantai ...→7c1e5b9d2a40 (B5)→4faf73eaf562 (B7)→e3c7a9b1d204 (C3 ADR-0035). Satu head. Ubah skema yang dipakai security-edge → `cargo sqlx prepare`.
- C3 PR #44: segel+arsip+pangkas audit, `core_api.audit_retention`. Owner: putuskan `AUDIT_RETENTION_DAYS` + jadwal job.
- B8 (endpoint pasien + gateway aktor pasien) bebas diambil.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita.
- Dev DB: container myitaru-dev-postgres-1. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md.
- Berikut: B6 PR #43 / B9 PR #41. Dev DB lokal drift — test pakai DB segar. Ubah kontrak → `pnpm run generate` di packages/api-client.
