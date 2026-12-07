import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/lib/auth";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const CID = "00000000-0000-0000-0000-0000000000c2";
const FID = "00000000-0000-0000-0000-0000000000f2";
type Routes = Record<string, (req: Request) => Response | Promise<Response>>;

function server(permissions: string[], routes: Routes) {
  const calls: Request[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (req: Request) => {
      calls.push(req.clone());
      const url = new URL(req.url);
      if (url.pathname === "/auth/me") return json(200, { user: { id: "u1", username: "u", full_name: "Petugas Humas", role: "x" }, permissions });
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

const COMPLAINT = {
  id: CID,
  patient_id: null,
  patient_name: null,
  mrn: null,
  encounter_id: null,
  channel: "kotak_saran",
  category: "fasilitas",
  severity: "tinggi",
  description: "Toilet rusak",
  status: "in_progress",
  received_at: "2026-12-07T02:00:00Z",
  received_by_name: "Petugas Humas",
  handled_by_name: "Petugas Humas",
  resolution: null,
  resolved_at: null,
  closed_at: null,
};
const FOLLOWUP = {
  id: FID,
  patient_id: null,
  patient_name: null,
  mrn: null,
  complaint_id: CID,
  encounter_id: null,
  purpose: "keluhan",
  method: "telepon",
  due_date: "2026-12-09",
  status: "planned",
  outcome: null,
  notes: null,
  created_by_name: "Petugas Humas",
  completed_at: null,
};

describe("CRM", () => {
  it("menampilkan keluhan anonim, menyelesaikan, dan mencatat keluhan baru", async () => {
    const calls = server(["crm.manage"], {
      "GET /api/v1/crm/complaints": () => json(200, [COMPLAINT]),
      [`GET /api/v1/crm/complaints/${CID}`]: () => json(200, { complaint: COMPLAINT, followups: [FOLLOWUP] }),
      [`POST /api/v1/crm/complaints/${CID}/resolve`]: () => json(200, { ...COMPLAINT, status: "resolved", resolution: "Diperbaiki" }),
      "POST /api/v1/crm/complaints": () => json(201, COMPLAINT),
    });
    renderAt("/crm");
    expect(await screen.findByText("Anonim / pengunjung")).toBeTruthy();
    fireEvent.click(screen.getByText("Buka"));
    fireEvent.change(await screen.findByLabelText("Penyelesaian"), { target: { value: "Diperbaiki" } });
    fireEvent.click(screen.getByText("Selesaikan"));
    expect(await posted(calls, `/complaints/${CID}/resolve`)).toEqual({ resolution: "Diperbaiki" });

    fireEvent.change(screen.getByLabelText("Uraian keluhan"), { target: { value: "AC panas" } });
    fireEvent.click(screen.getByText("Simpan keluhan"));
    const body = await posted(calls, "/api/v1/crm/complaints");
    expect(body).toMatchObject({ description: "AC panas", encounter_id: null, channel: "langsung" });
  });

  it("baca saja untuk direksi: ringkasan tampil, tanpa form input", async () => {
    server(["dashboard.executive.read"], {
      "GET /api/v1/crm/summary": () => json(200, { date_from: "2026-11-08", date_to: "2026-12-07", surveys: 4, avg_score: 4.25, nps: 50, complaints_by_status: { open: 2 } }),
      "GET /api/v1/crm/surveys": () => json(200, []),
    });
    renderAt("/crm?tab=Survei%20Kepuasan");
    expect(await screen.findByText("4.25")).toBeTruthy();
    expect(screen.getByText("Baru: 2")).toBeTruthy();
    expect(screen.queryByText("Input Survei Kepuasan")).toBeNull();
  });

  it("menyelesaikan tindak lanjut terjadwal", async () => {
    const calls = server(["crm.manage"], {
      "GET /api/v1/crm/followups": () => json(200, [FOLLOWUP]),
      [`POST /api/v1/crm/followups/${FID}/complete`]: () => json(200, { ...FOLLOWUP, status: "done", outcome: "tercapai" }),
    });
    renderAt("/crm?tab=Tindak%20Lanjut");
    fireEvent.click(await screen.findByRole("button", { name: "Selesai" }));
    expect(await posted(calls, `/followups/${FID}/complete`)).toEqual({ outcome: "tercapai", notes: null });
  });
});
