# CODEMAP core-api

- `src/core_api/config.py` — `Settings` (env), `get_settings()`, properti `satusehat_configured`, `bpjs_vclaim_configured`, `ai_configured`.
- `src/core_api/main.py` — `app`; `GET /health` (ping DB nyata, 503 bila unconfigured/error); `GET /api/v1/integrations/status`; `run()`.
- `src/core_api/db.py` — `Base` (naming convention), `get_engine(url)`, `ping(url)` → ok/unconfigured/error.
- `migrations/env.py` — Alembic, URL dari `DATABASE_URL`, fail-closed bila kosong.
- `tests/conftest.py` — isolasi env developer; `tests/test_app.py` — health, status integrasi, tidak bocor rahasia.
