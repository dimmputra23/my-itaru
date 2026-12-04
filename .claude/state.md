# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: bangun MYITARU baru sesuai PRD v4.1.0, berkaca dari repo lama dimzzthareza231-design/MYAPP.
- Keputusan: ADR 0001–0011 di docs/adr/ (4 runtime, Alembic pemilik migrasi, Postgres di semua env, Laravel+Baileys, PHI cloud dulu, 12 AI, 25 form, peran RBAC tambahan, PAT-05 terbatas, tabel gap via ADR turunan, fitur lama dibawa/dibuang).
- Kredensial SATUSEHAT/BPJS kosong → 503 jujur, tanpa mock.
- Selesai: aturan hemat token; gap analysis docs/legacy-gap-analysis.md.
- Berikut: Fase 0 — scaffold monorepo (pnpm+turbo, uv, cargo, composer), docker compose Postgres, CI 4 suite + gitleaks.
