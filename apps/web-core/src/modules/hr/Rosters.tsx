import type { Schemas } from "@myitaru/api-client";
import { X } from "lucide-react";
import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { NotLinked, SHIFT, addDays, useMyEmployee } from "./shared";

type Shift = Schemas["RosterCreate"]["shift"];
const SHIFT_TONE: Record<string, string> = {
  pagi: "bg-amber-50 text-amber-800 border-amber-200",
  siang: "bg-sky-50 text-sky-800 border-sky-200",
  malam: "bg-indigo-50 text-indigo-800 border-indigo-200",
};

/** Roster mingguan satu unit (EMP-02). SDM memilih unit dan mengisi jadwal; pegawai melihat unitnya. */
export function Rosters() {
  const { can } = useAuth();
  const manage = can("hr.employee.manage");
  const { data: me, error: meError } = useMyEmployee();
  const [unitInput, setUnitInput] = useState("");
  const [unit, setUnit] = useState("");
  const activeUnit = manage ? unit : (me?.unit ?? "");
  const [start, setStart] = useState(todayWib());
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));

  if (meError) return <ErrorBanner error={meError} />;
  if (!manage && me === null) return <NotLinked />;

  return (
    <div className="flex flex-col gap-4">
      <Card title="Jadwal Shift Unit">
        <div className="flex flex-wrap items-end gap-3">
          {manage && (
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                setUnit(unitInput.trim());
              }}
            >
              <Field label="Kode unit">
                <Input value={unitInput} onChange={(e) => setUnitInput(e.target.value)} placeholder="mis. igd" />
              </Field>
              <Button type="submit" variant="secondary">
                Tampilkan
              </Button>
            </form>
          )}
          {!manage && me && <p className="text-sm">Unit: <span className="font-semibold">{me.unit}</span></p>}
          <Field label="Mulai minggu">
            <Input type="date" value={start} onChange={(e) => e.target.value && setStart(e.target.value)} />
          </Field>
          <Button variant="secondary" onClick={() => setStart(addDays(start, -7))}>
            ‹ Minggu lalu
          </Button>
          <Button variant="secondary" onClick={() => setStart(addDays(start, 7))}>
            Minggu depan ›
          </Button>
        </div>
      </Card>
      {activeUnit && <Week unit={activeUnit} start={start} days={days} manage={manage} />}
    </div>
  );
}

function Week({ unit, start, days, manage }: { unit: string; start: string; days: string[]; manage: boolean }) {
  const from = start;
  const to = addDays(start, 6);
  const load = useCallback(async () => {
    const [rosters, staff] = await Promise.all([
      unwrap(api.GET("/api/v1/hr/rosters", { params: { query: { unit, from, to } } })),
      manage ? unwrap(api.GET("/api/v1/hr/employees", { params: { query: { unit } } })) : Promise.resolve({ items: [] }),
    ]);
    return { rosters: rosters.items ?? [], staff: staff.items ?? [] };
  }, [unit, from, to, manage]);
  const { data, error, reload } = useLoad(load);
  const [form, setForm] = useState({ employee_id: "", duty_date: from, shift: "pagi" as Shift });
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) await reload();
  };

  const people = new Map<string, string>();
  for (const s of data?.staff ?? []) people.set(s.id, s.full_name);
  for (const r of data?.rosters ?? []) people.set(r.employee_id, r.full_name);

  return (
    <>
      <ErrorBanner error={error ?? actionError} />
      {manage && (
        <Card title={`Tambah jadwal · ${unit}`}>
          <div className="grid gap-3 md:grid-cols-[2fr_1fr_1fr_auto] md:items-end">
            <Field label="Pegawai">
              <Select value={form.employee_id} onChange={(e) => setForm({ ...form, employee_id: e.target.value })}>
                <option value="">— pilih —</option>
                {data?.staff.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.full_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Tanggal">
              <Input type="date" value={form.duty_date} onChange={(e) => setForm({ ...form, duty_date: e.target.value })} />
            </Field>
            <Field label="Shift">
              <Select value={form.shift} onChange={(e) => setForm({ ...form, shift: e.target.value as Shift })}>
                {Object.entries(SHIFT).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </Select>
            </Field>
            <Button disabled={!form.employee_id} onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/rosters", { body: form })))}>
              Tambah
            </Button>
          </div>
        </Card>
      )}
      <Card title={`Roster ${formatDate(from)} – ${formatDate(to)}`}>
        {people.size === 0 ? (
          <p className="text-sm text-slate-500">Belum ada jadwal pada minggu ini.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="text-xs text-slate-500">
                <tr>
                  <th className="px-2 py-2 text-left">Pegawai</th>
                  {days.map((d) => (
                    <th key={d} className="px-2 py-2 text-left font-semibold">
                      {formatDate(d)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...people].map(([id, name]) => (
                  <tr key={id}>
                    <td className="px-2 py-2 font-semibold">{name}</td>
                    {days.map((d) => (
                      <td key={d} className="px-2 py-2 align-top">
                        <div className="flex flex-col gap-1">
                          {data?.rosters
                            .filter((r) => r.employee_id === id && r.duty_date === d)
                            .map((r) => (
                              <span key={r.id} className={`inline-flex items-center justify-between gap-1 rounded-md border px-1.5 py-0.5 text-xs font-semibold ${SHIFT_TONE[r.shift] ?? ""}`}>
                                {SHIFT[r.shift] ?? r.shift}
                                {manage && (
                                  <button
                                    type="button"
                                    title="Hapus jadwal"
                                    aria-label={`Hapus shift ${SHIFT[r.shift]} ${name}`}
                                    onClick={() => void run(() => unwrap(api.DELETE("/api/v1/hr/rosters/{roster_id}", { params: { path: { roster_id: r.id } } })))}
                                  >
                                    <X className="h-3 w-3" />
                                  </button>
                                )}
                              </span>
                            ))}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
