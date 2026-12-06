import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const PROFILE = { id: "00000000-0000-0000-0000-000000000001", username: "rm1", full_name: "Petugas RM", role: "pendaftaran_rm" };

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

describe("alur login", () => {
  it("tanpa sesi diarahkan ke login, lalu masuk ke dashboard sesuai izin", async () => {
    let loggedIn = false;
    const fetchMock = vi.fn(async (req: Request) => {
      const url = new URL(req.url);
      if (url.pathname === "/auth/me")
        return loggedIn ? json(200, { user: PROFILE, permissions: ["patient.register"] }) : json(401, { error: { code: "UNAUTHENTICATED", message: "Sesi tidak ada." } });
      if (url.pathname === "/auth/login") {
        expect(await req.json()).toEqual({ username: "rm1", password: "rahasia-uji" });
        loggedIn = true;
        return json(200, { user: PROFILE });
      }
      return json(404, { error: { code: "NOT_FOUND", message: "x" } });
    });
    vi.stubGlobal("fetch", fetchMock);
    renderAt("/dashboard");

    fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "rm1" } });
    fireEvent.change(screen.getByLabelText("Kata sandi"), { target: { value: "rahasia-uji" } });
    fireEvent.click(screen.getByRole("button", { name: "Masuk" }));

    expect(await screen.findByText("Pendaftaran & Front-Office")).toBeTruthy();
    expect(screen.getByText("Petugas RM")).toBeTruthy();
  });

  it("login gagal menampilkan pesan server", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (req: Request) =>
        new URL(req.url).pathname === "/auth/login"
          ? json(401, { error: { code: "INVALID_CREDENTIALS", message: "Username atau kata sandi salah, atau akun sedang dikunci." } })
          : json(401, { error: { code: "UNAUTHENTICATED", message: "Sesi tidak ada." } }),
      ),
    );
    renderAt("/login");
    fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "x" } });
    fireEvent.change(screen.getByLabelText("Kata sandi"), { target: { value: "y" } });
    fireEvent.click(screen.getByRole("button", { name: "Masuk" }));
    expect((await screen.findByRole("alert")).textContent).toContain("INVALID_CREDENTIALS");
  });

  it("edge tidak terjangkau ditampilkan jujur, bukan halaman kosong", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    renderAt("/dashboard");
    expect((await screen.findByRole("alert")).textContent).toContain("NETWORK_ERROR");
  });
});

describe("modul pendaftaran", () => {
  it("tab Pasien Baru hanya untuk izin patient.register; tab dipilih lewat ?tab=", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { user: PROFILE, permissions: ["patient.read"] })));
    renderAt("/pendaftaran?tab=Pasien%20Baru");
    await waitFor(() => expect(screen.getAllByText("Cari Pasien").length).toBeGreaterThan(0));
    expect(screen.queryByText("Pasien Baru")).toBeNull();
    expect(screen.getByRole("button", { name: "Cari" })).toBeTruthy();
  });

  it("No. RM harus 8 digit sebelum tombol cari aktif", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { user: PROFILE, permissions: ["patient.register"] })));
    renderAt("/pendaftaran");
    const input = await screen.findByLabelText("No. RM");
    const button = screen.getByRole("button", { name: "Cari" }) as HTMLButtonElement;
    fireEvent.change(input, { target: { value: "1234" } });
    expect(button.disabled).toBe(true);
    fireEvent.change(input, { target: { value: "00000001" } });
    expect(button.disabled).toBe(false);
  });
});
