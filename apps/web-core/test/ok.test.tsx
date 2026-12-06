import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const ME = "00000000-0000-0000-0000-0000000000d1";
const BK = "00000000-0000-0000-0000-0000000000b9";
const ENC = "00000000-0000-0000-0000-0000000000e1";
const PAT = "00000000-0000-0000-0000-0000000000a1";
const ITEM = "00000000-0000-0000-0000-0000000000c1";
const BOOKING = {
  id: BK,
  encounter_id: ENC,
  patient_id: PAT,
  patient_name: "Pasien OK",
  mrn: "00000001",
  package_id: "p1",
  package_code: "APP",
  procedure_name: "Appendektomi",
  room_code: "ok_1",
  scheduled_start: "2026-12-06T02:00:00Z",
  duration_min: 90,
  surgeon_id: ME,
  surgeon_name: "dr. Bedah",
  anesthetist_id: null,
  anesthetist_name: null,
  anesthesia_type: "umum",
  urgency: "cito",
  status: "in_surgery",
  arrived_at: "2026-12-06T01:50:00Z",
  incision_at: "2026-12-06T02:10:00Z",
  closure_at: null,
  completed_at: null,
  cancelled_at: null,
  cancel_reason: null,
  created_by: ME,
  has_report: false,
};
const PACKAGE = {
  id: "p1",
  code: "APP",
  name: "Appendektomi",
  icd9_code: null,
  est_duration_min: 90,
  is_active: true,
  default_items: [{ item_id: ITEM, quantity: 10, code: "KASA", name: "Kasa steril", uom: "pcs" }],
};

type Routes = Record<string, (req: Request) => Response | Promise<Response>>;

function server(permissions: string[], routes: Routes) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: { id: ME, username: "u", full_name: "Staf Uji", role: "x" }, permissions });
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

describe("Kamar Operasi", () => {
  it("petugas OK mencatat BMHP dari isi paket dan galat server tampil apa adanya", async () => {
    let posts = 0;
    const calls = server(["ok.schedule.manage", "patient.read"], {
      "GET /api/v1/ok/bookings": () => json(200, { items: [BOOKING] }),
      "GET /api/v1/ok/packages": () => json(200, { items: [PACKAGE] }),
      "GET /api/v1/hr/employees": () => json(200, { items: [] }),
      [`GET /api/v1/ok/bookings/${BK}`]: () => json(200, BOOKING),
      [`GET /api/v1/ok/bookings/${BK}/consumables`]: () => json(200, { items: [] }),
      [`POST /api/v1/ok/bookings/${BK}/consumables`]: () =>
        ++posts === 1 ? json(201, { items: [] }) : json(409, { error: { code: "INSUFFICIENT_STOCK", message: "Stok Kasa steril di depo_ok tidak mencukupi." } }),
      [`POST /api/v1/ok/bookings/${BK}/status`]: () => json(200, { ...BOOKING, status: "recovery" }),
    });
    renderAt("/ok");
    expect(await screen.findByText("Pasien OK")).toBeTruthy();
    expect(screen.getByText("CITO")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buka" }));
    fireEvent.click(await screen.findByRole("button", { name: "Kasa steril × 10" }));
    fireEvent.click(screen.getByRole("button", { name: "Catat pemakaian (FEFO)" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/consumables"))).toBe(true));
    const body = await calls.find((c) => c.method === "POST" && c.url.endsWith("/consumables"))?.json();
    expect(body).toEqual({ item_id: ITEM, quantity: 10, location: "depo_ok" });

    fireEvent.click(screen.getByRole("button", { name: "Kasa steril × 10" }));
    fireEvent.click(screen.getByRole("button", { name: "Catat pemakaian (FEFO)" }));
    expect(await screen.findByText("INSUFFICIENT_STOCK")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Selesai operasi (ruang pulih)" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/status"))).toBe(true));
    expect(await calls.find((c) => c.url.endsWith("/status"))?.json()).toEqual({ status: "recovery" });
    // Bukan operator: form laporan tidak muncul untuk petugas OK.
    expect(screen.queryByLabelText("ICD-9-CM tindakan utama")).toBeNull();
  });

  it("operator membuat laporan dengan merujuk form Laporan Operasi final", async () => {
    const calls = server(["order.ok.create", "patient.read"], {
      "GET /api/v1/ok/bookings": () => json(200, { items: [BOOKING] }),
      "GET /api/v1/ok/packages": () => json(200, { items: [PACKAGE] }),
      "GET /api/v1/hr/employees": () => json(200, { items: [] }),
      [`GET /api/v1/ok/bookings/${BK}`]: () => json(200, BOOKING),
      [`GET /api/v1/ok/bookings/${BK}/consumables`]: () => json(200, { items: [] }),
      [`GET /api/v1/encounters/${ENC}/dossiers`]: () =>
        json(200, {
          dossiers: [
            { id: "d1", encounter_id: ENC, form_code: "laporan_operasi", definition_version: 1, data: {}, score: null, score_band: null, author_id: ME, amends_id: null, finalized_at: "2026-12-06T03:00:00Z", created_at: "2026-12-06T03:00:00Z", updated_at: "2026-12-06T03:00:00Z" },
            { id: "d2", encounter_id: ENC, form_code: "laporan_operasi", definition_version: 1, data: {}, score: null, score_band: null, author_id: ME, amends_id: null, finalized_at: null, created_at: "2026-12-06T03:00:00Z", updated_at: "2026-12-06T03:00:00Z" },
          ],
        }),
      [`POST /api/v1/ok/bookings/${BK}/report`]: () => json(201, {}),
    });
    renderAt("/ok");
    fireEvent.click(await screen.findByRole("button", { name: "Buka" }));
    const select = (await screen.findByLabelText("Form Laporan Operasi")) as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBe(2));
    fireEvent.change(select, { target: { value: "d1" } });
    fireEvent.change(screen.getByLabelText("ICD-9-CM tindakan utama"), { target: { value: "47.09" } });
    fireEvent.change(screen.getByLabelText("Perdarahan (mL)"), { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan laporan" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/report"))).toBe(true));
    expect(await calls.find((c) => c.url.endsWith("/report"))?.json()).toEqual({
      procedure_icd9: "47.09",
      wound_class: "bersih",
      blood_loss_ml: 150,
      specimen_pa: false,
      complications: null,
      report_dossier_id: "d1",
    });
  });

  it("modul OK tersembunyi tanpa izin OK", async () => {
    server(["patient.read"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Rekam Medis Elektronik")).toBeTruthy();
    expect(screen.queryByText("Kamar Operasi (OK)")).toBeNull();
  });
});
