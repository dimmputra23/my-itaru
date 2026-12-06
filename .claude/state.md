# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md; §5 RBAC, §7 19 domain).
- Keputusan: ADR 0001–0016 (docs/adr/). Kredensial kosong → 503. Tabel di luar PRD §7 butuh ADR 0010-x.
- Fase 0 selesai. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- Merge PR #1–#16 (Fase 0–1h).
- Owner: kerjakan semua yang belum ada dulu, E2E lintas layanan di akhir. Urutan: domain 02 sisa → 1h OpenAPI+TS → frontend → domain 03–19 + integrasi.
- Fase 2a (PR #17): apps/web-core (login, dashboard, pendaftaran, pasien/kunjungan, RME 5 tab) + endpoint master poli/ICD; E2E stack nyata lulus; core-api access log dimatikan (zero-PHI).
- Utang: SQLx belum `query!`/`sqlx prepare` (ADR-0002); role DB produksi INSERT/SELECT-only untuk audit; masa simpan audit (Fase 10).
- Toolchain: gh di "/c/Program Files/GitHub CLI"; deny rule blokir baca lockfile.
- Fase 3a (PR #18, merge): ADR 0016, domain 03 outbox SATUSEHAT.
- Fase 3b (feat/hr-sdm, belum commit): ADR 0017, domain 04 SDM (pegawai, jadwal dokter, roster, tukar shift, presensi, cuti berjenjang, rekap, STR/SIP) + UI web-core /sdm; E2E stack nyata lulus.
- Referensi UI: docs/legacy/app-inti-map.md (app lama db-inti).
- Berikut: commit+PR 3b, lalu domain 05.
