# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md; §5 RBAC, §7 19 domain).
- Keputusan: ADR 0001–0011 + 0010-a (docs/adr/). Kredensial kosong → 503. Tabel di luar PRD §7 butuh ADR 0010-x.
- Fase 0 selesai. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- Merge: PR #1–#5 (Fase 0, health, 1a skema domain 01, 1b login staf). PR #6 (1c RBAC), #7 (1d audit), #8 (1e QR) merge.
- Fase 1d: audit_events hash-chain (b057d05727c8), verify-audit CLI.
- Fase 1e: document_registry (c3d9e1f27a40), Ed25519 QR, /documents, publik /v/{token}; env QR_SIGNING_KEY/_ID/FACILITY_NAME wajib.
- Fase 1f (branch feat/master-data): ADR 0010-c Diterima (data master tidak di-commit, impor CSV; poli kosong). Tabel icd10_codes, icd9cm_codes, regions, clinics (migrasi 3fa43d79cac5) + CLI core_api.masterdata. py 39 lulus. PR dibuka.
- Utang: SQLx belum `query!`/`sqlx prepare` (ADR-0002); role DB produksi INSERT/SELECT-only untuk audit; masa simpan audit (Fase 10).
- Toolchain: refresh PATH di PowerShell tiap perintah; gh di "/c/Program Files/GitHub CLI"; deny rule memblokir baca lockfile.
- Berikut: 1g domain lain (ADR 0010-x) → 1h OpenAPI + client TS.
