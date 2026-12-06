/**
 * Client API MYITARU. Semua permintaan lewat security-edge (ADR-0013): endpoint edge
 * (`/auth/*`, `/documents`, ...) dan `/api/*` yang diteruskan ke core-api.
 * Tipe dihasilkan dari `contracts/openapi/` (`pnpm generate`); jangan edit `src/generated`.
 */
import createClient, { type ClientOptions } from "openapi-fetch";
import type { components as CoreComponents, paths as CorePaths } from "./generated/core-api";
import type { components as EdgeComponents, paths as EdgePaths } from "./generated/security-edge";

export type Paths = CorePaths & EdgePaths;
export type Schemas = CoreComponents["schemas"] & EdgeComponents["schemas"];
export type ApiError = CoreComponents["schemas"]["ApiError"];

/** Cookie sesi `myitaru_session` HttpOnly + SameSite=Strict: hanya dikirim same-origin. */
export function createApiClient(options: Omit<ClientOptions, "credentials"> = {}) {
  return createClient<Paths>({ baseUrl: "", ...options, credentials: "same-origin" });
}

export type ApiClient = ReturnType<typeof createApiClient>;
