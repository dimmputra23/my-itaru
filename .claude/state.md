# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: bangun MYITARU baru sesuai PRD v4.1.0, berkaca dari repo lama dimzzthareza231-design/MYAPP.
- Keputusan: ADR 0001–0011 di docs/adr/ (4 runtime, Alembic pemilik migrasi, Postgres di semua env, Laravel+Baileys, PHI cloud dulu, 12 AI, 25 form, peran RBAC tambahan, PAT-05 terbatas, tabel gap via ADR turunan, fitur lama dibawa/dibuang).
- Kredensial SATUSEHAT/BPJS kosong → 503 jujur, tanpa mock.
- Selesai: aturan hemat token; gap analysis docs/legacy-gap-analysis.md.
- Fase 0 (branch feat/fase0-scaffold): root pnpm+turbo selesai (package.json, pnpm-workspace.yaml, turbo.json, tsconfig.base.json, .editorconfig). Toolchain terpasang (winget): pnpm 12.26, uv 0.13.12, rustup/cargo 1.100.1 (MSVC ada), PHP 8.4.28 (php.ini dibuat, ext pgsql/intl/zip dll aktif), Composer 2.11.3 (%LOCALAPPDATA%Programsmposer), Docker Desktop 4.101 — WSL2 belum ada, perlu `wsl --install --no-distribution` (admin) + restart.
- core-api selesai: services/core-api (FastAPI /health, /api/v1/integrations/status, Alembic dari DATABASE_URL), 3 test lulus, ruff bersih.
- Berikut: security-edge (Axum), wa-gateway (Laravel), docker compose Postgres, CI 4 suite + gitleaks.
