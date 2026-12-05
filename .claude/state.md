# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: bangun MYITARU baru sesuai PRD v4.1.0, berkaca dari repo lama dimzzthareza231-design/MYAPP.
- Keputusan: ADR 0001–0011 di docs/adr/ (4 runtime, Alembic pemilik migrasi, Postgres di semua env, Laravel+Baileys, PHI cloud dulu, 12 AI, 25 form, peran RBAC tambahan, PAT-05 terbatas, tabel gap via ADR turunan, fitur lama dibawa/dibuang).
- Kredensial SATUSEHAT/BPJS kosong → 503 jujur, tanpa mock.
- Selesai: aturan hemat token; gap analysis docs/legacy-gap-analysis.md.
- Fase 0 (branch feat/fase0-scaffold): root pnpm+turbo selesai (package.json, pnpm-workspace.yaml, turbo.json, tsconfig.base.json, .editorconfig). Toolchain terpasang (winget): pnpm 12.26, uv 0.13.12, rustup/cargo 1.100.1 (MSVC ada), PHP 8.4.28 (php.ini dibuat, ext pgsql/intl/zip dll aktif), Composer 2.11.3 (%LOCALAPPDATA%Programsmposer), Docker Desktop 4.101, WSL2 + engine 29.10 jalan.
- core-api selesai: services/core-api (FastAPI /health, /api/v1/integrations/status, Alembic dari DATABASE_URL), 3 test lulus, ruff bersih.
- security-edge selesai (branch feat/security-edge-scaffold): Axum /health, Config fail-closed SESSION_SECRET ≥32 byte, Debug redacted; 5 test, clippy bersih.
- wa-gateway selesai: Laravel 13 API-only, /up + /api/v1/status, 3 test, pint bersih.
- Postgres: infra/docker-compose.dev.yml (16-alpine, 127.0.0.1:5432, password wajib dari .env) + .env.example root; diuji: healthy, alembic upgrade head OK, lalu down -v.
- CI: .github/workflows/ci.yml (turbo, core-api + Postgres service + alembic, cargo fmt/clippy/test, pint + artisan test, gitleaks). actionlint + gitleaks lokal bersih. packageManager pnpm@12.26.0 + pnpm-lock.yaml.
- PR #1 dan #2 sudah merge. Branch feat/health-db-check: /health core-api ping DB nyata (503 bila tidak siap), 5 test.
- Sisa Fase 0 di sisi owner: staging via Cloudflare Tunnel, rotasi token lama (Fonnte, Xendit, aksita).
- Berikut: Fase 1 mulai 1a skema identitas+audit (Alembic).
