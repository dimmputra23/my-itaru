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

const OVERVIEW = {
  services: [{ id: "h1", service: "wa-gateway", status: "down", latency_ms: null, detail_code: "UPSTREAM_TIMEOUT", checked_at: "2026-12-07T02:00:00Z" }],
  bridges: [{ device_code: "PRN-01", kind: "printer_thermal", location: "Loket Farmasi", status: "error", error_code: "PAPER_OUT", last_seen_at: "2026-12-07T01:00:00Z", is_stale: true }],
  error_rates: [{ service: "security-edge", window_start: "2026-12-07T01:00:00Z", window_minutes: 5, request_count: 200, error_count: 10, error_rate: 0.05, top_error_code: "UPSTREAM_503" }],
  stale_after_minutes: 5,
};

describe("Monitoring Sistem", () => {
  it("direksi melihat ringkasan tanpa tombol cek", async () => {
    server(["command_center.read"], { "GET /api/v1/monitoring/overview": () => json(200, OVERVIEW) });
    renderAt("/monitoring");
    expect(await screen.findByText("UPSTREAM_TIMEOUT")).toBeTruthy();
    expect(screen.getByText("Mati")).toBeTruthy();
    expect(screen.getByText("Tidak terpantau")).toBeTruthy();
    expect(screen.getByText("5.0%")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Cek core-api & database" })).toBeNull();
  });

  it("super admin menjalankan cek lalu memuat ulang", async () => {
    let loads = 0;
    const calls = server(["admin.settings.manage"], {
      "GET /api/v1/monitoring/overview": () => {
        loads += 1;
        return json(200, OVERVIEW);
      },
      "POST /api/v1/monitoring/health-metrics/probe": () => json(201, []),
    });
    renderAt("/monitoring");
    fireEvent.click(await screen.findByRole("button", { name: "Cek core-api & database" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/health-metrics/probe"))).toBe(true));
    await waitFor(() => expect(loads).toBe(2));
  });

  it("staf tanpa izin tidak bisa membuka modul", async () => {
    const calls = server(["patient.read"], {});
    renderAt("/monitoring");
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(screen.queryByText("Kesehatan Layanan")).toBeNull();
    expect(calls.some((c) => c.url.includes("/monitoring/"))).toBe(false);
  });
});
