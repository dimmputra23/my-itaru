# CODEMAP api-client

- `src/index.ts` — `createApiClient(options)`, tipe `Paths` (core ∪ edge), `Schemas`, `ApiError`, `ApiClient`.
- `src/generated/core-api.ts`, `src/generated/security-edge.ts` — hasil generate, jangan diedit.
- `test/client.test-d.ts` — uji tipe: path/body mengikuti kontrak, path asing ditolak.
