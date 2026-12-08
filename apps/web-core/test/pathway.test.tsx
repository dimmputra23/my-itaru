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

const ENC = "00000000-0000-0000-0000-0000000000e1";
const PAT = "00000000-0000-0000-0000-0000000000a1";
const TPL = { id: "t1", code: "CP-PNEU", name: "Pneumonia dewasa", icd10_code: null, los_days: 2, is_active: true, step_count: 2, created_at: "2026-12-07T00:00:00Z" };
const STEPS = [
  { id: "s1", day_no: 1, seq: 1, category: "asesmen", activity: "Asesmen awal" },
  { id: "s2", day_no: 1, seq: 2, category: "laboratorium", activity: "Darah lengkap" },
];
const REC = { id: "r1", step_id: "s1", outcome: "achieved", variance_kind: null, reason: null, recorded_at: "2026-12-07T01:00:00Z", recorded_by_name: "Ners Uji" };
const rme = (status: string) => ({
  [`GET /api/v1/encounters/${ENC}`]: () =>
    json(200, { id: ENC, patient_id: PAT, encounter_class: "IMP", status, clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null }),
  [`GET /api/v1/patients/${PAT}`]: () =>
    json(200, { id: PAT, mrn: "00000001", full_name: "Pasien Uji", birth_date: "1990-01-01", sex: "female", nik_masked: null, phone: null, address_line: null, region_code: null, is_active: true, created_at: "2026-12-06T00:00:00Z" }),
});

describe("Clinical Pathway", () => {
  it("membuat templat dengan langkah berurutan", async () => {
    let posted: { code: string; steps: unknown[] } | null = null;
    server(["pathway.template.manage"], {
      "GET /api/v1/pathways/templates": () => json(200, [TPL]),
      "POST /api/v1/pathways/templates": async (req) => {
        posted = await req.json();
        return json(201, { template: TPL, steps: STEPS });
      },
    });
    renderAt("/pathway");
    expect(await screen.findByText("CP-PNEU")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Kode templat"), { target: { value: "cp-baru" } });
    fireEvent.change(screen.getByLabelText("Nama templat"), { target: { value: "Templat baru" } });
    fireEvent.change(screen.getByLabelText("Aktivitas langkah 1"), { target: { value: "Asesmen" } });
    fireEvent.click(screen.getByRole("button", { name: "Tambah langkah" }));
    fireEvent.change(screen.getByLabelText("Aktivitas langkah 2"), { target: { value: "Edukasi" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan templat" }));
    await waitFor(() => expect(posted).not.toBeNull());
    expect(posted!.code).toBe("CP-BARU");
    expect(posted!.steps).toEqual([
      { day_no: 1, category: "asesmen", activity: "Asesmen" },
      { day_no: 1, category: "asesmen", activity: "Edukasi" },
    ]);
  });

  it("mencatat varians langkah di RME dengan alasan wajib", async () => {
    let posted: unknown = null;
    server(["patient.read", "rme.cppt.write"], {
      ...rme("in-progress"),
      [`GET /api/v1/encounters/${ENC}/pathway`]: () => json(200, { template: TPL, steps: STEPS, records: [REC] }),
      [`POST /api/v1/encounters/${ENC}/pathway/records`]: async (req) => {
        posted = await req.json();
        return json(201, { template: TPL, steps: STEPS, records: [REC] });
      },
    });
    renderAt(`/rme/${ENC}?tab=Clinical Pathway`);
    expect(await screen.findByText(/1\/2 langkah dicatat/)).toBeTruthy();
    expect(screen.getAllByText("Tercapai")).toHaveLength(2); // badge s1 + tombol s2
    fireEvent.click(screen.getByRole("button", { name: "Varians" }));
    const save = screen.getByRole("button", { name: "Simpan varians" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Jenis varians"), { target: { value: "sistem" } });
    fireEvent.change(screen.getByLabelText("Alasan varians"), { target: { value: "Reagen habis" } });
    fireEvent.click(save);
    await waitFor(() => expect(posted).toEqual({ step_id: "s2", outcome: "variance", variance_kind: "sistem", reason: "Reagen habis" }));
  });

  it("kunjungan selesai tidak menampilkan tombol catat", async () => {
    server(["patient.read", "rme.cppt.write"], {
      ...rme("finished"),
      [`GET /api/v1/encounters/${ENC}/pathway`]: () => json(200, { template: TPL, steps: STEPS, records: [] }),
    });
    renderAt(`/rme/${ENC}?tab=Clinical Pathway`);
    expect(await screen.findByText("Asesmen awal", { exact: false })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Varians" })).toBeNull();
  });
});
