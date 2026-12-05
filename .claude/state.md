# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: MYITARU baru sesuai PRD v4.1.0 (PRD asli ~/Downloads/product_requirements_document_prd_myitaru_simk_simrs.md; §5 RBAC, §7 19 domain).
- Keputusan: ADR 0001–0011 + 0010-a (docs/adr/). Kredensial kosong → 503. Tabel di luar PRD §7 butuh ADR 0010-x.
- Fase 0 selesai. Sisa di owner: staging via Cloudflare Tunnel, rotasi token Fonnte/Xendit/aksita.
- Merge: PR #1–#5 (Fase 0, health, 1a skema domain 01, 1b login staf). PR #6 (1c RBAC) merge.
- Fase 1d (branch feat/audit-trail dari feat/rbac): audit_events + trigger hash-chain + audit_verify() (migrasi b057d05727c8); security-edge audit::record untuk login/logout/override, GET /admin/audit/verify, CLI verify-audit <file-jangkar>. py 21 + rust 25 lulus. PR #7.
- Fase 1e (branch feat/qr-signing dari feat/audit-trail): ADR 0010-b Diterima; document_registry + izin document.issue/revoke (migrasi c3d9e1f27a40); security-edge documents.rs: Ed25519, POST /documents, POST /documents/{id}/revoke, publik GET /v/{token}; env QR_SIGNING_KEY/_ID/FACILITY_NAME wajib. py 27 + rust 34 lulus. Belum commit.
- Utang: SQLx belum `query!`/`sqlx prepare` (ADR-0002); role DB produksi INSERT/SELECT-only untuk audit; masa simpan audit (Fase 10).
- Toolchain: refresh PATH di PowerShell tiap perintah; gh di "/c/Program Files/GitHub CLI"; deny rule memblokir baca lockfile.
- Berikut: commit+PR 1e → 1f seed master (ICD, wilayah, poli) → 1g domain lain (ADR 0010-x) → 1h OpenAPI + client TS.
