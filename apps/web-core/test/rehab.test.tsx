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
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(suffix))).toBe(true), { timeout: 5000 }); // runner CI lambat
  return calls.find((c) => c.method === "POST" && c.url.endsWith(suffix))?.json();
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PROG = "00000000-0000-0000-0000-0000000000f1";
const SESS = "00000000-0000-0000-0000-0000000000f2";
const PROGRAM = {
  id: PROG,
  encounter_id: ENC,
  patient_id: PAT,
  patient_name: "Pasien Rehab",
  mrn: "00000002",
  therapy_type: "fisioterapi",
  goals: "Berjalan 10 m dengan walker",
  plan: "TENS, latihan gait",
  planned_sessions: 8,
  sessions_per_week: 2,
  sessions_attended: 1,
  sessions_missed: 0,
  status: "active",
  started_at: "2026-12-06T01:00:00Z",
  ordered_by_name: "dr. SpKFR",
  closed_at: null,
  close_note: null,
};
const SESSION_ROW = { id: SESS, program_id: PROG, encounter_id: ENC, session_no: 1, attended: true, missed_reason: null, duration_min: 45, interventions: "TENS", notes: null, performed_at: "2026-12-06T02:00:00Z", therapist_name: "Fisioterapis" };
const ENCOUNTERS = {
  encounters: [{ id: ENC, patient_id: PAT, encounter_class: "AMB", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null }],
};

describe("Rehabilitasi Medik", () => {
  it("daftar program → detail: catat sesi, evaluasi sesi, galat server tampil", async () => {
    const calls = server(["rehab.session.write"], {
      "GET /api/v1/rehab/programs": () => json(200, [PROGRAM]),
      [`GET /api/v1/rehab/programs/${PROG}`]: () => json(200, { program: PROGRAM, sessions: [SESSION_ROW], evaluations: [] }),
      [`GET /api/v1/patients/${PAT}/encounters`]: () => json(200, ENCOUNTERS),
      [`POST /api/v1/rehab/programs/${PROG}/sessions`]: () =>
        json(409, { error: { code: "REHAB_SESSIONS_EXHAUSTED", message: "Jumlah sesi program sudah terpenuhi." } }),
      [`POST /api/v1/rehab/programs/${PROG}/evaluations`]: () => json(201, {}),
    });
    renderAt("/rehab");
    expect(await screen.findByText("Pasien Rehab")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buka" }));
    expect(await screen.findByText("Belum dievaluasi")).toBeTruthy();
    expect(screen.queryByLabelText("Hasil program")).toBeNull();

    const encSelect = (await screen.findByLabelText("Kunjungan sesi")) as HTMLSelectElement;
    await waitFor(() => expect([...encSelect.options].some((o) => o.value === ENC)).toBe(true)); // opsi kunjungan dimuat async
    fireEvent.change(encSelect, { target: { value: ENC } });
    fireEvent.change(screen.getByLabelText("Intervensi"), { target: { value: "TENS, latihan gait" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan sesi" }));
    expect(await post(calls, "/sessions")).toEqual({ encounter_id: ENC, attended: true, duration_min: 45, interventions: "TENS, latihan gait", notes: null });
    expect(await screen.findByText("REHAB_SESSIONS_EXHAUSTED")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Sesi dievaluasi"), { target: { value: SESS } });
    fireEvent.change(screen.getByLabelText("Skor nyeri"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan evaluasi" }));
    expect(await post(calls, "/evaluations")).toEqual({ session_id: SESS, pain_nrs: 4, progress: "membaik", recommendation: "lanjut", notes: null });
  });

  it("program baru: cari No. RM, pilih kunjungan, buat program", async () => {
    const calls = server(["rehab.program.write"], {
      "GET /api/v1/rehab/programs": () => json(200, []),
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: PAT, mrn: "00000002", full_name: "Pasien Rehab" }] }),
      [`GET /api/v1/patients/${PAT}/encounters`]: () => json(200, ENCOUNTERS),
      [`GET /api/v1/encounters/${ENC}/rehab`]: () => json(200, [PROGRAM]),
      "POST /api/v1/rehab/programs": () => json(201, PROGRAM),
    });
    renderAt("/rehab");
    fireEvent.click((await screen.findAllByRole("button", { name: "Program Baru" }))[0] as HTMLElement);
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000002" } });
    fireEvent.click(screen.getByRole("button", { name: "Cari kunjungan" }));
    fireEvent.change(await screen.findByLabelText("Kunjungan"), { target: { value: ENC } });
    expect(await screen.findByText("Berjalan 10 m dengan walker")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Jenis terapi"), { target: { value: "terapi_okupasi" } });
    fireEvent.change(screen.getByLabelText("Tujuan terapi"), { target: { value: "Mandiri makan" } });
    fireEvent.change(screen.getByLabelText("Jumlah sesi"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Buat program" }));
    expect(await post(calls, "/rehab/programs")).toEqual({ encounter_id: ENC, therapy_type: "terapi_okupasi", goals: "Mandiri makan", plan: null, planned_sessions: 10, sessions_per_week: 2 });
  });

  it("modul Rehab tersembunyi tanpa izin rehab", async () => {
    server(["pharmacy.rx.review"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Farmasi & Inventori")).toBeTruthy();
    expect(screen.queryByText("Rehabilitasi Medik")).toBeNull();
  });
});
