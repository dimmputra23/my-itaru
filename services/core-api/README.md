# core-api

FastAPI untuk domain klinis/admin, AI, dokumen, dan outbox worker (ADR-0001). Pemilik tunggal migrasi skema lewat Alembic (ADR-0002).

```sh
uv sync
uv run pytest -q
uv run core-api              # http://127.0.0.1:8000
DATABASE_URL=postgresql+psycopg://... uv run alembic upgrade head
```
