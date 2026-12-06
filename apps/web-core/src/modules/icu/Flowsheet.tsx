import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime, formatTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { DISPOSITION, INTAKE_ROUTE, OUTPUT_ROUTE, SHIFT, SOURCE, VENT_MODE, nowLocal, num, toIso } from "./shared";

type Path = { params: { path: { admission_id: string } } };
type Values = Record<string, string>;

const VITAL_INPUTS: [string, string][] = [
  ["heart_rate", "HR (x/mnt)"],
  ["systolic", "TD sistolik"],
  ["diastolic", "TD diastolik"],
  ["resp_rate", "RR (x/mnt)"],
  ["temperature", "Suhu (°C)"],
  ["spo2", "SpO2 (%)"],
  ["gcs_e", "GCS E"],
  ["gcs_v", "GCS V"],
  ["gcs_m", "GCS M"],
  ["cvp", "CVP"],
  ["pain_score", "Nyeri (0–10)"],
];
const VENT_INPUTS: [string, string][] = [
  ["fio2", "FiO2 (%)"],
  ["peep", "PEEP"],
  ["tidal_volume_ml", "Vt (mL)"],
  ["set_rate", "Laju set"],
  ["pressure_support", "PS"],
  ["peak_pressure", "PIP"],
  ["flow_lpm", "Aliran (L/mnt)"],
];

function numbers(keys: [string, string][], v: Values): Record<string, number | string | null> {
  return Object.fromEntries(keys.map(([k]) => [k, k === "temperature" ? (v[k]?.trim() ? v[k].trim() : null) : num(v[k] ?? "")]));
}

/** Detail episode ICU: identitas, pulang, flowsheet vital, ventilator, balance cairan. */
export function AdmissionDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const { can } = useAuth();
  const path: Path = { params: { path: { admission_id: id } } };
  const load = useCallback(() => unwrap(api.GET("/api/v1/icu/admissions/{admission_id}", { params: { path: { admission_id: id } } })), [id]);
  const adm = useLoad(load);
  const [disposition, setDisposition] = useState("ranap");
  const [error, setError] = useState<ApiFailure | null>(null);
  const a = adm.data;
  const active = a?.status === "active";

  async function discharge() {
    const err = await attempt(() => unwrap(api.POST("/api/v1/icu/admissions/{admission_id}/discharge", { ...path, body: { disposition: disposition as "ranap" } })));
    setError(err);
    if (!err) await adm.reload();
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <Button variant="secondary" onClick={onBack}>
          ← Kembali ke sensus
        </Button>
      </div>
      <ErrorBanner error={adm.error ?? error} />
      {a && (
        <Card
          title={`Bed ${a.bed_code} · ${a.patient_name}`}
          actions={active ? <Badge tone="green">Dirawat</Badge> : <Badge tone="slate">{DISPOSITION[a.disposition ?? ""] ?? "Pulang"}</Badge>}
        >
          <p className="text-sm text-slate-600">
            No. RM {a.mrn} · Asal {SOURCE[a.source] ?? a.source} · Masuk {formatDateTime(a.admitted_at)} oleh {a.admitted_by_name}
            {a.discharged_at && ` · Keluar ${formatDateTime(a.discharged_at)}`}
          </p>
          {active && can("icu.admission.manage") && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label="Disposisi pulang ICU">
                <Select aria-label="Disposisi" value={disposition} onChange={(e) => setDisposition(e.target.value)}>
                  {Object.entries(DISPOSITION).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button variant="secondary" onClick={() => void discharge()}>
                Pulangkan dari ICU
              </Button>
            </div>
          )}
        </Card>
      )}
      {a && <Vitals id={id} writable={active && can("vitals.write")} />}
      {a && <Ventilator id={id} writable={active && can("icu.ventilator.write")} />}
      {a && <Fluids id={id} writable={active && can("fluid_balance.write")} />}
    </div>
  );
}

/** Form entri flowsheet bersama: waktu + input angka; `extra` untuk pilihan khusus. */
function EntryForm({ inputs, onSubmit, extra }: { inputs: [string, string][]; onSubmit: (at: string, v: Values) => Promise<ApiFailure | null>; extra?: React.ReactNode }) {
  const [at, setAt] = useState(nowLocal());
  const [values, setValues] = useState<Values>({});
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!(await onSubmit(toIso(at), values))) setValues({});
  }
  return (
    <form onSubmit={submit} className="mb-3 flex flex-wrap items-end gap-2">
      <Field label="Waktu">
        <Input aria-label="Waktu observasi" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} required />
      </Field>
      {extra}
      {inputs.map(([k, label]) => (
        <Field key={k} label={label}>
          <Input aria-label={label} className="w-24" inputMode="decimal" value={values[k] ?? ""} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
        </Field>
      ))}
      <Button type="submit">Simpan</Button>
    </form>
  );
}

function VoidButton({ onVoid }: { onVoid: () => void }) {
  return (
    <Button variant="secondary" onClick={() => window.confirm("Batalkan entri ini? Riwayat tetap tersimpan.") && onVoid()}>
      Batalkan
    </Button>
  );
}

function Vitals({ id, writable }: { id: string; writable: boolean }) {
  const path = { params: { path: { admission_id: id } } };
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/icu/admissions/{admission_id}/vitals", { params: { path: { admission_id: id } } }))).items ?? [], [id]);
  const { data, error, reload } = useLoad(load);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (body: Record<string, unknown>) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/icu/admissions/{admission_id}/vitals", { ...path, body: body as never })));
    setActionError(err);
    if (!err) await reload();
    return err;
  };
  return (
    <Card title="Flowsheet Tanda Vital (24 jam)">
      <ErrorBanner error={error ?? actionError} />
      {writable && <EntryForm inputs={VITAL_INPUTS} onSubmit={(at, v) => run({ observed_at: at, ...numbers(VITAL_INPUTS, v) })} />}
      <Table head={["Jam", "HR", "TD (MAP)", "RR", "Suhu", "SpO2", "GCS", "CVP", "Nyeri", "Pencatat", ""]} empty={data?.length === 0}>
        {data?.map((r) => (
          <tr key={r.id}>
            <td className="px-2 py-2 font-semibold">{formatTime(r.observed_at)}</td>
            <td className="px-2 py-2">{r.heart_rate ?? "-"}</td>
            <td className="px-2 py-2">{r.systolic != null ? `${r.systolic}/${r.diastolic} (${r.map})` : "-"}</td>
            <td className="px-2 py-2">{r.resp_rate ?? "-"}</td>
            <td className="px-2 py-2">{r.temperature ?? "-"}</td>
            <td className="px-2 py-2">{r.spo2 ?? "-"}</td>
            <td className="px-2 py-2">{r.gcs_total != null ? `${r.gcs_total} (E${r.gcs_e}V${r.gcs_v}M${r.gcs_m})` : "-"}</td>
            <td className="px-2 py-2">{r.cvp ?? "-"}</td>
            <td className="px-2 py-2">{r.pain_score ?? "-"}</td>
            <td className="px-2 py-2 text-xs text-slate-500">
              {r.recorded_by_name}
              {r.supersedes_id && <Badge tone="amber">Koreksi</Badge>}
            </td>
            <td className="px-2 py-2">{writable && <VoidButton onVoid={() => void run({ observed_at: r.observed_at, is_void: true, supersedes_id: r.id })} />}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Ventilator({ id, writable }: { id: string; writable: boolean }) {
  const path = { params: { path: { admission_id: id } } };
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/icu/admissions/{admission_id}/ventilator", { params: { path: { admission_id: id } } }))).items ?? [], [id]);
  const { data, error, reload } = useLoad(load);
  const [mode, setMode] = useState("simv");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (body: Record<string, unknown>) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/icu/admissions/{admission_id}/ventilator", { ...path, body: body as never })));
    setActionError(err);
    if (!err) await reload();
    return err;
  };
  const modeSelect = (
    <Field label="Mode">
      <Select aria-label="Mode ventilasi" value={mode} onChange={(e) => setMode(e.target.value)}>
        {Object.entries(VENT_MODE).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </Select>
    </Field>
  );
  return (
    <Card title="Ventilator / Alat Bantu Napas (24 jam)">
      <ErrorBanner error={error ?? actionError} />
      {writable && <EntryForm inputs={VENT_INPUTS} extra={modeSelect} onSubmit={(at, v) => run({ observed_at: at, mode, ...numbers(VENT_INPUTS, v) })} />}
      <Table head={["Jam", "Mode", "FiO2", "PEEP", "Vt", "Laju", "PS", "PIP", "Aliran", "Pencatat", ""]} empty={data?.length === 0}>
        {data?.map((r) => (
          <tr key={r.id}>
            <td className="px-2 py-2 font-semibold">{formatTime(r.observed_at)}</td>
            <td className="px-2 py-2">{VENT_MODE[r.mode] ?? r.mode}</td>
            {[r.fio2, r.peep, r.tidal_volume_ml, r.set_rate, r.pressure_support, r.peak_pressure, r.flow_lpm].map((x, i) => (
              <td key={i} className="px-2 py-2">
                {x ?? "-"}
              </td>
            ))}
            <td className="px-2 py-2 text-xs text-slate-500">{r.recorded_by_name}</td>
            <td className="px-2 py-2">{writable && <VoidButton onVoid={() => void run({ observed_at: r.observed_at, is_void: true, supersedes_id: r.id })} />}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Fluids({ id, writable }: { id: string; writable: boolean }) {
  const path = { params: { path: { admission_id: id } } };
  const [day, setDay] = useState("");
  const loadSummary = useCallback(
    () => unwrap(api.GET("/api/v1/icu/admissions/{admission_id}/fluid-balance", { params: { path: { admission_id: id }, query: { day: day || undefined } } })),
    [id, day],
  );
  const summary = useLoad(loadSummary);
  const s = summary.data;
  const loadEntries = useCallback(
    async () =>
      s ? ((await unwrap(api.GET("/api/v1/icu/admissions/{admission_id}/fluids", { params: { path: { admission_id: id }, query: { since: s.window_start, until: s.window_end } } }))).items ?? []) : [],
    [id, s],
  );
  const entries = useLoad(loadEntries);
  const [direction, setDirection] = useState<"intake" | "output">("intake");
  const [route, setRoute] = useState("infus");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const routes = direction === "intake" ? INTAKE_ROUTE : OUTPUT_ROUTE;
  const run = async (body: Record<string, unknown>) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/icu/admissions/{admission_id}/fluids", { ...path, body: body as never })));
    setActionError(err);
    if (!err) await summary.reload();
    return err;
  };
  const extra = (
    <>
      <Field label="Arah">
        <Select
          aria-label="Arah cairan"
          value={direction}
          onChange={(e) => {
            const d = e.target.value as "intake" | "output";
            setDirection(d);
            setRoute(d === "intake" ? "infus" : "urin");
          }}
        >
          <option value="intake">Masuk</option>
          <option value="output">Keluar</option>
        </Select>
      </Field>
      <Field label="Rute">
        <Select aria-label="Rute cairan" value={route} onChange={(e) => setRoute(e.target.value)}>
          {Object.entries(routes).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
      </Field>
    </>
  );
  return (
    <Card
      title="Balance Cairan (hari cairan 07:00–07:00)"
      actions={<Input aria-label="Hari cairan" type="date" value={day || s?.day || ""} onChange={(e) => setDay(e.target.value)} />}
    >
      <ErrorBanner error={summary.error ?? entries.error ?? actionError} />
      {writable && <EntryForm inputs={[["volume_ml", "Volume (mL)"]]} extra={extra} onSubmit={(at, v) => run({ observed_at: at, direction, route, volume_ml: num(v.volume_ml ?? "") })} />}
      {s && (
        <div className="mb-3 grid gap-2 md:grid-cols-4">
          {[
            ["Masuk", s.intake_ml],
            ["Keluar", s.output_ml],
            ["Balance", s.balance_ml],
          ].map(([label, v]) => (
            <div key={label} className="rounded border border-slate-200 p-2">
              <div className="text-xs text-slate-500">{label}</div>
              <div className="text-lg font-semibold">{v} mL</div>
            </div>
          ))}
          <div className="rounded border border-slate-200 p-2 text-xs">
            {s.shifts.map((x) => (
              <div key={x.shift}>
                {SHIFT[x.shift]}: {x.balance_ml > 0 ? "+" : ""}
                {x.balance_ml} mL
              </div>
            ))}
          </div>
        </div>
      )}
      <Table head={["Jam", "Arah", "Rute", "Volume", "Pencatat", ""]} empty={entries.data?.length === 0}>
        {entries.data?.map((r) => (
          <tr key={r.id}>
            <td className="px-2 py-2 font-semibold">{formatTime(r.observed_at)}</td>
            <td className="px-2 py-2">{r.direction === "intake" ? <Badge tone="blue">Masuk</Badge> : <Badge tone="amber">Keluar</Badge>}</td>
            <td className="px-2 py-2">{(r.direction === "intake" ? INTAKE_ROUTE : OUTPUT_ROUTE)[r.route] ?? r.route}</td>
            <td className="px-2 py-2">{r.volume_ml} mL</td>
            <td className="px-2 py-2 text-xs text-slate-500">{r.recorded_by_name}</td>
            <td className="px-2 py-2">{writable && <VoidButton onVoid={() => void run({ observed_at: r.observed_at, is_void: true, supersedes_id: r.id })} />}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}
