# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU PRD v4.1.0 (§5 RBAC, §7 19 domain); satu domain/PR per sesi. Kredensial kosong → 503; zero-PHI audit/log.
- Selesai (merge): A1–A4; B1–B10 (B3 #46 ADR-0038, B4 #49 ADR-0041, B6 #43, B7 #45 ADR-0036, B8 #48 ADR-0040, B9 #41 ADR-0037, B10 #47 ADR-0039); C1–C3 (#39, #44 ADR-0035); D1 #50.
- Alembic head: 520df964aa5b (B4). Satu head. Ubah skema yang dipakai security-edge → `cargo sqlx prepare`.
- E2E (D1): `node scripts/e2e.mjs` + `docs/e2e.md`. Butuh 2 akun: `E2E_STAFF_*` (pendaftaran_rm) + `E2E_ADMIN_*` (audit.read); belum ada API buat staf. Tanpa job CI. Langkah B4 belum masuk script.
- C3: owner putuskan `AUDIT_RETENTION_DAYS` + jadwal job `core_api.audit_retention`.
- Owner-only: Cloudflare Tunnel staging, rotasi Fonnte/Xendit/aksita.
- Dev DB: container myitaru-dev-postgres-1 (drift) — test/E2E pakai DB segar (`docker run postgres:16-alpine` port lain). Toolchain: gh di "/c/Program Files/GitHub CLI". Ref UI: docs/legacy/app-inti-map.md. Ubah kontrak → `pnpm run generate` di packages/api-client.
