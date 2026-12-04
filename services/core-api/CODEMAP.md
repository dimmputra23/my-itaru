# CODEMAP core-api

- `src/core_api/config.py` — `Settings` (env), `get_settings()`, properti `satusehat_configured`, `bpjs_vclaim_configured`, `ai_configured`.
- `src/core_api/main.py` — `app`; `GET /health`; `GET /api/v1/integrations/status`; `run()`.
- `src/core_api/db.py` — `Base` dengan naming convention constraint.
- `migrations/env.py` — Alembic, URL dari `DATABASE_URL`, fail-closed bila kosong.
- `tests/conftest.py` — isolasi env developer; `tests/test_app.py` — health, status integrasi, tidak bocor rahasia.
