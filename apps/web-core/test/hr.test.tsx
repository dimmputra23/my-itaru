import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const PROFILE = { id: "00000000-0000-0000-0000-000000000009", username: "staf1", full_name: "Staf Uji", role: "perawat" };
const ME = {
  id: "11111111-1111-1111-1111-111111111111",
  staff_user_id: PROFILE.id,
  employee_no: "P-01",
  full_name: "Staf Uji",
  unit: "igd",
  position: "Perawat",
  profession: "keperawatan",
  is_active: true,
  hired_on: null,
  work_phone: null,
  work_email: null,
  str_number: null,
  str_expires_on: null,
  sip_number: null,
  sip_expires_on: null,
};

function renderAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

function server(permissions: string[], routes: Record<string, (req: Request) => Response | Promise<Response>>) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: PROFILE, permissions });
      const key = `${req.method} ${url.pathname}`;
      const handler = routes[key];
      return handler ? handler(req) : json(404, { error: { code: "NOT_FOUND", message: key } });
    }),
  );
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("modul SDM", () => {
  it("muncul di dashboard untuk semua staf dan portal memberi tahu bila akun belum tertaut", async () => {
    server([], {
      "GET /api/v1/hr/me": () => json(403, { error: { code: "EMPLOYEE_NOT_LINKED", message: "x" } }),
    });
    renderAt("/dashboard");
    fireEvent.click(await screen.findByText("SDM & Shift"));
    expect(await screen.findByText(/belum tertaut ke data pegawai/)).toBeTruthy();
    expect(screen.queryByText("Persetujuan")).toBeNull();
    expect(screen.queryByText("Kredensial")).toBeNull();
  });

  it("presensi masuk dan pengajuan cuti memanggil endpoint dengan isian form", async () => {
    let clockedIn = false;
    const calls = server([], {
      "GET /api/v1/hr/me": () => json(200, ME),
      "GET /api/v1/hr/me/attendance": () =>
        json(200, { items: clockedIn ? [{ id: "a1", work_date: "2026-12-06", clock_in_at: "2026-12-06T01:00:00Z", clock_out_at: null }] : [] }),
      "POST /api/v1/hr/me/attendance/clock-in": () => {
        clockedIn = true;
        return json(201, {});
      },
      "GET /api/v1/hr/me/leave-requests": () => json(200, { items: [] }),
      "POST /api/v1/hr/me/leave-requests": () => json(201, {}),
      "GET /api/v1/hr/me/rosters": () => json(200, { items: [] }),
      "GET /api/v1/hr/rosters": () => json(200, { items: [] }),
      "GET /api/v1/hr/shift-swaps": () => json(200, { items: [] }),
    });
    renderAt("/sdm");
    fireEvent.click(await screen.findByRole("button", { name: /Presensi Masuk/ }));
    expect(await screen.findByText("Belum pulang")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Alasan"), { target: { value: "Keperluan keluarga" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajukan" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/api/v1/hr/me/leave-requests"))).toBe(true));
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/api/v1/hr/me/leave-requests"));
    expect(await post?.json()).toMatchObject({ leave_type: "tahunan", reason: "Keperluan keluarga" });
    // roster unit yang dibaca portal = unit pegawai sendiri
    const roster = calls.find((c) => new URL(c.url).pathname === "/api/v1/hr/rosters");
    expect(new URL(roster?.url ?? "http://x").searchParams.get("unit")).toBe("igd");
  });

  it("Kepala Unit melihat tab Persetujuan dan galat server tampil apa adanya", async () => {
    server(["hr.leave.approve", "hr.shift_swap.approve"], {
      "GET /api/v1/hr/me": () => json(200, ME),
      "GET /api/v1/hr/leave-requests": () =>
        json(200, {
          items: [
            {
              id: "l1",
              employee_id: "e2",
              full_name: "Rekan Uji",
              unit: "igd",
              leave_type: "sakit",
              start_date: "2026-12-10",
              end_date: "2026-12-11",
              reason: "Demam",
              status: "pending",
              unit_approved_at: null,
              decided_at: null,
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        }),
      "POST /api/v1/hr/leave-requests/l1/decide": () => json(403, { error: { code: "OUT_OF_UNIT", message: "Hanya untuk pegawai di unit Anda." } }),
      "GET /api/v1/hr/shift-swaps": () => json(200, { items: [] }),
    });
    renderAt("/sdm?tab=Persetujuan");
    expect(await screen.findByText("Rekan Uji")).toBeTruthy();
    expect(screen.queryByText("Kredensial")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Setujui" }));
    expect(await screen.findByText("OUT_OF_UNIT")).toBeTruthy();
  });
});
