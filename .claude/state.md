# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Riwayat: A1–A4, B2, B5 ADR-0033, C1 SQLx `.sqlx`, C2 `myitaru_audit_writer` selesai. B1 PR #38 terbuka; B9 dipegang sesi lain.
- Alembic: rantai ...→4a0ad58b1d39 (D18)→1f30a2be74c9 (D17 A2)→b425839357f4 (D19 A4)→7c1e5b9d2a40 (B5). Satu head. Ubah skema yang dipakai security-edge → `cargo sqlx prepare`.
- B7 (PR #45, ADR-0036): OTP WA + sesi pasien security-edge; migrasi 4faf73eaf562 (down 7c1e5b9d2a40) — rebase bila B6/C3 merge duluan. B8 (endpoint pasien + gateway aktor pasien) bebas diambil setelah merge.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita. Utang: retensi audit (C3).
- Dev DB: container myitaru-dev-postgres-1. Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md.
- Berikut: sesi baru dari main: B6 (timezone cabang + kunjungan otomatis saat transfer completed) / B7 (OTP portal, Rust) / C3 (retensi audit). Dev DB lokal drift (webhook_deliveries hilang) — test pakai DB segar. Ubah kontrak → `pnpm run generate` di packages/api-client.
- B1: telemedicine memakai pemeriksaan resep farmasi bersama; tes alergi/interaksi ditulis. Tiga tes lokal dilewati karena `TEST_DATABASE_URL` kosong; backlog tetap `[~]` sampai PR #38 di-merge.
- B9 PR #41 (ADR-0037, nomor 0033 bentrok dengan B5): pengingat WA satu kali dari staf, persetujuan eksplisit, pesan generik. Backlog B9 tetap `[~]` sampai merge.
