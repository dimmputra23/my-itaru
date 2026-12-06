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
- Fase 3a (PR #18, merge): ADR 0016, domain 03 outbox SATUSEHAT.
- Fase 3b (PR #19, merge): ADR 0017, domain 04 SDM + UI /sdm.
- Fase 3c (PR #20, merge): ADR 0018, domain 05 farmasi (katalog, stok batch FEFO, kartu stok append-only, e-resep + safety check, verifikasi ganda, etiket, lap. narkotika, defecta) + UI /farmasi + tab E-Resep RME; E2E stack nyata lulus.
- Referensi UI: docs/legacy/app-inti-map.md (app lama db-inti).
- Fase 3d (PR #21, merge): ADR 0019, domain 06 ICU (admisi, flowsheet vital/ventilator/balance cairan append-only + koreksi supersedes) + UI /icu; tes core-api & web-core lulus; E2E lintas layanan belum (dikumpulkan di akhir).
- Dev DB: container myitaru-dev-postgres-1 (docker start), password dari env container.
- Fase 3e (feat/ok): ADR 0020, domain 07 OK (paket, booking + bentrok kamar, status intra-operasi, BMHP FEFO via kartu stok, laporan operasi) + UI /ok; direktori pegawai kini memuat staff_user_id.
- Berikut: review/merge PR 3e, lalu domain 08 Gizi (sesi baru).
