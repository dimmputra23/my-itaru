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
const RX = "00000000-0000-0000-0000-0000000000c1";
const ITEM = {
  id: "00000000-0000-0000-0000-0000000000b1",
  code: "MET500",
  name: "Metformin",
  generic_name: null,
  dosage_form: "tablet",
  strength: "500 mg",
  uom: "tablet",
  kind: "obat",
  kfa_code: null,
  is_fornas: true,
  controlled_class: "none",
  is_lasa: true,
  is_high_alert: false,
  min_stock: 0,
  max_stock: 0,
  is_active: true,
};
const RX_VIEW = {
  id: RX,
  encounter_id: ENC,
  patient_id: PAT,
  prescriber_id: "00000000-0000-0000-0000-0000000000d9",
  prescriber_name: "dr. Penulis",
  setting: "ralan",
  status: "reviewed",
  safety_acknowledged: true,
  reviewed_by: ME,
  reviewed_at: "2026-12-06T02:00:00Z",
  review_note: null,
  dispensed_by: null,
  dispensed_at: null,
  dispensed_location: null,
  created_at: "2026-12-06T01:00:00Z",
  items: [
    { id: "i1", item_id: ITEM.id, code: ITEM.code, name: ITEM.name, strength: ITEM.strength, dosage_form: ITEM.dosage_form, uom: "tablet", controlled_class: "none", is_lasa: true, is_high_alert: false, quantity: 10, signa: "2 x 1 tablet", instructions: null, dispensed_qty: null },
  ],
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

describe("e-resep & farmasi", () => {
  it("dokter wajib menjalankan dan mengonfirmasi Clinical Safety Check sebelum mengirim resep", async () => {
    const calls = server(["patient.read", "rx.write"], {
      [`GET /api/v1/encounters/${ENC}`]: () =>
        json(200, { id: ENC, patient_id: PAT, encounter_class: "AMB", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null }),
      [`GET /api/v1/patients/${PAT}`]: () =>
        json(200, { id: PAT, mrn: "00000001", full_name: "Pasien Uji", birth_date: "1990-01-01", sex: "female", nik_masked: null, phone: null, address_line: null, region_code: null, is_active: true, created_at: "2026-12-06T00:00:00Z" }),
      [`GET /api/v1/encounters/${ENC}/prescriptions`]: () => json(200, { items: [] }),
      "GET /api/v1/pharmacy/items": () => json(200, { items: [ITEM] }),
      "POST /api/v1/pharmacy/safety-check": () => json(200, { warnings: [{ item_id: ITEM.id, code: ITEM.code, name: ITEM.name, kind: "lasa" }] }),
      [`POST /api/v1/encounters/${ENC}/prescriptions`]: () => json(201, { ...RX_VIEW, status: "submitted" }),
    });
    renderAt(`/rme/${ENC}?tab=E-Resep`);
    fireEvent.change(await screen.findByLabelText("Cari obat"), { target: { value: "metf" } });
    fireEvent.click(screen.getByRole("button", { name: "Cari" }));
    fireEvent.click(await screen.findByRole("button", { name: "Tambah" }));
    fireEvent.change(screen.getByLabelText("Jumlah (tablet)"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Signa"), { target: { value: "2 x 1 tablet" } });

    const send = screen.getByRole("button", { name: "Kirim resep" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Cek keamanan" }));
    expect(await screen.findByText(/Metformin: LASA/)).toBeTruthy();
    expect(send.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/sudah meninjau peringatan/));
    expect(send.disabled).toBe(false);
    fireEvent.click(send);

    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(`/encounters/${ENC}/prescriptions`))).toBe(true));
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith(`/encounters/${ENC}/prescriptions`));
    expect(await post?.json()).toEqual({
      safety_acknowledged: true,
      items: [{ item_id: ITEM.id, quantity: 10, signa: "2 x 1 tablet", instructions: null }],
    });
  });

  it("apoteker melihat antrean dan galat verifikasi ganda dari server tampil apa adanya", async () => {
    server(["pharmacy.rx.review", "pharmacy.label.print"], {
      "GET /api/v1/pharmacy/prescriptions": () =>
        json(200, {
          items: [
            { id: RX, encounter_id: ENC, patient_name: "Pasien Uji", mrn: "00000001", prescriber_name: "dr. Penulis", setting: "ralan", status: "reviewed", item_count: 1, high_risk: true, reviewed_by: ME, created_at: "2026-12-06T01:00:00Z" },
          ],
        }),
      [`GET /api/v1/pharmacy/prescriptions/${RX}`]: () => json(200, RX_VIEW),
      [`POST /api/v1/pharmacy/prescriptions/${RX}/dispense`]: () =>
        json(409, { error: { code: "DOUBLE_VERIFICATION_REQUIRED", message: "Resep narkotika/psikotropika/LASA wajib diserahkan apoteker selain penelaah." } }),
    });
    renderAt("/farmasi");
    expect(await screen.findByText("Pasien Uji")).toBeTruthy();
    expect(screen.getByText("Verifikasi ganda")).toBeTruthy();
    expect(screen.queryByText("Defecta")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Buka" }));
    expect(await screen.findByText(/Anda penelaah resep ini/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Serahkan (FEFO)" }));
    expect(await screen.findByText("DOUBLE_VERIFICATION_REQUIRED")).toBeTruthy();
  });

  it("modul farmasi tersembunyi untuk staf tanpa izin farmasi", async () => {
    server(["patient.read", "rx.write"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Rekam Medis Elektronik")).toBeTruthy();
    expect(screen.queryByText("Farmasi & Inventori")).toBeNull();
  });
});
