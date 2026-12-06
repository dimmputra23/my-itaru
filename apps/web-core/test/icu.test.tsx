import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const ME = "00000000-0000-0000-0000-0000000000d1";
const ADM = "00000000-0000-0000-0000-0000000000f1";
const ENC = "00000000-0000-0000-0000-0000000000e1";
const PAT = "00000000-0000-0000-0000-0000000000a1";
const ADMISSION = {
  id: ADM,
  encounter_id: ENC,
  patient_id: PAT,
  patient_name: "Pasien ICU",
  mrn: "00000001",
  bed_code: "ICU-01",
  source: "igd",
  status: "active",
  admitted_at: "2026-12-06T01:00:00Z",
  admitted_by_name: "Ns. Uji",
  discharged_at: null,
  disposition: null,
  last_vital_at: null,
  ventilator_mode: "simv",
  last_ventilator_at: "2026-12-06T02:00:00Z",
};
const SUMMARY = {
  day: "2026-12-06",
  window_start: "2026-12-06T00:00:00Z",
  window_end: "2026-12-07T00:00:00Z",
  intake_ml: 600,
  output_ml: 500,
  balance_ml: 100,
  shifts: [
    { shift: "pagi", intake_ml: 500, output_ml: 0, balance_ml: 500 },
    { shift: "siang", intake_ml: 0, output_ml: 200, balance_ml: -200 },
    { shift: "malam", intake_ml: 100, output_ml: 300, balance_ml: -200 },
  ],
  routes: [],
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

describe("ICU", () => {
  it("perawat mencatat vital dengan waktu berzona dan galat server tampil apa adanya", async () => {
    let vitalPosts = 0;
    const calls = server(["patient.read", "vitals.write", "fluid_balance.write", "icu.admission.manage"], {
      "GET /api/v1/icu/admissions": () => json(200, { items: [ADMISSION] }),
      [`GET /api/v1/icu/admissions/${ADM}`]: () => json(200, ADMISSION),
      [`GET /api/v1/icu/admissions/${ADM}/vitals`]: () => json(200, { items: [] }),
      [`GET /api/v1/icu/admissions/${ADM}/ventilator`]: () => json(200, { items: [] }),
      [`GET /api/v1/icu/admissions/${ADM}/fluids`]: () => json(200, { items: [] }),
      [`GET /api/v1/icu/admissions/${ADM}/fluid-balance`]: () => json(200, SUMMARY),
      [`POST /api/v1/icu/admissions/${ADM}/vitals`]: () =>
        ++vitalPosts === 1
          ? json(201, { id: "v1", observed_at: "2026-12-06T03:00:00Z", recorded_by_name: "Ns. Uji", supersedes_id: null, created_at: "2026-12-06T03:00:00Z", heart_rate: 88, systolic: 120, diastolic: 80, resp_rate: null, temperature: null, spo2: null, gcs_e: null, gcs_v: null, gcs_m: null, cvp: null, pain_score: null, map: 93, gcs_total: null })
          : json(422, { error: { code: "TIME_BEFORE_ADMISSION", message: "Waktu observasi sebelum admisi ICU." } }),
    });
    renderAt("/icu");
    expect(await screen.findByText("Pasien ICU")).toBeTruthy();
    expect(screen.getByText("SIMV")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buka" }));
    expect(await screen.findByText("+100 mL", { exact: false }).catch(() => screen.findByText("100 mL"))).toBeTruthy();
    // Ventilator tanpa izin: form tidak ada.
    expect(screen.queryByLabelText("Mode ventilasi")).toBeNull();

    fireEvent.change(screen.getByLabelText("HR (x/mnt)"), { target: { value: "88" } });
    fireEvent.change(screen.getByLabelText("TD sistolik"), { target: { value: "120" } });
    fireEvent.change(screen.getByLabelText("TD diastolik"), { target: { value: "80" } });
    const vitalCard = screen.getByText("Flowsheet Tanda Vital (24 jam)").closest("section, div") as HTMLElement;
    fireEvent.click(screen.getAllByRole("button", { name: "Simpan" })[0] as HTMLElement);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/vitals"))).toBe(true));
    const body = await calls.find((c) => c.method === "POST" && c.url.endsWith("/vitals"))?.json();
    expect(body).toMatchObject({ heart_rate: 88, systolic: 120, diastolic: 80, spo2: null, temperature: null });
    expect(body.observed_at).toMatch(/Z$/);
    expect(vitalCard).toBeTruthy();

    fireEvent.change(screen.getByLabelText("SpO2 (%)"), { target: { value: "95" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Simpan" })[0] as HTMLElement);
    expect(await screen.findByText("TIME_BEFORE_ADMISSION")).toBeTruthy();
  });

  it("admisi: cari No. RM, pilih kunjungan rawat inap aktif, kirim bed dan asal", async () => {
    const calls = server(["icu.admission.manage", "patient.read"], {
      "GET /api/v1/icu/admissions": () => json(200, { items: [] }),
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: PAT, mrn: "00000001", full_name: "Pasien ICU" }] }),
      [`GET /api/v1/patients/${PAT}/encounters`]: () =>
        json(200, {
          encounters: [
            { id: ENC, patient_id: PAT, encounter_class: "IMP", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null },
            { id: "x", patient_id: PAT, encounter_class: "AMB", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-05T00:00:00Z", ended_at: null },
          ],
        }),
      "POST /api/v1/icu/admissions": () => json(201, ADMISSION),
    });
    renderAt("/icu");
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000001" } });
    fireEvent.click(screen.getByRole("button", { name: "Cari kunjungan" }));
    const select = (await screen.findByLabelText("Kunjungan")) as HTMLSelectElement;
    expect(select.options.length).toBe(2);
    fireEvent.change(select, { target: { value: ENC } });
    fireEvent.change(screen.getByLabelText("Bed"), { target: { value: "ICU-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Admisi" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/icu/admissions"))).toBe(true));
    const body = await calls.find((c) => c.method === "POST" && c.url.endsWith("/icu/admissions"))?.json();
    expect(body).toMatchObject({ encounter_id: ENC, bed_code: "ICU-01", source: "igd" });
  });

  it("modul ICU tersembunyi tanpa izin ICU/perawatan", async () => {
    server(["pharmacy.rx.review"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Farmasi & Inventori")).toBeTruthy();
    expect(screen.queryByText("Intensive Care (ICU)")).toBeNull();
  });
});
