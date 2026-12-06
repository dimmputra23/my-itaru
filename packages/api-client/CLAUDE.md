# @myitaru/api-client

- Tipe dari `contracts/openapi/` via openapi-typescript; client runtime openapi-fetch. `src/generated/` jangan diedit tangan: ubah kontrak lalu `pnpm generate`.
- `createApiClient()` memakai `credentials: "same-origin"` (cookie sesi SameSite=Strict); jangan simpan token/PHI di localStorage.
- Cek: `pnpm -F @myitaru/api-client typecheck lint` (lint = cek tipe mutakhir). Uji tipe di `test/*.test-d.ts`.
