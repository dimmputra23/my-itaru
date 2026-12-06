# Kontrak API

Sumber kebenaran bentuk payload. Semua klien memanggil lewat security-edge (ADR-0013).

- `openapi/core-api.json` — dihasilkan dari FastAPI, hanya path `/api/*`. Setelah mengubah endpoint core-api: `cd services/core-api && uv run python -m core_api.openapi_export ../../contracts/openapi/core-api.json`. CI dan `tests/test_openapi_export.py` gagal bila usang.
- `openapi/security-edge.yaml` — ditulis tangan untuk rute milik edge. `services/security-edge/tests/contract.rs` gagal bila rute dan kontrak tidak sama.
- Client TS: `packages/api-client` (`pnpm -F @myitaru/api-client generate`; `lint` gagal bila tipe usang).
