import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const ME = "00000000-0000-0000-0000-0000000000d1";
const SET = "00000000-0000-0000-0000-0000000000a1";
const CYC = "00000000-0000-0000-0000-0000000000c1";
const DIST = "00000000-0000-0000-0000-0000000000b1";
const BOOKING = "00000000-0000-0000-0000-0000000000e1";
const SET_ROW = { id: SET, code: "LAP-01", name: "Set Laparotomi", category: "bedah_umum", instrument_count: 42, is_active: true, current_cycle_id: null, current_status: null };
const CYCLE_ROW = {
  id: CYC,
  instrument_set_id: SET,
  set_code: "LAP-01",
  set_name: "Set Laparotomi",
  method: "uap",
  sterilizer_code: "autoklaf_1",
  load_no: 7,
  status: "sterilizing",
  packed_at: "2026-12-06T01:00:00Z",
  packed_by_name: "Petugas CSSD",
  started_at: "2026-12-06T01:10:00Z",
  finished_at: null,
  chemical_pass: null,
  biological_pass: null,
  expires_at: null,
  is_expired: false,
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

describe("CSSD", () => {
  it("kemas set dan catat indikator; galat server tampil", async () => {
    const calls = server(["cssd.cycle.write"], {
      "GET /api/v1/cssd/sets": () => json(200, [SET_ROW]),
      "GET /api/v1/cssd/cycles": () => json(200, [CYCLE_ROW]),
      "POST /api/v1/cssd/cycles": () => json(409, { error: { code: "INSTRUMENT_SET_IN_CYCLE", message: "Set masih dalam siklus." } }),
      [`POST /api/v1/cssd/cycles/${CYC}/finish`]: () => json(200, {}),
    });
    renderAt("/cssd");
    expect(await screen.findByText("Disterilkan")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Set instrumen"), { target: { value: SET } });
    fireEvent.change(screen.getByLabelText("Kode sterilisator"), { target: { value: "autoklaf_1" } });
    fireEvent.change(screen.getByLabelText("No. load"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Kemas" }));
    expect(await post(calls, "/cssd/cycles")).toEqual({ instrument_set_id: SET, method: "uap", sterilizer_code: "autoklaf_1", load_no: 7 });
    expect(await screen.findByText("INSTRUMENT_SET_IN_CYCLE")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Indikator kimia LAP-01"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Masa simpan (hari) LAP-01"), { target: { value: "14" } });
    fireEvent.click(screen.getByRole("button", { name: "Selesai" }));
    expect(await post(calls, "/finish")).toEqual({ chemical_pass: true, biological_pass: null, shelf_life_days: 14 });
  });

  it("distribusi ke booking OK lalu terima kembali", async () => {
    const calls = server(["cssd.distribution.write"], {
      "GET /api/v1/cssd/sets": () => json(200, []),
      "GET /api/v1/cssd/cycles": () =>
        json(200, [{ ...CYCLE_ROW, status: "sterile", finished_at: "2026-12-06T02:00:00Z", chemical_pass: true, expires_at: "2027-01-05T02:00:00Z" }]),
      "GET /api/v1/cssd/distributions": () =>
        json(200, [
          {
            id: DIST,
            cycle_id: CYC,
            set_code: "LAP-02",
            set_name: "Set Sectio",
            destination_unit: "ok_1",
            surgery_booking_id: BOOKING,
            booking_scheduled_start: "2026-12-07T01:00:00Z",
            distributed_at: "2026-12-06T03:00:00Z",
            distributed_by_name: "Petugas CSSD",
            returned_at: null,
          },
        ]),
      "POST /api/v1/cssd/distributions": () => json(201, {}),
      [`POST /api/v1/cssd/distributions/${DIST}/return`]: () => json(200, {}),
    });
    renderAt("/cssd?tab=Distribusi");
    expect(await screen.findByText("Set Sectio")).toBeTruthy();
    fireEvent.change(await screen.findByLabelText("Kemasan steril"), { target: { value: CYC } });
    const send = screen.getByRole("button", { name: "Distribusikan" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("ID booking OK"), { target: { value: BOOKING } });
    fireEvent.click(send);
    expect(await post(calls, "/cssd/distributions")).toEqual({ cycle_id: CYC, destination_unit: null, surgery_booking_id: BOOKING });
    fireEvent.click(screen.getByRole("button", { name: "Terima kembali" }));
    expect(await post(calls, "/return")).toEqual({});
  });

  it("modul CSSD tersembunyi tanpa izin CSSD", async () => {
    server(["pharmacy.rx.review"], {});
    renderAt("/dashboard");
    expect(await screen.findByText("Farmasi & Inventori")).toBeTruthy();
    expect(screen.queryByText("CSSD (Sterilisasi)")).toBeNull();
  });
});
