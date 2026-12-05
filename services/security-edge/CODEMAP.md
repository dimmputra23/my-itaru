# CODEMAP security-edge

- `src/config.rs` — `Config` (`from_env`, `from_lookup`, `database_url()`, `session_secret()`, `session_ttl_hours`), `ConfigError`.
- `src/crypto.rs` — `hash_password`, `verify_password`, `DUMMY_HASH`, `new_session_token`, `hash_cookie_value`.
- `src/auth.rs` — `routes()`: `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`; `ApiError` (`{"error":{code,message}}`), `COOKIE_NAME`, `MAX_FAILED_LOGINS`, `LOCK_MINUTES`.
- `src/lib.rs` — `AppState`, `lazy_pool`, `router()`, `GET /health` (ping DB nyata).
- `src/main.rs` — tracing, bind `BIND_ADDR`, serve.
- `tests/auth_flow.rs` — login/me/logout, anti-enumerasi, lockout, cookie palsu, user nonaktif (Postgres nyata).
