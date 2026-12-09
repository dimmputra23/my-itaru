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

describe("Akun Staf", () => {
  const ME = { id: "u1", username: "u", full_name: "Admin", role: "super_admin", is_active: true, locked_until: null, last_login_at: null, created_at: "2026-12-01T00:00:00Z" };
  const OTHER = { ...ME, id: USER, username: "budi", full_name: "Budi", role: "dokter", locked_until: "2999-01-01T00:00:00Z" };
  const ROLES = { roles: [{ code: "apoteker", name: "Apoteker" }, { code: "dokter", name: "Dokter" }, { code: "super_admin", name: "Super Admin" }] };

  it("membuat akun, ganti peran, nonaktifkan, reset sandi; akun sendiri tanpa aksi", async () => {
    const sent: Record<string, unknown> = {};
    const record = (key: string, status = 200, reply: unknown = OTHER) => async (req: Request) => {
      sent[key] = await req.json();
      return status === 204 ? new Response(null, { status }) : json(status, reply);
    };
    server(["admin.users.manage"], {
      "GET /admin/users": () => json(200, { users: [ME, OTHER] }),
      "GET /admin/roles": () => json(200, ROLES),
      "POST /admin/users": record("create", 201),
      [`PATCH /admin/users/${USER}`]: async (req) => {
        sent[`patch${Object.keys(sent).length}`] = await req.json();
        return json(200, OTHER);
      },
      [`POST /admin/users/${USER}/reset-password`]: record("reset", 204),
    });
    renderAt("/keamanan-akses");
    expect(await screen.findByText("Terkunci")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Nonaktifkan" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Override" })).toBeNull();

    fireEvent.change(screen.getByLabelText("Peran budi"), { target: { value: "apoteker" } });
    await waitFor(() => expect(Object.values(sent)).toContainEqual({ role: "apoteker" }));
    fireEvent.click(screen.getByRole("button", { name: "Nonaktifkan" }));
    await waitFor(() => expect(Object.values(sent)).toContainEqual({ is_active: false }));

    fireEvent.click(screen.getByRole("button", { name: "Reset sandi" }));
    fireEvent.change(screen.getByLabelText("Kata sandi baru"), { target: { value: "sandi-baru-panjang" } });
    fireEvent.click(screen.getByRole("button", { name: "Setel ulang" }));
    await waitFor(() => expect(sent.reset).toEqual({ password: "sandi-baru-panjang" }));

    fireEvent.change(screen.getByLabelText("Username baru"), { target: { value: "Siti.A" } });
    fireEvent.change(screen.getByLabelText("Nama lengkap staf"), { target: { value: "Siti A" } });
    fireEvent.change(screen.getByLabelText("Peran staf baru"), { target: { value: "dokter" } });
    fireEvent.change(screen.getByLabelText("Kata sandi awal"), { target: { value: "sandi-awal-panjang" } });
    fireEvent.click(screen.getByRole("button", { name: "Buat akun" }));
    await waitFor(() => expect(sent.create).toEqual({ username: "siti.a", full_name: "Siti A", role: "dokter", password: "sandi-awal-panjang" }));
    await waitFor(() => expect((screen.getByLabelText("Kata sandi awal") as HTMLInputElement).value).toBe(""));
  });
});
