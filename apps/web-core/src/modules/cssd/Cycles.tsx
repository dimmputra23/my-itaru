import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { CYCLE, type Cycle, METHOD, STATUS, STATUS_TONE, fmt, options } from "./shared";

type Method = "uap" | "eto" | "plasma" | "panas_kering";
type Act = (fn: () => Promise<unknown>) => Promise<void>;

/** Kemas set → mulai sterilisasi → catat indikator (rilis steril / gagal). */
export function Cycles() {
  const { can } = useAuth();
  const [form, setForm] = useState({ setId: "", method: "uap", sterilizer: "", load: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => {
    const [sets, cycles] = await Promise.all([unwrap(api.GET("/api/v1/cssd/sets")), unwrap(api.GET("/api/v1/cssd/cycles"))]);
    return { sets, cycles };
  }, []);
  const { data, error: loadError, reload } = useLoad(load);

  const act: Act = async (fn) => {
    const err = await attempt(fn);
    setError(err);
    if (!err) void reload();
  };
  const ready = data?.sets.filter((s) => !s.current_status || s.current_status === "sterile") ?? [];

  return (
    <div className="flex flex-col gap-4">
      {can(CYCLE) && (
        <Card title="Kemas Set">
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Set instrumen">
              <Select aria-label="Set instrumen" value={form.setId} onChange={(e) => setForm({ ...form, setId: e.target.value })}>
                <option value="">Pilih set…</option>
                {ready.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.code} · {s.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Metode">
              <Select aria-label="Metode" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>
                {options(METHOD)}
              </Select>
            </Field>
            <Field label="Kode sterilisator" hint="huruf kecil/angka/_">
              <Input aria-label="Kode sterilisator" value={form.sterilizer} onChange={(e) => setForm({ ...form, sterilizer: e.target.value })} />
            </Field>
            <Field label="No. load">
              <Input aria-label="No. load" type="number" min={1} max={9999} value={form.load} onChange={(e) => setForm({ ...form, load: e.target.value })} />
            </Field>
            <Button
              disabled={!form.setId || !form.sterilizer.trim() || !form.load}
              onClick={() =>
                void act(() =>
                  unwrap(
                    api.POST("/api/v1/cssd/cycles", {
                      body: { instrument_set_id: form.setId, method: form.method as Method, sterilizer_code: form.sterilizer.trim(), load_no: Number(form.load) },
                    }),
                  ),
                )
              }
            >
              Kemas
            </Button>
          </div>
        </Card>
      )}
      <Card title="Siklus Sterilisasi">
        <ErrorBanner error={loadError ?? error} />
        <Table head={["Set", "Metode / Load", "Dikemas", "Status", "Indikator", "Kedaluwarsa", "Aksi"]} empty={data?.cycles.length === 0}>
          {data?.cycles.map((c) => <CycleLine key={c.id} c={c} act={act} canWrite={can(CYCLE)} />)}
        </Table>
      </Card>
    </div>
  );
}

function CycleLine({ c, act, canWrite }: { c: Cycle; act: Act; canWrite: boolean }) {
  const [chem, setChem] = useState("");
  const [bio, setBio] = useState("");
  const [days, setDays] = useState("30");
  const path = { params: { path: { cycle_id: c.id } } };
  return (
    <tr>
      <td className="px-2 py-2">
        <span className="font-mono">{c.set_code}</span>
        <span className="block text-xs text-slate-500">{c.set_name}</span>
      </td>
      <td className="px-2 py-2">
        {METHOD[c.method] ?? c.method}
        <span className="block text-xs text-slate-500">
          {c.sterilizer_code} · load {c.load_no}
        </span>
      </td>
      <td className="px-2 py-2">
        {fmt(c.packed_at)}
        <span className="block text-xs text-slate-500">{c.packed_by_name}</span>
      </td>
      <td className="px-2 py-2">{c.is_expired ? <Badge tone="rose">Kedaluwarsa</Badge> : <Badge tone={STATUS_TONE[c.status]}>{STATUS[c.status] ?? c.status}</Badge>}</td>
      <td className="px-2 py-2 text-xs">
        {c.chemical_pass === null ? "-" : `Kimia ${c.chemical_pass ? "lulus" : "gagal"} · Biologis ${c.biological_pass === null ? "n/a" : c.biological_pass ? "lulus" : "gagal"}`}
      </td>
      <td className="px-2 py-2">{fmt(c.expires_at)}</td>
      <td className="px-2 py-2">
        {canWrite && c.status === "packed" && (
          <Button variant="secondary" onClick={() => void act(() => unwrap(api.POST("/api/v1/cssd/cycles/{cycle_id}/start", { ...path, body: {} })))}>
            Mulai sterilisasi
          </Button>
        )}
        {canWrite && c.status === "sterilizing" && (
          <div className="flex flex-wrap items-center gap-1">
            <Select aria-label={`Indikator kimia ${c.set_code}`} value={chem} onChange={(e) => setChem(e.target.value)}>
              <option value="">Kimia…</option>
              <option value="1">Lulus</option>
              <option value="0">Gagal</option>
            </Select>
            <Select aria-label={`Indikator biologis ${c.set_code}`} value={bio} onChange={(e) => setBio(e.target.value)}>
              <option value="">Biologis n/a</option>
              <option value="1">Lulus</option>
              <option value="0">Gagal</option>
            </Select>
            <Input aria-label={`Masa simpan (hari) ${c.set_code}`} className="w-20" type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} />
            <Button
              variant="secondary"
              disabled={!chem || !days}
              onClick={() =>
                void act(() =>
                  unwrap(
                    api.POST("/api/v1/cssd/cycles/{cycle_id}/finish", {
                      ...path,
                      body: { chemical_pass: chem === "1", biological_pass: bio === "" ? null : bio === "1", shelf_life_days: Number(days) },
                    }),
                  ),
                )
              }
            >
              Selesai
            </Button>
          </div>
        )}
      </td>
    </tr>
  );
}
