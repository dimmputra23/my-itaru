# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: A1–A4, B1 (#38), B2, B5 ADR-0033, B7 (#45 ADR-0036), C1 SQLx `.sqlx`, C2 `myitaru_audit_writer`, C3 (#44 ADR-0035) selesai. B3 (ADR-0038) PR dibuka: batas lapor 2×24 jam + RCA merah. B9 PR #41 (ADR-0037): pengingat WA satu kali dari staf, persetujuan eksplisit, pesan generik; backlog `[~]` sampai merge.
- Alembic: ...→7c1e5b9d2a40 (B5)→4faf73eaf562 (B7)→e3c7a9b1d204 (C3)→01035a2b8356 (B6)→36397e2fc9bb (B3). Satu head. Ubah skema yang dipakai security-edge → `cargo sqlx prepare`.
- B6 (#43) selesai (ADR-0034: `hr.staff_today`/`branch_scope.zone`, transfer complete → kunjungan cabang tujuan).
- C3: owner putuskan `AUDIT_RETENTION_DAYS` + jadwal job `core_api.audit_retention`.
- Bebas diambil: B4 (setelah B3 merge), B8, B10.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita.
- Dev DB: container myitaru-dev-postgres-1 (drift) — test pakai DB segar. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md. Ubah kontrak → `pnpm run generate` di packages/api-client.
