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

const USER = "11111111-2222-3333-4444-555555555555";

describe("Keamanan Akses", () => {
  it("memverifikasi rantai audit atas permintaan", async () => {
    const calls = server(["audit.read"], {
      "GET /admin/audit/verify": () => json(200, { checked: 120, intact: false, first_broken_id: 77, last_id: 120, last_hash: "ab".repeat(32) }),
    });
    renderAt("/keamanan-akses");
    fireEvent.click(await screen.findByRole("button", { name: "Verifikasi" }));
    expect(await screen.findByText("Rantai putus")).toBeTruthy();
    expect(screen.getByText("77")).toBeTruthy();
    expect(calls.filter((c) => c.url.endsWith("/admin/audit/verify"))).toHaveLength(1);
    expect(screen.queryByText("Override Izin")).toBeNull();
  });

  it("menampilkan, menambah, dan menghapus override izin", async () => {
    let put: unknown = null;
    let deleted = false;
    server(["rbac.override.manage"], {
      [`GET /admin/users/${USER}/overrides`]: () => json(200, { overrides: [{ permission: "patient.read", effect: "deny", reason: "Cuti", granted_by: USER, expires_at: null, created_at: "2026-12-09T00:00:00Z" }] }),
      [`PUT /admin/users/${USER}/overrides/pharmacy.rx.review`]: async (req) => {
        put = await req.json();
        return new Response(null, { status: 204 });
      },
      [`DELETE /admin/users/${USER}/overrides/patient.read`]: () => {
        deleted = true;
        return new Response(null, { status: 204 });
      },
    });
    renderAt("/keamanan-akses");
    fireEvent.change(await screen.findByLabelText("ID pengguna staf"), { target: { value: USER } });
    fireEvent.click(screen.getByRole("button", { name: "Tampilkan" }));
    expect(await screen.findByText("Cuti")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Izin override"), { target: { value: "pharmacy.rx.review" } });
    fireEvent.change(screen.getByLabelText("Alasan override"), { target: { value: "Gantikan apoteker" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan" }));
    await waitFor(() => expect(put).toEqual({ effect: "allow", reason: "Gantikan apoteker", expires_at: null }));
    fireEvent.click(screen.getByRole("button", { name: "Hapus" }));
    await waitFor(() => expect(deleted).toBe(true));
  });
});
