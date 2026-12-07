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

const SCHEDULE = { id: "s1", code: "DB_HARIAN", scope: "database", frequency: "daily", run_minute: 30, run_hour: 1, weekday: null, retention_days: 30, target_code: "NAS_RS", is_active: true, last_status: "failed", last_completed_at: null, last_verified_at: null, is_overdue: true };
const ARCHIVE = { id: "a1", schedule_id: "s1", target_code: "NAS_RS", status: "completed", started_at: "2026-12-07T01:30:00Z", finished_at: "2026-12-07T01:40:00Z", size_bytes: 10485760, checksum_sha256: "a".repeat(64), is_encrypted: true, error_code: null, expires_at: "2027-01-06T01:30:00Z", last_restore_result: null };

describe("Pemulihan Bencana", () => {
  it("menampilkan jadwal terlambat dan membuat jadwal baru", async () => {
    let posted: unknown = null;
    server(["admin.backup.manage"], {
      "GET /api/v1/backup/schedules": () => json(200, [SCHEDULE]),
      "POST /api/v1/backup/schedules": async (req) => {
        posted = await req.json();
        return json(201, SCHEDULE);
      },
    });
    renderAt("/pemulihan");
    expect(await screen.findByText("Terlambat")).toBeTruthy();
    expect(screen.getByText("Belum pernah sukses")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Kode jadwal"), { target: { value: "full_mingguan" } });
    fireEvent.change(screen.getByLabelText("Frekuensi backup"), { target: { value: "weekly" } });
    fireEvent.change(screen.getByLabelText("Kode target"), { target: { value: "nas_rs" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan" }));
    await waitFor(() => expect(posted).toMatchObject({ code: "FULL_MINGGUAN", frequency: "weekly", weekday: 7, run_hour: 1, target_code: "NAS_RS" }));
  });

  it("mencatat uji restore gagal dengan kode error", async () => {
    let posted: unknown = null;
    server(["admin.backup.manage"], {
      "GET /api/v1/backup/schedules": () => json(200, []),
      "GET /api/v1/backup/archives": () => json(200, [ARCHIVE]),
      "POST /api/v1/backup/archives/a1/verifications": async (req) => {
        posted = await req.json();
        return json(201, {});
      },
    });
    renderAt("/pemulihan?tab=Arsip");
    fireEvent.click(await screen.findByRole("button", { name: "Catat uji restore" }));
    expect(screen.getByText("10.0 MB")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Hasil uji restore"), { target: { value: "failed" } });
    fireEvent.change(screen.getByLabelText("Kode error restore"), { target: { value: "pg_restore_fail" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan hasil" }));
    await waitFor(() => expect(posted).toEqual({ result: "failed", checksum_match: false, duration_seconds: null, error_code: "PG_RESTORE_FAIL" }));
  });

  it("staf tanpa izin tidak bisa membuka modul", async () => {
    const calls = server(["admin.settings.manage"], {});
    renderAt("/pemulihan");
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(calls.some((c) => c.url.includes("/backup/"))).toBe(false);
  });
});
