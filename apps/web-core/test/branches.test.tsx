import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const BID = "00000000-0000-0000-0000-0000000000b1";
const TID = "00000000-0000-0000-0000-0000000000b2";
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

const posted = async (calls: Request[], suffix: string) => {
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(suffix))).toBe(true));
  return calls.find((c) => c.method === "POST" && c.url.endsWith(suffix))?.json();
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const BRANCH = { id: BID, code: "RSU01", name: "RS Induk", kind: "rumah_sakit", address: null, phone: null, is_main: true, status: "active", created_at: "2026-12-07T02:00:00Z" };
const TRANSFER = {
  id: TID,
  patient_id: "p1",
  patient_name: "Pasien Uji",
  mrn: "00000001",
  encounter_id: null,
  from_branch_id: BID,
  from_branch_name: "RS Induk",
  to_branch_id: "b2",
  to_branch_name: "Klinik Timur",
  reason: "Butuh CT",
  status: "requested",
  requested_by_name: "Admin",
  requested_at: "2026-12-07T02:00:00Z",
  decided_by_name: null,
  decided_at: null,
  decision_note: null,
  completed_at: null,
};

describe("Multi-Cabang", () => {
  it("admin menambah cabang dan menyimpan konfigurasi", async () => {
    const calls = server(["admin.branches.manage"], {
      "GET /api/v1/branches": () => json(200, [BRANCH]),
      "POST /api/v1/branches": () => json(201, BRANCH),
      [`GET /api/v1/branches/${BID}/configs`]: () => json(200, []),
      [`PUT /api/v1/branches/${BID}/configs/timezone`]: () => json(200, [{ key: "timezone", value: "Asia/Makassar", updated_by_name: "Admin", updated_at: "2026-12-07T02:00:00Z" }]),
    });
    renderAt("/cabang");
    expect(await screen.findByText("Induk")).toBeTruthy();
    expect(screen.queryByText("Nonaktifkan")).toBeNull();
    fireEvent.change(screen.getByLabelText("Kode cabang"), { target: { value: "klt02" } });
    fireEvent.change(screen.getByLabelText("Nama cabang"), { target: { value: "Klinik Timur" } });
    fireEvent.click(screen.getByText("Tambah"));
    expect(await posted(calls, "/api/v1/branches")).toMatchObject({ code: "KLT02", name: "Klinik Timur", kind: "klinik", address: null, is_main: false });

    fireEvent.click(screen.getByText("Konfigurasi"));
    fireEvent.change(await screen.findByLabelText("Nilai konfigurasi"), { target: { value: "Asia/Makassar" } });
    fireEvent.click(screen.getByText("Simpan"));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT" && c.url.endsWith("/configs/timezone"))).toBe(true));
  });

  it("pendaftaran menerima transfer; tanpa izin admin tak ada form cabang", async () => {
    const calls = server(["patient.register"], {
      "GET /api/v1/branches": () => json(200, [BRANCH]),
      "GET /api/v1/branch-transfers": () => json(200, [TRANSFER]),
      [`POST /api/v1/branch-transfers/${TID}/accept`]: () => json(200, { ...TRANSFER, status: "accepted" }),
    });
    renderAt("/cabang?tab=Transfer");
    expect(await screen.findByText("RS Induk → Klinik Timur")).toBeTruthy();
    fireEvent.click(screen.getByText("Terima"));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(`/${TID}/accept`))).toBe(true));
    expect(screen.queryByText("Tambah Cabang")).toBeNull();
  });
});
