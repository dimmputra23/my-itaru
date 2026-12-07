import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const BID = "00000000-0000-0000-0000-0000000000b3";
const PID = "00000000-0000-0000-0000-0000000000a3";
type Routes = Record<string, (req: Request) => Response | Promise<Response>>;

function server(permissions: string[], routes: Routes) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: { id: "u1", username: "u", full_name: "Petugas Loket", role: "x" }, permissions });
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

const posted = async (calls: Request[], suffix: string) => {
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith(suffix))).toBe(true));
  return calls.find((c) => c.method === "POST" && c.url.endsWith(suffix))?.json();
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BOOKING = {
  id: BID,
  patient_id: PID,
  patient_name: "Budi",
  mrn: "00000042",
  doctor_schedule_id: "s1",
  clinic_id: "c1",
  clinic_name: "Poli Umum",
  doctor_name: "dr. Ani",
  start_time: "08:00:00",
  end_time: "12:00:00",
  appointment_date: "2026-12-07",
  queue_number: 3,
  channel: "telepon",
  payer_type: "bpjs",
  status: "booked",
  encounter_id: null,
  cancel_reason: null,
  has_intake: false,
  booked_at: "2026-12-06T02:00:00Z",
};
const ACCOUNT = {
  id: "acc1",
  patient_id: PID,
  patient_name: "Budi",
  mrn: "00000042",
  status: "active",
  card_token: "tok-abc",
  verified_by_name: "Petugas Loket",
  verified_at: "2026-12-07T01:00:00Z",
  suspended_at: null,
};

describe("Portal Pasien", () => {
  it("antrean booking: check-in manual, pindai kartu, dan isi intake", async () => {
    const calls = server(["patient.register"], {
      "GET /api/v1/portal/appointments": () => json(200, [BOOKING]),
      [`POST /api/v1/portal/appointments/${BID}/check-in`]: () => json(200, { ...BOOKING, status: "checked_in" }),
      [`POST /api/v1/portal/appointments/${BID}/intake`]: () => json(201, {}),
      "POST /api/v1/portal/check-in": () => json(200, { ...BOOKING, status: "checked_in" }),
    });
    renderAt("/portal");
    expect(await screen.findByText("Poli Umum")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Check-in" })[1]!);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/appointments/${BID}/check-in`))).toBe(true));

    fireEvent.change(screen.getByLabelText("Kode kartu pasien"), { target: { value: " tok-abc " } });
    fireEvent.click(screen.getAllByRole("button", { name: "Check-in" })[0]!);
    expect(await posted(calls, "/api/v1/portal/check-in")).toEqual({ card_token: "tok-abc" });
    expect(await screen.findByText(/antrean 3\. Kunjungan dibuat/)).toBeTruthy();

    fireEvent.click(screen.getByText("Isi intake"));
    fireEvent.change(screen.getByLabelText("Keluhan utama"), { target: { value: "Batuk" } });
    fireEvent.change(screen.getByLabelText("Lama keluhan"), { target: { value: "3" } });
    fireEvent.click(screen.getByText("Simpan intake"));
    expect(await posted(calls, `/appointments/${BID}/intake`)).toEqual({ chief_complaint: "Batuk", symptom_days: 3, allergies: null, current_medications: null });
  });

  it("baca saja (dokter): tanpa tombol aksi dan form booking", async () => {
    server(["patient.read"], { "GET /api/v1/portal/appointments": () => json(200, [BOOKING]) });
    renderAt("/portal");
    expect(await screen.findByText("Budi")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Check-in" })).toBeNull();
    expect(screen.queryByText("Booking Baru")).toBeNull();
  });

  it("akun: belum ada → buat; lalu terbitkan ulang kartu", async () => {
    const calls = server(["patient.register"], {
      "POST /api/v1/patients/search": () => json(200, { patients: [{ id: PID, full_name: "Budi", mrn: "00000042" }] }),
      [`GET /api/v1/portal/accounts/by-patient/${PID}`]: () => json(404, { error: { code: "PORTAL_ACCOUNT_NOT_FOUND", message: "x" } }),
      "POST /api/v1/portal/accounts": () => json(201, ACCOUNT),
      "POST /api/v1/portal/accounts/acc1/reissue-card": () => json(200, { ...ACCOUNT, card_token: "tok-new" }),
    });
    renderAt("/portal?tab=Akun%20%26%20Kartu");
    fireEvent.change(await screen.findByLabelText("No. RM pasien"), { target: { value: "00000042" } });
    fireEvent.click(screen.getByText("Cari pasien"));
    fireEvent.click(await screen.findByText("Buat akun (identitas terverifikasi)"));
    expect(await posted(calls, "/api/v1/portal/accounts")).toEqual({ patient_id: PID });
    fireEvent.click(await screen.findByText("Terbitkan ulang kartu"));
    expect(await screen.findByText("tok-new")).toBeTruthy();
  });
});
