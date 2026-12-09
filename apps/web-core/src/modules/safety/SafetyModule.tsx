import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { AlertTriangle, FlaskConical, ShieldAlert, ShieldPlus, Siren, Tags } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import type { Item } from "../pharmacy/shared";
import { ItemPicker } from "../pharmacy/Stock";
import { ALLERGY_READ, ALLERGY_WRITE, KIND, SEVERITY } from "./AllergyBanner";
import { Ingredients } from "./Ingredients";

export const RULES = "safety.rules.manage";
export const INCIDENT = "safety.incident.manage";
const RULES_READ = [RULES, "rx.write", "pharmacy.rx.review"];

type Patient = { id: string; full_name: string; mrn: string };
type Incident = Schemas["IncidentView"];
type IncidentType = Schemas["IncidentCreate"]["incident_type"];
type Grading = Schemas["IncidentInvestigate"]["grading"];

const INCIDENT_TYPE: Record<IncidentType, string> = {
  ktd: "KTD (Kejadian Tidak Diharapkan)",
  knc: "KNC (Kejadian Nyaris Cedera)",
  ktc: "KTC (Kejadian Tidak Cedera)",
  kpc: "KPC (Kondisi Potensial Cedera)",
  sentinel: "Sentinel",
};
const GRADING: Record<Grading, string> = { biru: "Biru", hijau: "Hijau", kuning: "Kuning", merah: "Merah" };
const INCIDENT_STATUS: Record<string, string> = { reported: "Dilaporkan", investigating: "Investigasi", closed: "Ditutup" };
const INTERACTION: Record<string, string> = { minor: "Minor", moderat: "Moderat", mayor: "Mayor", kontraindikasi: "Kontraindikasi" };

// PMK 11/2017: batas lapor insiden 2×24 jam sejak kejadian (server menandai `reported_late`).
const LATE_MS = 48 * 3600 * 1000;
const gradingTone = (g: string | null) => (g === "merah" ? "rose" : g === "kuning" ? "amber" : g === "hijau" ? "green" : g === "biru" ? "blue" : "slate");
const findPatient = async (mrn: string): Promise<Patient> => {
  const p = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients?.[0];
  if (!p) throw new ApiFailure(404, "PATIENT_NOT_FOUND", "Pasien dengan No. RM tersebut tidak ditemukan.");
  return p;
};

function IncidentActions({ i, onDone }: { i: Incident; onDone: (e: ApiFailure | null) => void }) {
  const [grading, setGrading] = useState<Grading>(i.incident_type === "sentinel" ? "merah" : ((i.grading as Grading) ?? "hijau"));
  const [resolution, setResolution] = useState("");
  const [rca, setRca] = useState({ root_cause: i.rca_root_cause ?? "", action_plan: i.rca_action_plan ?? "" });
  const path = { params: { path: { incident_id: i.id } } };
  const needsRca = i.grading === "merah" && !i.rca_at;
  if (i.status === "closed") return <p className="text-xs text-slate-500">{i.resolution}</p>;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex gap-1">
        <Select aria-label="Grading risiko" value={grading} onChange={(e) => setGrading(e.target.value as Grading)}>
          {Object.entries(GRADING).map(([k, v]) => (
            <option key={k} value={k} disabled={i.incident_type === "sentinel" && k !== "merah"}>
              {v}
            </option>
          ))}
        </Select>
        <Button variant="secondary" onClick={async () => onDone(await attempt(() => unwrap(api.POST("/api/v1/safety/incidents/{incident_id}/investigate", { ...path, body: { grading } }))))}>
          {i.status === "reported" ? "Investigasi" : "Ubah grading"}
        </Button>
      </div>
      {i.status === "investigating" && i.grading === "merah" && (
        <div className="flex flex-col gap-1 rounded border border-rose-200 p-1">
          <span className="text-xs font-medium text-rose-700">RCA (wajib grading merah){i.rca_at && ` · ${i.rca_by_name}, ${formatDateTime(i.rca_at)}`}</span>
          <Input aria-label="Akar masalah" placeholder="Akar masalah" maxLength={2000} value={rca.root_cause} onChange={(e) => setRca({ ...rca, root_cause: e.target.value })} />
          <Input aria-label="Rencana tindak lanjut" placeholder="Rencana tindak lanjut" maxLength={2000} value={rca.action_plan} onChange={(e) => setRca({ ...rca, action_plan: e.target.value })} />
          <Button variant="secondary" disabled={!rca.root_cause.trim() || !rca.action_plan.trim()} onClick={async () => onDone(await attempt(() => unwrap(api.PUT("/api/v1/safety/incidents/{incident_id}/rca", { ...path, body: rca }))))}>
            Simpan RCA
          </Button>
        </div>
      )}
      {i.status === "investigating" && (
        <div className="flex gap-1">
          <Input aria-label="Hasil investigasi" placeholder="Hasil & tindak lanjut" maxLength={2000} value={resolution} onChange={(e) => setResolution(e.target.value)} />
          <Button disabled={!resolution.trim() || needsRca} title={needsRca ? "Isi RCA dulu" : undefined} onClick={async () => onDone(await attempt(() => unwrap(api.POST("/api/v1/safety/incidents/{incident_id}/close", { ...path, body: { resolution } }))))}>
            Tutup
          </Button>
        </div>
      )}
    </div>
  );
}

function Incidents() {
  const { can } = useAuth();
  const manage = can(INCIDENT);
  const blank = { incident_type: "knc" as IncidentType, occurred_at: "", location: "", mrn: "", description: "", immediate_action: "" };
  const [form, setForm] = useState(blank);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/safety/incidents")), []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };

  async function report(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(async () => {
      const patient = form.mrn.trim() ? await findPatient(form.mrn) : null;
      await unwrap(
        api.POST("/api/v1/safety/incidents", {
          body: {
            incident_type: form.incident_type,
            occurred_at: new Date(form.occurred_at).toISOString(),
            location: form.location,
            patient_id: patient?.id ?? null,
            description: form.description,
            immediate_action: form.immediate_action.trim() || null,
          },
        }),
      );
    });
    if (!err) setForm(blank);
    done(err);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Lapor Insiden Keselamatan Pasien">
        <p className="mb-2 text-xs text-slate-500">Semua staf wajib melapor. Laporan bersifat rahasia dan tidak untuk menyalahkan.</p>
        <form onSubmit={report} className="grid gap-2 md:grid-cols-3">
          <Field label="Jenis insiden">
            <Select aria-label="Jenis insiden" value={form.incident_type} onChange={(e) => setForm({ ...form, incident_type: e.target.value as IncidentType })}>
              {Object.entries(INCIDENT_TYPE).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Waktu kejadian">
            <Input aria-label="Waktu kejadian" type="datetime-local" value={form.occurred_at} onChange={(e) => setForm({ ...form, occurred_at: e.target.value })} />
          </Field>
          <Field label="Lokasi">
            <Input aria-label="Lokasi kejadian" maxLength={200} value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} />
          </Field>
          <Field label="No. RM (opsional)">
            <Input aria-label="No. RM pasien" inputMode="numeric" value={form.mrn} onChange={(e) => setForm({ ...form, mrn: e.target.value })} />
          </Field>
          <Field label="Kronologi">
            <Input aria-label="Kronologi insiden" maxLength={2000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </Field>
          <Field label="Tindakan segera">
            <Input aria-label="Tindakan segera" maxLength={1000} value={form.immediate_action} onChange={(e) => setForm({ ...form, immediate_action: e.target.value })} />
          </Field>
          {form.occurred_at && Date.now() - new Date(form.occurred_at).getTime() > LATE_MS && (
            <p className="text-xs text-amber-700 md:col-span-3">Melewati batas lapor 2×24 jam sejak kejadian; laporan tetap dikirim dan ditandai terlambat.</p>
          )}
          <div>
            <Button type="submit" disabled={!form.occurred_at || !form.location.trim() || !form.description.trim() || (form.mrn.trim() !== "" && form.mrn.replace(/\D/g, "").length !== 8)}>
              Kirim laporan
            </Button>
          </div>
        </form>
      </Card>
      <Card title={manage ? "Semua Laporan Insiden" : "Laporan Saya"}>
        <ErrorBanner error={error ?? loadError} />
        <Table head={["Jenis", "Kejadian", "Pasien", "Kronologi", "Grading", "Status", ""]} empty={data?.length === 0}>
          {data?.map((i) => (
            <tr key={i.id}>
              <td className="px-2 py-2">{INCIDENT_TYPE[i.incident_type as IncidentType]?.split(" ")[0] ?? i.incident_type}</td>
              <td className="px-2 py-2 text-xs">
                {formatDateTime(i.occurred_at)} · {i.location}
                {i.reported_late && (
                  <div>
                    <Badge tone="amber">Terlambat lapor (&gt;2×24 jam)</Badge>
                  </div>
                )}
                <div className="text-slate-500">Pelapor: {i.reported_by_name}</div>
              </td>
              <td className="px-2 py-2">
                {i.patient_name ?? "-"}
                {i.mrn && <div className="font-mono text-xs text-slate-500">{i.mrn}</div>}
              </td>
              <td className="px-2 py-2">{i.description}</td>
              <td className="px-2 py-2">{i.grading ? <Badge tone={gradingTone(i.grading)}>{GRADING[i.grading as Grading]}</Badge> : "-"}</td>
              <td className="px-2 py-2">{INCIDENT_STATUS[i.status] ?? i.status}</td>
              <td className="px-2 py-2">{manage && <IncidentActions i={i} onDone={done} />}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

function Allergies() {
  const { can } = useAuth();
  const write = can(...ALLERGY_WRITE);
  const [mrn, setMrn] = useState("");
  const [patient, setPatient] = useState<Patient | null>(null);
  const [rows, setRows] = useState<Schemas["AllergyView"][]>([]);
  const [form, setForm] = useState({ allergen_kind: "obat", allergen: "", reaction: "", severity: "sedang" });
  const [item, setItem] = useState<Item | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const refresh = async (p: Patient) => {
    setRows(await unwrap(api.GET("/api/v1/patients/{patient_id}/allergies", { params: { path: { patient_id: p.id }, query: { include_inactive: true } } })));
  };
  const lookup = async (e: FormEvent) => {
    e.preventDefault();
    setError(
      await attempt(async () => {
        const p = await findPatient(mrn);
        setPatient(p);
        await refresh(p);
      }),
    );
  };
  const run = async (fn: () => Promise<unknown>) => {
    const err = await attempt(async () => {
      await fn();
      if (patient) await refresh(patient);
    });
    setError(err);
    return err;
  };
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!patient) return;
    const drug = form.allergen_kind === "obat" ? item : null;
    const err = await run(() =>
      unwrap(
        api.POST("/api/v1/patients/{patient_id}/allergies", {
          params: { path: { patient_id: patient.id } },
          body: {
            allergen_kind: form.allergen_kind as Schemas["AllergyCreate"]["allergen_kind"],
            item_id: drug?.id ?? null,
            allergen: form.allergen.trim() || null,
            reaction: form.reaction.trim() || null,
            severity: form.severity as Schemas["AllergyCreate"]["severity"],
          },
        }),
      ),
    );
    if (!err) {
      setForm({ ...form, allergen: "", reaction: "" });
      setItem(null);
    }
  };

  return (
    <Card title="Alergi Pasien">
      <ErrorBanner error={error} />
      <form onSubmit={lookup} className="mb-3 flex items-end gap-2">
        <Field label="No. RM">
          <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
        </Field>
        <Button type="submit" variant="secondary" disabled={mrn.replace(/\D/g, "").length !== 8}>
          Tampilkan
        </Button>
      </form>
      {patient && (
        <>
          <p className="mb-2 text-sm font-semibold">
            {patient.full_name} <span className="font-mono text-xs text-slate-500">{patient.mrn}</span>
          </p>
          <Table head={["Jenis", "Alergen", "Reaksi", "Tingkat", "Dicatat", ""]} empty={rows.length === 0}>
            {rows.map((a) => (
              <tr key={a.id} className={a.status === "inactive" ? "text-slate-400 line-through" : ""}>
                <td className="px-2 py-2">{KIND[a.allergen_kind] ?? a.allergen_kind}</td>
                <td className="px-2 py-2">
                  {a.allergen}
                  {a.item_name && <div className="text-xs text-slate-500">{a.item_name}</div>}
                </td>
                <td className="px-2 py-2">{a.reaction ?? "-"}</td>
                <td className="px-2 py-2">
                  <Badge tone={a.severity === "berat" ? "rose" : a.severity === "sedang" ? "amber" : "slate"}>{SEVERITY[a.severity] ?? a.severity}</Badge>
                </td>
                <td className="px-2 py-2 text-xs text-slate-500">
                  {a.recorded_by_name} · {formatDateTime(a.recorded_at)}
                </td>
                <td className="px-2 py-2">
                  {write && a.status === "active" && (
                    <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/patient-allergies/{allergy_id}/inactivate", { params: { path: { allergy_id: a.id } } })))}>
                      Nonaktifkan
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {write && (
            <form onSubmit={add} className="mt-3 grid gap-2 md:grid-cols-3">
              <Field label="Jenis">
                <Select aria-label="Jenis alergen" value={form.allergen_kind} onChange={(e) => setForm({ ...form, allergen_kind: e.target.value })}>
                  {Object.entries(KIND).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              </Field>
              {form.allergen_kind === "obat" && (
                <Field label="Obat katalog (opsional)">
                  <ItemPicker value={item} onPick={setItem} />
                </Field>
              )}
              <Field label="Alergen">
                <Input aria-label="Nama alergen" maxLength={200} value={form.allergen} onChange={(e) => setForm({ ...form, allergen: e.target.value })} />
              </Field>
              <Field label="Reaksi">
                <Input aria-label="Reaksi alergi" maxLength={500} value={form.reaction} onChange={(e) => setForm({ ...form, reaction: e.target.value })} />
              </Field>
              <Field label="Tingkat">
                <Select aria-label="Tingkat keparahan" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
                  {Object.entries(SEVERITY).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              </Field>
              <div>
                <Button type="submit" disabled={!form.allergen.trim() && !(form.allergen_kind === "obat" && item)}>
                  Simpan alergi
                </Button>
              </div>
            </form>
          )}
        </>
      )}
    </Card>
  );
}

function Interactions() {
  const { can } = useAuth();
  const manage = can(RULES);
  const [a, setA] = useState<Item | null>(null);
  const [b, setB] = useState<Item | null>(null);
  const [form, setForm] = useState({ severity: "moderat", description: "", recommendation: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/safety/drug-interactions")), []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };

  return (
    <Card title="Interaksi Obat">
      <ErrorBanner error={error ?? loadError} />
      <Table head={["Obat A", "Obat B", "Tingkat", "Keterangan", "Status", ""]} empty={data?.length === 0}>
        {data?.map((d) => (
          <tr key={d.id} className={d.is_active ? "" : "text-slate-400"}>
            <td className="px-2 py-2">{d.item_a_name}</td>
            <td className="px-2 py-2">{d.item_b_name}</td>
            <td className="px-2 py-2">
              <Badge tone={d.severity === "kontraindikasi" || d.severity === "mayor" ? "rose" : "amber"}>{INTERACTION[d.severity] ?? d.severity}</Badge>
            </td>
            <td className="px-2 py-2">
              {d.description}
              {d.recommendation && <div className="text-xs text-slate-500">Saran: {d.recommendation}</div>}
            </td>
            <td className="px-2 py-2">{d.is_active ? "Aktif" : "Nonaktif"}</td>
            <td className="px-2 py-2">
              {manage && (
                <Button variant="secondary" onClick={async () => done(await attempt(() => unwrap(api.PATCH("/api/v1/safety/drug-interactions/{interaction_id}", { params: { path: { interaction_id: d.id } }, body: { is_active: !d.is_active } }))))}>
                  {d.is_active ? "Nonaktifkan" : "Aktifkan"}
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {manage && (
        <form
          className="mt-3 grid gap-2 md:grid-cols-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!a || !b) return;
            const err = await attempt(() =>
              unwrap(
                api.POST("/api/v1/safety/drug-interactions", {
                  body: { item_a_id: a.id, item_b_id: b.id, severity: form.severity as Schemas["InteractionCreate"]["severity"], description: form.description, recommendation: form.recommendation.trim() || null },
                }),
              ),
            );
            if (!err) {
              setA(null);
              setB(null);
              setForm({ severity: "moderat", description: "", recommendation: "" });
            }
            done(err);
          }}
        >
          <Field label="Obat A">
            <ItemPicker value={a} onPick={setA} />
          </Field>
          <Field label="Obat B">
            <ItemPicker value={b} onPick={setB} />
          </Field>
          <Field label="Tingkat">
            <Select aria-label="Tingkat interaksi" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              {Object.entries(INTERACTION).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Keterangan">
            <Input aria-label="Keterangan interaksi" maxLength={1000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </Field>
          <Field label="Saran">
            <Input aria-label="Saran klinis" maxLength={500} value={form.recommendation} onChange={(e) => setForm({ ...form, recommendation: e.target.value })} />
          </Field>
          <div>
            <Button type="submit" disabled={!a || !b || a.id === b.id || !form.description.trim()}>
              Tambah interaksi
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}

function LasaRules() {
  const { can } = useAuth();
  const manage = can(RULES);
  const [item, setItem] = useState<Item | null>(null);
  const [paired, setPaired] = useState<Item | null>(null);
  const [form, setForm] = useState({ rule_kind: "lasa", instruction: "", requires_double_check: true });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/safety/lasa-rules")), []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };
  const lasa = form.rule_kind === "lasa";

  return (
    <Card title="Aturan LASA & High-Alert">
      <ErrorBanner error={error ?? loadError} />
      <p className="mb-2 text-xs text-slate-500">Aturan baru menandai obat di katalog sehingga penyerahan wajib verifikasi ganda.</p>
      <Table head={["Jenis", "Obat", "Mirip dengan", "Instruksi", "Verifikasi ganda", ""]} empty={data?.length === 0}>
        {data?.map((r) => (
          <tr key={r.id} className={r.is_active ? "" : "text-slate-400"}>
            <td className="px-2 py-2">
              <Badge tone={r.rule_kind === "lasa" ? "amber" : "rose"}>{r.rule_kind === "lasa" ? "LASA" : "High Alert"}</Badge>
            </td>
            <td className="px-2 py-2">{r.item_name}</td>
            <td className="px-2 py-2">{r.paired_item_name ?? "-"}</td>
            <td className="px-2 py-2">{r.instruction}</td>
            <td className="px-2 py-2">{r.requires_double_check ? "Ya" : "Tidak"}</td>
            <td className="px-2 py-2">
              {manage && (
                <Button variant="secondary" onClick={async () => done(await attempt(() => unwrap(api.PATCH("/api/v1/safety/lasa-rules/{rule_id}", { params: { path: { rule_id: r.id } }, body: { is_active: !r.is_active } }))))}>
                  {r.is_active ? "Nonaktifkan" : "Aktifkan"}
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {manage && (
        <form
          className="mt-3 grid gap-2 md:grid-cols-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!item) return;
            const err = await attempt(() =>
              unwrap(
                api.POST("/api/v1/safety/lasa-rules", {
                  body: { item_id: item.id, rule_kind: form.rule_kind as "lasa" | "high_alert", paired_item_id: lasa ? (paired?.id ?? null) : null, instruction: form.instruction, requires_double_check: form.requires_double_check },
                }),
              ),
            );
            if (!err) {
              setItem(null);
              setPaired(null);
              setForm({ ...form, instruction: "" });
            }
            done(err);
          }}
        >
          <Field label="Jenis aturan">
            <Select aria-label="Jenis aturan" value={form.rule_kind} onChange={(e) => setForm({ ...form, rule_kind: e.target.value })}>
              <option value="lasa">LASA (mirip rupa/ucapan)</option>
              <option value="high_alert">High Alert</option>
            </Select>
          </Field>
          <Field label="Obat">
            <ItemPicker value={item} onPick={setItem} />
          </Field>
          {lasa && (
            <Field label="Mirip dengan">
              <ItemPicker value={paired} onPick={setPaired} />
            </Field>
          )}
          <Field label="Instruksi">
            <Input aria-label="Instruksi aturan" maxLength={500} value={form.instruction} onChange={(e) => setForm({ ...form, instruction: e.target.value })} />
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.requires_double_check} onChange={(e) => setForm({ ...form, requires_double_check: e.target.checked })} /> Wajib verifikasi ganda
          </label>
          <div>
            <Button type="submit" disabled={!item || !form.instruction.trim() || (lasa && (!paired || paired.id === item.id))}>
              Tambah aturan
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}

const TITLE = "Keselamatan Pasien";

export function SafetyModule() {
  const { can } = useAuth();
  const tabs = [
    { label: "Insiden", icon: Siren },
    ...(can(...ALLERGY_READ) ? [{ label: "Alergi", icon: ShieldPlus }] : []),
    ...(can(...RULES_READ) ? [{ label: "Interaksi Obat", icon: AlertTriangle }, { label: "Zat Aktif & Dosis", icon: FlaskConical }, { label: "LASA & High-Alert", icon: Tags }] : []),
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Klinis" icon={ShieldAlert} tabs={tabs}>
        {(tab) => (tab === "Alergi" ? <Allergies /> : tab === "Interaksi Obat" ? <Interactions /> : tab === "Zat Aktif & Dosis" ? <Ingredients /> : tab === "LASA & High-Alert" ? <LasaRules /> : <Incidents />)}
      </ModuleLayout>
    </AppShell>
  );
}
