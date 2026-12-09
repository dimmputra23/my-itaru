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

const posted = async (calls: Request[], suffix: string, method = "POST") => {
  await waitFor(() => expect(calls.some((c) => c.method === method && c.url.endsWith(suffix))).toBe(true));
  return calls.find((c) => c.method === method && c.url.endsWith(suffix))?.json();
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const INC = {
  id: "i1",
  incident_type: "knc",
  occurred_at: "2026-12-07T02:00:00Z",
  location: "IGD",
  patient_id: null,
  patient_name: null,
  mrn: null,
  encounter_id: null,
  description: "Obat hampir tertukar",
  immediate_action: null,
  grading: null,
  status: "reported",
  reported_by_name: "Perawat",
  reported_at: "2026-12-07T02:10:00Z",
  handled_by_name: null,
  resolution: null,
  closed_at: null,
  report_deadline: "2026-12-09T02:00:00Z",
  reported_late: false,
  rca_root_cause: null,
  rca_action_plan: null,
  rca_by_name: null,
  rca_at: null,
};

describe("Keselamatan Pasien", () => {
  it("staf tanpa izin khusus melapor insiden; hanya tab Insiden", async () => {
    const calls = server([], {
      "GET /api/v1/safety/incidents": () => json(200, []),
      "POST /api/v1/safety/incidents": () => json(201, INC),
    });
    renderAt("/keselamatan");
    expect(await screen.findByText("Laporan Saya")).toBeTruthy();
    expect(screen.queryByText("Alergi")).toBeNull();
    fireEvent.change(screen.getByLabelText("Waktu kejadian"), { target: { value: "2026-12-07T09:00" } });
    fireEvent.change(screen.getByLabelText("Lokasi kejadian"), { target: { value: "IGD" } });
    fireEvent.change(screen.getByLabelText("Kronologi insiden"), { target: { value: "Obat hampir tertukar" } });
    fireEvent.click(screen.getByText("Kirim laporan"));
    expect(await posted(calls, "/api/v1/safety/incidents")).toMatchObject({ incident_type: "knc", location: "IGD", patient_id: null, immediate_action: null });
  });

  it("pengelola insiden memberi grading investigasi", async () => {
    const calls = server(["safety.incident.manage"], {
      "GET /api/v1/safety/incidents": () => json(200, [INC]),
      "POST /api/v1/safety/incidents/i1/investigate": () => json(200, { ...INC, status: "investigating", grading: "kuning" }),
    });
    renderAt("/keselamatan");
    expect(await screen.findByText("Semua Laporan Insiden")).toBeTruthy();
    fireEvent.change(await screen.findByLabelText("Grading risiko"), { target: { value: "kuning" } });
    fireEvent.click(screen.getByText("Investigasi"));
    expect(await posted(calls, "/i1/investigate")).toEqual({ grading: "kuning" });
  });

  it("grading merah wajib RCA sebelum tutup; laporan terlambat ditandai", async () => {
    const red = { ...INC, status: "investigating", grading: "merah", reported_late: true, handled_by_name: "Ka. Unit" };
    const calls = server(["safety.incident.manage"], {
      "GET /api/v1/safety/incidents": () => json(200, [red]),
      "PUT /api/v1/safety/incidents/i1/rca": () => json(200, { ...red, rca_root_cause: "a", rca_action_plan: "b", rca_at: "2026-12-07T03:00:00Z" }),
    });
    renderAt("/keselamatan");
    expect(await screen.findByText(/Terlambat lapor/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Hasil investigasi"), { target: { value: "Selesai" } });
    expect((screen.getByText("Tutup") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Akar masalah"), { target: { value: "Prosedur tidak jelas" } });
    fireEvent.change(screen.getByLabelText("Rencana tindak lanjut"), { target: { value: "Revisi SPO" } });
    fireEvent.click(screen.getByText("Simpan RCA"));
    expect(await posted(calls, "/i1/rca", "PUT")).toEqual({ root_cause: "Prosedur tidak jelas", action_plan: "Revisi SPO" });
  });

  it("perawat mencatat alergi lewat No. RM", async () => {
    const calls = server(["triage.write"], {
      "GET /api/v1/safety/incidents": () => json(200, []),
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: "p1", full_name: "Pasien Uji", mrn: "00000001" }] }),
      "GET /api/v1/patients/p1/allergies": () => json(200, []),
      "POST /api/v1/patients/p1/allergies": () => json(201, {}),
    });
    renderAt("/keselamatan?tab=Alergi");
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000001" } });
    fireEvent.click(screen.getByText("Tampilkan"));
    expect(await screen.findByText("Pasien Uji")).toBeTruthy();
    expect(screen.queryByText("Interaksi Obat")).toBeNull();
    fireEvent.change(screen.getByLabelText("Jenis alergen"), { target: { value: "makanan" } });
    fireEvent.change(screen.getByLabelText("Nama alergen"), { target: { value: "Udang" } });
    fireEvent.click(screen.getByText("Simpan alergi"));
    expect(await posted(calls, "/patients/p1/allergies")).toEqual({ allergen_kind: "makanan", item_id: null, allergen: "Udang", reaction: null, severity: "sedang" });
  });
});
