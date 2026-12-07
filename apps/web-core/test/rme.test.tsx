import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const ME = "00000000-0000-0000-0000-0000000000d1";
const ENC = "00000000-0000-0000-0000-0000000000e1";
const PAT = "00000000-0000-0000-0000-0000000000a1";
const NOTE = {
  id: "00000000-0000-0000-0000-0000000000f1",
  encounter_id: ENC,
  author_id: ME,
  subjective: "Keluhan uji",
  objective: null,
  assessment: null,
  plan: null,
  amends_id: null,
  locked_at: null,
  created_at: "2026-12-06T01:00:00Z",
  updated_at: "2026-12-06T01:00:00Z",
};

function routes(calls: string[]) {
  return vi.fn(async (req: Request) => {
    const { pathname } = new URL(req.url);
    calls.push(`${req.method} ${pathname}`);
    if (pathname === "/auth/me")
      return json(200, { user: { id: ME, username: "dr", full_name: "dr. Uji", role: "dokter" }, permissions: ["patient.read", "rme.soap.write"] });
    if (pathname === `/api/v1/encounters/${ENC}`)
      return json(200, { id: ENC, patient_id: PAT, encounter_class: "AMB", status: "in-progress", clinic_id: null, practitioner_id: null, payer_type: "umum", started_at: "2026-12-06T00:00:00Z", ended_at: null });
    if (pathname === `/api/v1/patients/${PAT}`)
      return json(200, { id: PAT, mrn: "00000001", full_name: "Pasien Uji", birth_date: "1990-01-01", sex: "female", nik_masked: null, phone: null, address_line: null, region_code: null, is_active: true, created_at: "2026-12-06T00:00:00Z" });
    if (pathname === `/api/v1/patients/${PAT}/allergies`)
      return json(200, [{ id: "al1", patient_id: PAT, allergen_kind: "obat", item_id: null, item_name: null, allergen: "Amoksisilin", reaction: "Ruam", severity: "berat", status: "active", recorded_by_name: "dr. Uji", recorded_at: "2026-12-06T00:00:00Z", inactivated_at: null }]);
    if (pathname === `/api/v1/encounters/${ENC}/soap`) return json(200, { soap_notes: [NOTE] });
    if (pathname === `/api/v1/soap-notes/${NOTE.id}/lock`) return json(200, { ...NOTE, locked_at: "2026-12-06T02:00:00Z" });
    return json(404, { error: { code: "NOT_FOUND", message: "tidak ada" } });
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("RME", () => {
  it("menampilkan header pasien dan draf SOAP milik sendiri bisa dikunci", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", routes(calls));
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={[`/rme/${ENC}`]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>,
    );
    expect(await screen.findByText("Pasien Uji")).toBeTruthy();
    expect(await screen.findByText("Keluhan uji")).toBeTruthy();
    expect(screen.getByRole("alert", { name: "Alergi pasien" }).textContent).toContain("Amoksisilin · Obat · Berat — Ruam");
    fireEvent.click(screen.getByRole("button", { name: "Kunci" }));
    await screen.findByText("Keluhan uji");
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toContain(`POST /api/v1/soap-notes/${NOTE.id}/lock`);
  });

  it("gagal muat alergi tampil sebagai peringatan, bukan 'tanpa alergi'", async () => {
    const base = routes([]);
    vi.stubGlobal("fetch", async (req: Request) =>
      new URL(req.url).pathname.endsWith("/allergies") ? json(500, { error: { code: "X", message: "x" } }) : base(req),
    );
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={[`/rme/${ENC}`]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>,
    );
    expect(await screen.findByText(/Data alergi gagal dimuat/)).toBeTruthy();
    expect(screen.queryByText(/belum ada yang tercatat/)).toBeNull();
  });
});
