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
const SID = "00000000-0000-0000-0000-0000000000c1";
type Routes = Record<string, (req: Request) => Response | Promise<Response>>;

function server(permissions: string[], routes: Routes) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: { id: ME, username: "u", full_name: "dr. Uji", role: "x" }, permissions });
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

const SESSION = {
  id: SID,
  encounter_id: ENC,
  patient_id: PAT,
  patient_name: "Pasien Tele",
  mrn: "00000003",
  doctor_id: ME,
  doctor_name: "dr. Uji",
  scheduled_at: "2026-12-07T02:00:00Z",
  chief_complaint: "Kontrol hipertensi",
  status: "in_progress",
  started_at: "2026-12-07T02:01:00Z",
  ended_at: null,
  cancel_reason: null,
  notes_count: 0,
};
const ENCOUNTERS = {
  encounters: [{ id: ENC, patient_id: PAT, encounter_class: "AMB", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-07T00:00:00Z", ended_at: null }],
};

describe("Telemedicine", () => {
  it("detail sesi berlangsung: video 503 tampil, simpan catatan SOAP, selesaikan", async () => {
    const calls = server(["rme.soap.write"], {
      "GET /api/v1/telemedicine/sessions": () => json(200, [SESSION]),
      [`GET /api/v1/telemedicine/sessions/${SID}`]: () => json(200, { session: SESSION, notes: [], prescriptions: [] }),
      [`POST /api/v1/telemedicine/sessions/${SID}/video`]: () =>
        json(503, { error: { code: "NOT_CONFIGURED", message: "Server video telemedicine belum dikonfigurasi." } }),
      [`POST /api/v1/telemedicine/sessions/${SID}/notes`]: () => json(201, {}),
      [`POST /api/v1/telemedicine/sessions/${SID}/complete`]: () => json(200, { ...SESSION, status: "completed" }),
    });
    renderAt("/telemedicine");
    expect(await screen.findByText("Pasien Tele")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buka" }));
    fireEvent.click(await screen.findByRole("button", { name: "Buka ruang video" }));
    expect(await screen.findByText("NOT_CONFIGURED")).toBeTruthy();
    expect(screen.queryByText("Kirim resep")).toBeNull();

    fireEvent.change(screen.getByLabelText("Asesmen (A)"), { target: { value: "Hipertensi terkontrol" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan catatan" }));
    expect(await post(calls, "/notes")).toEqual({ subjective: null, objective: null, assessment: "Hipertensi terkontrol", plan: null });
    fireEvent.click(screen.getByRole("button", { name: "Selesaikan sesi" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/complete"))).toBe(true));
  });

  it("jadwalkan sesi: cari No. RM, pilih kunjungan, kirim jadwal", async () => {
    const calls = server(["rme.soap.write"], {
      "GET /api/v1/telemedicine/sessions": () => json(200, []),
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: PAT, mrn: "00000003", full_name: "Pasien Tele" }] }),
      [`GET /api/v1/patients/${PAT}/encounters`]: () => json(200, ENCOUNTERS),
      "POST /api/v1/telemedicine/sessions": () => json(201, SESSION),
    });
    renderAt("/telemedicine");
    fireEvent.click((await screen.findAllByRole("button", { name: "Jadwalkan Sesi" }))[0] as HTMLElement);
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000003" } });
    fireEvent.click(screen.getByRole("button", { name: "Cari kunjungan" }));
    fireEvent.change(await screen.findByLabelText("Kunjungan"), { target: { value: ENC } });
    fireEvent.change(screen.getByLabelText("Jadwal sesi"), { target: { value: "2026-12-07T09:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Jadwalkan sesi" }));
    const body = await post(calls, "/telemedicine/sessions");
    expect(body.encounter_id).toBe(ENC);
    expect(body.chief_complaint).toBeNull();
    expect(new Date(body.scheduled_at).getTime()).toBe(new Date("2026-12-07T09:00").getTime());
    expect(await screen.findByText(/Sesi terjadwal/)).toBeTruthy();
  });

  it("menu Telemedicine tersembunyi tanpa izin dokter", async () => {
    server(["pharmacy.rx.review"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Farmasi & Inventori")).toBeTruthy();
    expect(screen.queryByText("Telemedicine")).toBeNull();
  });
});
