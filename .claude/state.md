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
- Fase 3g–3k (PR #24–#29, merge): ADR 0022–0026 domain 09 CSSD, 10 Rehab, 11 Telemedicine, 12 CRM, 13 Portal sisi staf (OTP pasien menyusul di security-edge).
- Ref UI: docs/legacy/app-inti-map.md.
- Dev DB: container myitaru-dev-postgres-1 (docker start), password dari env container.
- Fase 3l–3m (PR #30–#31, merge): ADR 0027 Multi-Branch + /cabang; ADR 0028 Patient Safety + /keselamatan. Papan tugas: docs/BACKLOG.md.
- Fase 3n (A1, PR #33 merge): ADR 0029 System Monitoring + UI /monitoring.
- Fase 3o (A3): ADR 0031 Disaster Recovery + UI /pemulihan.
- Fase 3p (A4): ADR 0032 Clinical Pathway + UI /pathway + tab RME.
- Berikut: ambil tugas berikut di docs/BACKLOG.md, sesi baru dari main.
