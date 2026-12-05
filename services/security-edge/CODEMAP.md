# CODEMAP security-edge

- `src/lib.rs` — `Config` (`from_env`, `from_lookup`, `session_secret()`), `ConfigError`, `MIN_SECRET_BYTES`, `router()` dengan `GET /health`; test unit di modul `tests`.
- `src/main.rs` — tracing, bind `BIND_ADDR` (default `127.0.0.1:8100`), serve dengan graceful shutdown.
