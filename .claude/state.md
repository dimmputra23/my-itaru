# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md; §5 RBAC, §7 19 domain).
- Keputusan: ADR 0001–0011 + 0010-a (docs/adr/). Kredensial kosong → 503. Tabel di luar PRD §7 butuh ADR 0010-x.
- Fase 0 selesai. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- Merge: PR #1–#5 (Fase 0, health, 1a skema domain 01, 1b login staf). PR #6 (1c RBAC), #7 (1d audit), #8 (1e QR) merge.
- Fase 1d: audit_events hash-chain (b057d05727c8), verify-audit CLI.
- Fase 1e: document_registry (c3d9e1f27a40), Ed25519 QR, /documents, publik /v/{token}; env QR_SIGNING_KEY/_ID/FACILITY_NAME wajib.
- Fase 1f: master ICD/wilayah/poli (3fa43d79cac5) + CLI core_api.masterdata; data via CSV. PR #9 merge.
- Fase 1g-a (branch feat/patients): ADR 0012 (No. RM 8 digit, NIK AES-GCM + blind index, env PHI_ENCRYPTION_KEY/PHI_BLIND_INDEX_KEY). patients + encounters (d9d7f17d70ea), core_api.phi. py 62 lulus. PR dibuka.
- Utang: SQLx belum `query!`/`sqlx prepare` (ADR-0002); role DB produksi INSERT/SELECT-only untuk audit; masa simpan audit (Fase 10).
- Toolchain: refresh PATH di PowerShell tiap perintah; gh di "/c/Program Files/GitHub CLI"; deny rule memblokir baca lockfile.
- Berikut: endpoint pasien/kunjungan (butuh desain auth core-api↔security-edge) → 1h OpenAPI + client TS.
