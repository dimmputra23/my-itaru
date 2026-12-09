import type { Schemas } from "@myitaru/api-client";
import { Trash2 } from "lucide-react";
import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { type Item, RiskFlags, RxBadge, SETTING, WARNING, itemLabel } from "../pharmacy/shared";

type Line = { item: Item; quantity: string; signa: string; instructions: string; doseUnits: string; timesPerDay: string };
type Warning = Schemas["SafetyWarning"];
type Unchecked = Schemas["UncheckedItem"];

// Dosis terstruktur opsional (ADR-0041): dipakai cek dosis maksimum, signa tetap teks bebas.
const dose = (l: Line) => (l.doseUnits && l.timesPerDay ? { dose_units: Number(l.doseUnits), times_per_day: Number(l.timesPerDay) } : null);
const doseValid = (l: Line) => (!l.doseUnits && !l.timesPerDay) || (Number(l.doseUnits) > 0 && Number.isInteger(Number(l.timesPerDay)) && Number(l.timesPerDay) >= 1 && Number(l.timesPerDay) <= 24);

/** E-resep per kunjungan; Clinical Safety Check wajib dikonfirmasi bila ada peringatan (ADR-0018). */
export function RxTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const writer = can("rx.write") && (status === "arrived" || status === "in-progress");
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/prescriptions", { params: { path: { encounter_id: encounterId } } }))).items ?? [],
    [encounterId],
  );
  const { data, error, reload } = useLoad(load);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);

  const cancel = async (id: string) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/pharmacy/prescriptions/{rx_id}/cancel", { params: { path: { rx_id: id } } })));
    setActionError(err);
    if (!err) await reload();
  };

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {writer && <RxForm encounterId={encounterId} onSaved={reload} />}
      {data?.length === 0 && <p className="text-sm text-slate-500">Belum ada resep pada kunjungan ini.</p>}
      {data?.map((rx) => (
        <Card
          key={rx.id}
          title={`Resep ${SETTING[rx.setting] ?? rx.setting} · ${formatDateTime(rx.created_at)}`}
          actions={
            <div className="flex items-center gap-2">
              <RxBadge status={rx.status} />
              {rx.status === "submitted" && rx.prescriber_id === me && (
                <Button variant="danger" onClick={() => void cancel(rx.id)}>
                  Batalkan
                </Button>
              )}
            </div>
          }
        >
          <p className="mb-2 text-xs text-slate-500">Penulis: {rx.prescriber_name}</p>
          <Table head={["Obat", "Jumlah", "Signa", "Dosis", "Keterangan"]} empty={false}>
            {rx.items.map((i) => (
              <tr key={i.id}>
                <td className="px-2 py-2 font-semibold">
                  {itemLabel(i)}
                  <RiskFlags item={i} />
                </td>
                <td className="px-2 py-2">
                  {i.quantity} {i.uom}
                </td>
                <td className="px-2 py-2">{i.signa}</td>
                <td className="px-2 py-2 text-xs">{i.dose_units != null ? `${i.dose_units} ${i.uom} × ${i.times_per_day}/hari` : "—"}</td>
                <td className="px-2 py-2 text-xs">{i.instructions ?? "—"}</td>
              </tr>
            ))}
          </Table>
          {rx.review_note && <p className="mt-2 text-xs text-slate-600">Catatan telaah: {rx.review_note}</p>}
        </Card>
      ))}
    </div>
  );
}

function RxForm({ encounterId, onSaved }: { encounterId: string; onSaved: () => Promise<void> }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Item[]>([]);
  const [lines, setLines] = useState<Line[]>([]);
  const [warnings, setWarnings] = useState<Warning[] | null>(null);
  const [unchecked, setUnchecked] = useState<Unchecked[]>([]);
  const [ack, setAck] = useState(false);
  const [error, setError] = useState<ApiFailure | null>(null);

  // Setiap perubahan baris membatalkan hasil safety check sebelumnya.
  const update = (next: Line[]) => {
    setLines(next);
    setWarnings(null);
    setAck(false);
  };
  const search = async () => {
    const err = await attempt(async () => setResults((await unwrap(api.GET("/api/v1/pharmacy/items", { params: { query: { q: q.trim() } } }))).items ?? []));
    setError(err);
  };
  const check = async () => {
    const err = await attempt(async () => {
      const doses = lines.flatMap((l) => {
        const d = dose(l);
        return d ? [{ item_id: l.item.id, ...d }] : [];
      });
      const res = await unwrap(api.POST("/api/v1/pharmacy/safety-check", { body: { item_ids: lines.map((l) => l.item.id), encounter_id: encounterId, doses } }));
      setWarnings(res.warnings ?? []);
      setUnchecked(res.unchecked ?? []);
    });
    setError(err);
  };
  const submit = async () => {
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/encounters/{encounter_id}/prescriptions", {
          params: { path: { encounter_id: encounterId } },
          body: {
            safety_acknowledged: ack,
            items: lines.map((l) => ({ item_id: l.item.id, quantity: Number(l.quantity), signa: l.signa.trim(), instructions: l.instructions.trim() || null, ...dose(l) })),
          },
        }),
      ),
    );
    setError(err);
    if (!err) {
      update([]);
      setResults([]);
      setQ("");
      await onSaved();
    }
  };
  const valid = lines.length > 0 && lines.every((l) => Number(l.quantity) > 0 && l.signa.trim() && doseValid(l));
  const canSubmit = valid && warnings !== null && (warnings.length === 0 || ack);

  return (
    <Card title="Tulis e-resep">
      <ErrorBanner error={error} />
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void search();
        }}
      >
        <Input aria-label="Cari obat" placeholder="Nama, generik, atau kode obat (min. 2 huruf)" value={q} onChange={(e) => setQ(e.target.value)} className="flex-1" />
        <Button type="submit" variant="secondary" disabled={q.trim().length < 2}>
          Cari
        </Button>
      </form>
      {results.length > 0 && (
        <ul className="mt-2 max-h-48 overflow-y-auto rounded-xl border border-slate-200 text-sm">
          {results.map((it) => (
            <li key={it.id} className="flex items-center justify-between border-b border-slate-100 px-3 py-1.5 last:border-0">
              <span>
                {itemLabel(it)} <span className="text-xs text-slate-500">({it.uom})</span>
                <RiskFlags item={it} />
                {it.is_fornas && <span className="ml-1 text-xs text-emerald-700">Fornas</span>}
              </span>
              <Button
                variant="secondary"
                disabled={lines.some((l) => l.item.id === it.id)}
                onClick={() => update([...lines, { item: it, quantity: "", signa: "", instructions: "", doseUnits: "", timesPerDay: "" }])}
              >
                Tambah
              </Button>
            </li>
          ))}
        </ul>
      )}
      {lines.map((l, idx) => {
        const set = (patch: Partial<Line>) => update(lines.map((x, i) => (i === idx ? { ...x, ...patch } : x)));
        return (
          <div key={l.item.id} className="mt-3 grid gap-2 rounded-xl border border-slate-200 p-3 md:grid-cols-[2fr_1fr_2fr_1fr_1fr_2fr_auto] md:items-end">
            <p className="text-sm font-semibold">
              {itemLabel(l.item)}
              <RiskFlags item={l.item} />
            </p>
            <Field label={`Jumlah (${l.item.uom})`}>
              <Input type="number" min={1} value={l.quantity} onChange={(e) => set({ quantity: e.target.value })} />
            </Field>
            <Field label="Signa">
              <Input value={l.signa} placeholder="mis. 3 x 1 tablet" onChange={(e) => set({ signa: e.target.value })} />
            </Field>
            <Field label={`Dosis/kali (${l.item.uom})`}>
              <Input type="number" min={0} step="any" value={l.doseUnits} placeholder="opsional" onChange={(e) => set({ doseUnits: e.target.value })} />
            </Field>
            <Field label="Kali/hari">
              <Input type="number" min={1} max={24} value={l.timesPerDay} placeholder="opsional" onChange={(e) => set({ timesPerDay: e.target.value })} />
            </Field>
            <Field label="Keterangan">
              <Input value={l.instructions} placeholder="mis. sesudah makan" onChange={(e) => set({ instructions: e.target.value })} />
            </Field>
            <button type="button" aria-label={`Hapus ${l.item.name}`} className="mb-2 text-rose-700" onClick={() => update(lines.filter((_, i) => i !== idx))}>
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        );
      })}
      {lines.length > 0 && (
        <div className="mt-3 flex flex-col gap-2">
          {warnings !== null &&
            (warnings.length === 0 ? (
              <p className="text-sm text-emerald-700">Clinical Safety Check: tidak ada peringatan.</p>
            ) : (
              <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                <p className="font-semibold">Clinical Safety Check</p>
                <ul className="list-disc pl-5">
                  {warnings.map((w) => (
                    <li key={`${w.item_id}-${w.kind}-${w.detail ?? ""}`}>
                      {w.name}: {WARNING[w.kind] ?? w.kind}
                      {w.detail && <span className="block text-xs">{w.detail}</span>}
                    </li>
                  ))}
                </ul>
                <label className="mt-2 flex items-center gap-2 font-semibold">
                  <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> Saya sudah meninjau peringatan di atas
                </label>
              </div>
            ))}
          {warnings !== null && unchecked.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
              <p className="font-semibold">Belum diperiksa (belum ada data)</p>
              <ul className="list-disc pl-5">
                {unchecked.map((u) => (
                  <li key={`${u.item_id}-${u.detail}`}>
                    {u.name}: {u.detail}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex gap-2">
            <Button variant="secondary" disabled={!valid} onClick={() => void check()}>
              Cek keamanan
            </Button>
            <Button disabled={!canSubmit} onClick={() => void submit()}>
              Kirim resep
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
