import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
type Routes = Record<string, (req: Request) => Response | Promise<Response>>;

function server(permissions: string[], routes: Routes) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: { id: "u1", username: "u", full_name: "Admin", role: "x" }, permissions });
      const handler = routes[`${req.method} ${url.pathname}`];
      return handler ? handler(req) : json(404, { error: { code: "NOT_FOUND", message: url.pathname } });
    }),
  );
  return calls;
}

function renderAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const KEY = { id: "k1", name: "LIS", key_prefix: "mk_abc", permissions: ["patient.read"], created_at: "2026-12-01T00:00:00Z", expires_at: null, revoked_at: null };
const SECRET = "mk_abc.rahasia-sekali";

describe("Integrasi & API", () => {
  it("membuat API key, menampilkan kunci mentah sekali, lalu mencabut", async () => {
    let posted: unknown = null;
    let revoked = false;
    server(["admin.api_keys.manage"], {
      "GET /api/v1/admin/api-keys": () => json(200, { items: [KEY] }),
      "POST /api/v1/admin/api-keys": async (req) => {
        posted = await req.json();
        return json(201, { ...KEY, secret: SECRET });
      },
      "POST /api/v1/admin/api-keys/k1/revoke": () => {
        revoked = true;
        return json(200, { ...KEY, revoked_at: "2026-12-09T00:00:00Z" });
      },
    });
    renderAt("/integrasi");
    expect(await screen.findByText("mk_abc")).toBeTruthy();
    expect(screen.queryByText("Perangkat WA")).toBeNull();
    fireEvent.change(screen.getByLabelText("Nama API key"), { target: { value: "LIS" } });
    fireEvent.change(screen.getByLabelText("Izin API key"), { target: { value: "patient.read, encounter.read" } });
    fireEvent.click(screen.getByRole("button", { name: "Buat" }));
    await waitFor(() => expect(posted).toEqual({ name: "LIS", permissions: ["patient.read", "encounter.read"], expires_at: null }));
    expect((await screen.findByLabelText("API key mentah")).textContent).toBe(SECRET);
    fireEvent.click(screen.getByRole("button", { name: "Sudah disalin" }));
    expect(screen.queryByText(SECRET)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cabut" }));
    await waitFor(() => expect(revoked).toBe(true));
  });

  it("menampilkan 503 WA apa adanya saat pairing tanpa konfigurasi", async () => {
    server(["admin.wa.pair"], {
      "GET /api/v1/admin/wa/device-sessions": () => json(200, { items: [] }),
      "POST /api/v1/admin/wa/device-sessions/pair": () => json(503, { error: { code: "NOT_CONFIGURED", message: "WhatsApp sidecar belum dikonfigurasi." } }),
    });
    renderAt("/integrasi");
    fireEvent.change(await screen.findByLabelText("Nama perangkat WA"), { target: { value: "HP Pendaftaran" } });
    fireEvent.click(screen.getByRole("button", { name: "Pasangkan" }));
    expect(await screen.findByText(/belum dikonfigurasi/)).toBeTruthy();
    expect(screen.queryByText("API Key")).toBeNull();
  });

  it("memfilter outbox WA per status", async () => {
    const calls = server(["admin.wa.pair"], {
      "GET /api/v1/admin/wa/device-sessions": () => json(200, { items: [] }),
      "GET /api/v1/admin/wa/outbox": () => json(200, { items: [{ id: "m1", idempotency_key: "x", status: "failed", attempts: 3, created_at: "2026-12-09T01:00:00Z", sent_at: null, last_error_code: "PROVIDER_TIMEOUT" }] }),
    });
    renderAt("/integrasi?tab=Outbox%20WA");
    expect(await screen.findByText("PROVIDER_TIMEOUT")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter status outbox"), { target: { value: "failed" } });
    await waitFor(() => expect(calls.some((c) => new URL(c.url).searchParams.get("status") === "failed")).toBe(true));
  });
});
