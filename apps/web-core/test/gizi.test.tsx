import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const ME = "00000000-0000-0000-0000-0000000000d1";
const ENC = "00000000-0000-0000-0000-0000000000e1";
const PAT = "00000000-0000-0000-0000-0000000000a1";
const ORDER = "00000000-0000-0000-0000-0000000000b1";
const MEAL_ID = "00000000-0000-0000-0000-0000000000c1";
const ROW = {
  diet_order_id: ORDER,
  encounter_id: ENC,
  patient_name: "Pasien Gizi",
  mrn: "00000001",
  diet_code: "dm",
  texture: "lunak",
  energy_kcal: 1700,
  protein_g: null,
  notes: "alergi telur",
  risk: "tinggi",
  distribution_id: null,
  outcome: null,
  skip_reason: null,
  intake: null,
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

const post = async (calls: Request[], suffix: string) => {
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(suffix))).toBe(true));
  return calls.find((c) => c.method === "POST" && c.url.endsWith(suffix))?.json();
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Gizi", () => {
  it("menu harian: rekap porsi, antar makanan, lalu catat asupan; galat server tampil", async () => {
    let delivered = false;
    const calls = server(["nutrition.meal.distribute"], {
      "GET /api/v1/nutrition/meal-plan": () =>
        json(200, {
          service_date: "2026-12-06",
          meal_time: "pagi",
          rows: [delivered ? { ...ROW, distribution_id: MEAL_ID, outcome: "diantar" } : ROW],
          portions: [{ diet_code: "dm", texture: "lunak", portions: 1 }],
        }),
      "POST /api/v1/nutrition/meal-distributions": () => ((delivered = true), json(201, {})),
      [`POST /api/v1/nutrition/meal-distributions/${MEAL_ID}/intake`]: () =>
        json(409, { error: { code: "INTAKE_ALREADY_RECORDED", message: "Asupan sudah dicatat." } }),
    });
    renderAt("/gizi");
    expect(await screen.findByText("Pasien Gizi")).toBeTruthy();
    expect(screen.getByText("Diet DM · Lunak/tim: 1 porsi")).toBeTruthy();
    expect(screen.getByText("Risiko tinggi")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Antar" }));
    const body = await post(calls, "/meal-distributions");
    expect(body).toMatchObject({ diet_order_id: ORDER, meal_time: "pagi", outcome: "diantar", skip_reason: null });
    expect(body.service_date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    fireEvent.change(await screen.findByLabelText("Asupan 00000001"), { target: { value: "sebagian" } });
    fireEvent.click(screen.getByRole("button", { name: "Catat" }));
    expect(await post(calls, "/intake")).toEqual({ intake: "sebagian" });
    expect(await screen.findByText("INTAKE_ALREADY_RECORDED")).toBeTruthy();
  });

  it("skrining & order diet: kirim skrining dan order diet untuk kunjungan rawat inap", async () => {
    const calls = server(["nutrition.screening.write", "nutrition.diet_order.write"], {
      "GET /api/v1/nutrition/meal-plan": () => json(200, { service_date: "2026-12-06", meal_time: "pagi", rows: [], portions: [] }),
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: PAT, mrn: "00000001", full_name: "Pasien Gizi" }] }),
      [`GET /api/v1/patients/${PAT}/encounters`]: () =>
        json(200, {
          encounters: [{ id: ENC, patient_id: PAT, encounter_class: "IMP", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null }],
        }),
      [`GET /api/v1/encounters/${ENC}/nutrition`]: () =>
        json(200, {
          screenings: [
            { id: "s1", encounter_id: ENC, supersedes_id: null, method: "mst", score: 3, risk: "tinggi", weight_kg: "50.00", height_cm: "160.0", bmi: "19.5", needs_full_assessment: true, assessed_at: "2026-12-06T01:00:00Z", assessed_by_name: "Ahli Gizi" },
          ],
          diet_orders: [],
        }),
      "POST /api/v1/nutrition/screenings": () => json(201, {}),
      "POST /api/v1/nutrition/diet-orders": () => json(201, {}),
    });
    renderAt("/gizi");
    fireEvent.click((await screen.findAllByRole("button", { name: "Skrining & Order Diet" }))[0] as HTMLElement);
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000001" } });
    fireEvent.click(screen.getByRole("button", { name: "Cari kunjungan" }));
    fireEvent.change(await screen.findByLabelText("Kunjungan"), { target: { value: ENC } });
    expect(await screen.findByText("Pasien berisiko malnutrisi", { exact: false })).toBeTruthy();
    expect(screen.getByText("50.00 kg / 160.0 cm / IMT 19.5")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Skor skrining"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Berat badan (kg)"), { target: { value: "52.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan skrining" }));
    expect(await post(calls, "/screenings")).toEqual({ encounter_id: ENC, method: "mst", score: 2, weight_kg: 52.5, height_cm: null });

    fireEvent.change(screen.getByLabelText("Jenis diet"), { target: { value: "dm" } });
    fireEvent.change(screen.getByLabelText("Energi (kkal)"), { target: { value: "1700" } });
    fireEvent.change(screen.getByLabelText("Catatan diet"), { target: { value: " alergi telur " } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan order" }));
    expect(await post(calls, "/diet-orders")).toEqual({ encounter_id: ENC, diet_code: "dm", texture: "biasa", energy_kcal: 1700, protein_g: null, notes: "alergi telur" });
  });

  it("modul Gizi tersembunyi tanpa izin gizi", async () => {
    server(["pharmacy.rx.review"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Farmasi & Inventori")).toBeTruthy();
    expect(screen.queryByText("Gizi Klinik")).toBeNull();
  });
});
