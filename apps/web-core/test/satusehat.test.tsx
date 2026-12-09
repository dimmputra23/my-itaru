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

describe("SATUSEHAT & Integrasi", () => {
  it("menampilkan status tanpa kredensial dan status integrasi", async () => {
    server(["integration.satusehat.manage"], {
      "GET /api/v1/satusehat/status": () => json(200, { configured: false, env: "sandbox", waiting_credentials: true, queue: { pending: 4, sent: 0, dead: 1 } }),
      "GET /api/v1/integrations/status": () => json(200, { satusehat: { configured: false, env: "sandbox" }, bpjs_vclaim: { configured: false }, ai: { configured: true } }),
    });
    renderAt("/satusehat");
    expect(await screen.findByText(/menunggu kredensial/)).toBeTruthy();
    expect(screen.getByText("BPJS VClaim")).toBeTruthy();
    expect(screen.getAllByText("Belum dikonfigurasi")).toHaveLength(3);
    expect(screen.getByText("Terkonfigurasi")).toBeTruthy();
  });

  it("mengirim ulang antrean gagal dan memfilter status", async () => {
    let retried = false;
    const calls = server(["integration.satusehat.manage"], {
      "GET /api/v1/satusehat/queue": () => json(200, { items: [{ id: "q1", encounter_id: "e1", resource_type: "Encounter", status: "dead", attempts: 8, next_attempt_at: "2026-12-09T01:00:00Z", last_error_code: "HTTP_400", fhir_id: null, sent_at: null }] }),
      "POST /api/v1/satusehat/queue/q1/retry": () => {
        retried = true;
        return json(200, {});
      },
    });
    renderAt("/satusehat?tab=Antrean");
    expect(await screen.findByText("HTTP_400")).toBeTruthy();
    expect(calls.some((c) => new URL(c.url).searchParams.get("status") === "dead")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Kirim ulang" }));
    await waitFor(() => expect(retried).toBe(true));
    fireEvent.change(screen.getByLabelText("Filter status antrean"), { target: { value: "" } });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/v1/satusehat/queue"))).toBe(true));
  });
});
