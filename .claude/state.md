# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md; §5 RBAC, §7 19 domain).
- Keputusan: ADR 0001–0016 (docs/adr/). Kredensial kosong → 503. Tabel di luar PRD §7 butuh ADR 0010-x.
- Fase 0 selesai. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- Merge PR #1–#16 (Fase 0–1h).
- Owner: kerjakan semua yang belum ada dulu, E2E lintas layanan di akhir. Urutan: domain 02 sisa → 1h OpenAPI+TS → frontend → domain 03–19 + integrasi.
- Fase 2a (PR #17): apps/web-core (login, dashboard, pendaftaran, pasien/kunjungan, RME 5 tab) + endpoint master poli/ICD; E2E stack nyata lulus; core-api access log dimatikan (zero-PHI).
- Utang: SQLx belum `query!`/`sqlx prepare` (ADR-0002); role DB produksi INSERT/SELECT-only untuk audit; masa simpan audit (Fase 10).
- Token: target -90% per tugas (CLAUDE.md "Sesi & turn", docs/token-discipline.md §7); satu domain = satu sesi.
- Toolchain: gh di "/c/Program Files/GitHub CLI"; deny rule blokir baca lockfile.
- Fase 3a–3f (PR #18–#23, merge): ADR 0016–0021; domain 03 outbox SATUSEHAT, 04 SDM, 05 farmasi (E2E lulus), 06 ICU, 07 OK, 08 Gizi + UI masing-masing.
- Fase 3g (PR #24, merge): ADR 0022, domain 09 CSSD + UI /cssd.
- Referensi UI: docs/legacy/app-inti-map.md (app lama db-inti).
- Dev DB: container myitaru-dev-postgres-1 (docker start), password dari env container.
- Fase 3h (PR #25, merge): ADR 0023, domain 10 Rehab + UI /rehab.
- Fase 3i (PR #26, merge): ADR 0024, domain 11 Telemedicine (sesi, SOAP, e-resep tertaut farmasi, video 503 tanpa config) + UI /telemedicine.
- Fase 3j (PR #28, merge): ADR 0025, domain 12 CRM (keluhan, tindak lanjut, survei+NPS, izin crm.manage) + UI /crm.
- Fase 3k (PR domain 13, branch feat/patient-portal): ADR 0026 Portal sisi staf + UI /portal; menyusul OTP pasien (security-edge).
- Berikut: domain 14 (branch dari main setelah merge).
