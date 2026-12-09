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

const ROW = { is_main: false, timezone: "Asia/Jakarta", visits_today: 0, amb_today: 0, emer_today: 0, imp_today: 0, active_encounters: 0, inpatients: 0, transfers_in_pending: 0, transfers_out_pending: 0, expiring_batches: 0 };
const OVERVIEW = {
  generated_at: "2026-12-09T02:00:00Z",
  expiry_days: 30,
  branches: [
    { ...ROW, branch_id: "b1", code: "PST", name: "RS Pusat", is_main: true, visits_today: 12, emer_today: 4, expiring_batches: 3 },
    { ...ROW, branch_id: null, code: null, name: "Tanpa cabang", visits_today: 1 },
  ],
  totals: { visits_today: 13, active_encounters: 7, inpatients: 2, transfers_in_pending: 1, expiring_batches: 3 },
};

describe("Command Center", () => {
  it("direksi melihat total dan baris per cabang", async () => {
    server(["command_center.read"], { "GET /api/v1/command-center/overview": () => json(200, OVERVIEW) });
    renderAt("/command-center");
    expect(await screen.findByText("RS Pusat")).toBeTruthy();
    expect(screen.getByText("13")).toBeTruthy();
    expect(screen.getByText("Induk")).toBeTruthy();
    expect(screen.getByText("Tanpa cabang")).toBeTruthy();
  });

  it("muat ulang memanggil endpoint lagi", async () => {
    let loads = 0;
    server(["dashboard.executive.read"], {
      "GET /api/v1/command-center/overview": () => {
        loads += 1;
        return json(200, OVERVIEW);
      },
    });
    renderAt("/command-center");
    fireEvent.click(await screen.findByRole("button", { name: "Muat ulang" }));
    await waitFor(() => expect(loads).toBe(2));
  });

  it("staf tanpa izin tidak bisa membuka modul", async () => {
    const calls = server(["patient.read"], {});
    renderAt("/command-center");
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(screen.queryByText("Per Cabang")).toBeNull();
    expect(calls.some((c) => c.url.includes("/command-center/"))).toBe(false);
  });
});
