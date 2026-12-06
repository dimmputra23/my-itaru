import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { ANESTHESIA, type Booking, DEPOT, type Item, ItemPicker, NEXT, ORDER, SCHEDULE, StatusBadge, WOUND } from "./shared";

const CONSUMING = ["pre_op", "in_surgery", "recovery"];

/** Detail booking: status intra-operasi, BMHP operasi, laporan operasi. */
export function BookingDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const load = useCallback(() => unwrap(api.GET("/api/v1/ok/bookings/{booking_id}", { params: { path: { booking_id: id } } })), [id]);
  const booking = useLoad(load);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const b = booking.data;
  const actor = can(SCHEDULE) || b?.surgeon_id === me;

  async function move(body: { status: "pre_op" | "in_surgery" | "recovery" | "completed" | "cancelled"; reason?: string }) {
    const err = await attempt(() => unwrap(api.POST("/api/v1/ok/bookings/{booking_id}/status", { params: { path: { booking_id: id } }, body })));
    setError(err);
    if (!err) await booking.reload();
  }

  const next = b ? NEXT[b.status] : undefined;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <Button variant="secondary" onClick={onBack}>
          ← Kembali ke jadwal
        </Button>
      </div>
      <ErrorBanner error={booking.error ?? error} />
      {b && (
        <Card title={`${b.procedure_name} · ${b.patient_name}`} actions={<StatusBadge status={b.status} />}>
          <dl className="grid gap-x-6 gap-y-1 text-sm md:grid-cols-3">
            <div>No. RM {b.mrn}</div>
            <div>
              Kamar {b.room_code} · {formatDateTime(b.scheduled_start)} ({b.duration_min} mnt)
            </div>
            <div>{b.urgency === "cito" ? <Badge tone="rose">CITO</Badge> : "Elektif"}</div>
            <div>Operator: {b.surgeon_name}</div>
            <div>Anestesi: {b.anesthetist_name ?? "-"} · {ANESTHESIA[b.anesthesia_type] ?? b.anesthesia_type}</div>
            <div>Paket: {b.package_code ?? "-"}</div>
            <Timeline b={b} />
          </dl>
          {b.cancel_reason && <p className="mt-2 text-sm text-rose-700">Batal: {b.cancel_reason}</p>}
          {actor && (next || ["scheduled", "pre_op"].includes(b.status)) && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              {next && <Button onClick={() => void move({ status: next.status })}>{next.label}</Button>}
              {["scheduled", "pre_op"].includes(b.status) && (
                <>
                  <Input aria-label="Alasan batal" placeholder="Alasan batal" value={reason} onChange={(e) => setReason(e.target.value)} />
                  <Button variant="secondary" disabled={!reason.trim()} onClick={() => void move({ status: "cancelled", reason: reason.trim() })}>
                    Batalkan operasi
                  </Button>
                </>
              )}
            </div>
          )}
          {b.status === "recovery" && (
            <p className="mt-2 text-xs text-slate-500">Selesai ruang pulih butuh laporan operasi dan form Surgical Safety Checklist final di RME.</p>
          )}
        </Card>
      )}
      {b && <Consumables b={b} writable={can(SCHEDULE) && CONSUMING.includes(b.status)} />}
      {b && <Report b={b} canWrite={can(ORDER) && b.surgeon_id === me && ["in_surgery", "recovery"].includes(b.status)} onDone={() => void booking.reload()} />}
    </div>
  );
}

function Timeline({ b }: { b: Booking }) {
  const steps: [string, string | null][] = [
    ["Tiba", b.arrived_at],
    ["Insisi", b.incision_at],
    ["Selesai operasi", b.closure_at],
    ["Keluar ruang pulih", b.completed_at],
  ];
  return (
    <div className="md:col-span-3 flex flex-wrap gap-4 text-xs text-slate-600">
      {steps.map(([label, at]) => (
        <span key={label}>
          {label}: {at ? formatDateTime(at) : "-"}
        </span>
      ))}
    </div>
  );
}

function Consumables({ b, writable }: { b: Booking; writable: boolean }) {
  const path = { params: { path: { booking_id: b.id } } };
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/ok/bookings/{booking_id}/consumables", { params: { path: { booking_id: b.id } } }))).items ?? [], [b.id]);
  const list = useLoad(load);
  const loadPackage = useCallback(
    async () => (b.package_id ? ((await unwrap(api.GET("/api/v1/ok/packages"))).items ?? []).find((p) => p.id === b.package_id) ?? null : null),
    [b.package_id],
  );
  const pkg = useLoad(loadPackage);
  const [picked, setPicked] = useState<Pick<Item, "id" | "name" | "uom"> | null>(null);
  const [qty, setQty] = useState("");
  const [location, setLocation] = useState(DEPOT);
  const [returns, setReturns] = useState<Record<string, string>>({});
  const [error, setError] = useState<ApiFailure | null>(null);

  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setError(err);
    if (!err) await list.reload();
    return err;
  };
  async function use(e: FormEvent) {
    e.preventDefault();
    if (!picked) return;
    const err = await run(() => unwrap(api.POST("/api/v1/ok/bookings/{booking_id}/consumables", { ...path, body: { item_id: picked.id, quantity: Number(qty), location } })));
    if (!err) {
      setPicked(null);
      setQty("");
    }
  }

  return (
    <Card title="Obat & BMHP Operasi">
      <ErrorBanner error={list.error ?? error} />
      {writable && (
        <div className="mb-3 flex flex-col gap-2">
          {pkg.data && pkg.data.default_items.length > 0 && (
            <div className="flex flex-wrap gap-2 text-sm">
              <span className="text-slate-500">Isi paket:</span>
              {pkg.data.default_items.map((i) => (
                <Button key={i.item_id} variant="secondary" onClick={() => (setPicked({ id: i.item_id, name: i.name, uom: i.uom }), setQty(String(i.quantity)))}>
                  {i.name} × {i.quantity}
                </Button>
              ))}
            </div>
          )}
          {picked ? (
            <form onSubmit={use} className="flex flex-wrap items-end gap-2">
              <span className="pb-2 text-sm font-semibold">{picked.name}</span>
              <Field label={`Jumlah (${picked.uom})`}>
                <Input aria-label={`Jumlah (${picked.uom})`} className="w-24" inputMode="numeric" value={qty} onChange={(e) => setQty(e.target.value)} required />
              </Field>
              <Field label="Depo">
                <Input aria-label="Depo" value={location} pattern="[a-z0-9_]{1,64}" onChange={(e) => setLocation(e.target.value)} required />
              </Field>
              <Button type="submit" disabled={!(Number(qty) > 0)}>
                Catat pemakaian (FEFO)
              </Button>
              <Button type="button" variant="secondary" onClick={() => setPicked(null)}>
                Batal
              </Button>
            </form>
          ) : (
            <ItemPicker onPick={(i) => setPicked(i)} />
          )}
        </div>
      )}
      <Table head={["Item", "Batch", "Jenis", "Jumlah", "Dikembalikan", "Petugas", ""]} empty={list.data?.length === 0}>
        {list.data?.map((c) => (
          <tr key={c.id}>
            <td className="px-2 py-2 font-semibold">
              {c.name}
              <span className="block text-xs font-normal text-slate-500">{c.code}</span>
            </td>
            <td className="px-2 py-2 text-xs">
              {c.batch_no} · ED {formatDate(c.expires_on)} · {c.location}
            </td>
            <td className="px-2 py-2">{c.kind === "use" ? <Badge tone="amber">Pakai</Badge> : <Badge tone="green">Kembali</Badge>}</td>
            <td className="px-2 py-2">
              {c.quantity} {c.uom}
            </td>
            <td className="px-2 py-2">{c.kind === "use" ? c.returned : "-"}</td>
            <td className="px-2 py-2 text-xs text-slate-500">{c.recorded_by_name}</td>
            <td className="px-2 py-2">
              {writable && c.kind === "use" && c.returned < c.quantity && (
                <span className="flex gap-1">
                  <Input aria-label={`Kembalikan ${c.name} ${c.batch_no}`} className="w-16" inputMode="numeric" value={returns[c.id] ?? ""} onChange={(e) => setReturns({ ...returns, [c.id]: e.target.value })} />
                  <Button
                    variant="secondary"
                    disabled={!(Number(returns[c.id]) > 0)}
                    onClick={() =>
                      void run(() =>
                        unwrap(api.POST("/api/v1/ok/bookings/{booking_id}/consumables/{consumable_id}/return", { params: { path: { booking_id: b.id, consumable_id: c.id } }, body: { quantity: Number(returns[c.id]) } })),
                      ).then((err) => !err && setReturns({ ...returns, [c.id]: "" }))
                    }
                  >
                    Kembalikan
                  </Button>
                </span>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Report({ b, canWrite, onDone }: { b: Booking; canWrite: boolean; onDone: () => void }) {
  const load = useCallback(async () => {
    if (b.has_report) return { report: await unwrap(api.GET("/api/v1/ok/bookings/{booking_id}/report", { params: { path: { booking_id: b.id } } })), dossiers: [] };
    if (!canWrite) return { report: null, dossiers: [] };
    const d = await unwrap(api.GET("/api/v1/encounters/{encounter_id}/dossiers", { params: { path: { encounter_id: b.encounter_id }, query: { form_code: "laporan_operasi" } } }));
    return { report: null, dossiers: (d.dossiers ?? []).filter((x) => x.finalized_at) };
  }, [b.id, b.encounter_id, b.has_report, canWrite]);
  const data = useLoad(load);
  const [f, setF] = useState({ procedure_icd9: "", wound_class: "bersih", blood_loss_ml: "0", specimen_pa: false, complications: "", report_dossier_id: "" });
  const [error, setError] = useState<ApiFailure | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      procedure_icd9: f.procedure_icd9.trim(),
      wound_class: f.wound_class as "bersih",
      blood_loss_ml: Number(f.blood_loss_ml),
      specimen_pa: f.specimen_pa,
      complications: f.complications.trim() || null,
      report_dossier_id: f.report_dossier_id,
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/ok/bookings/{booking_id}/report", { params: { path: { booking_id: b.id } }, body })));
    setError(err);
    if (!err) onDone();
  }

  const r = data.data?.report;
  return (
    <Card title="Laporan Operasi">
      <ErrorBanner error={data.error ?? error} />
      {r && (
        <dl className="grid gap-1 text-sm md:grid-cols-2">
          <div>
            Tindakan: {r.procedure_icd9} {r.procedure_display}
          </div>
          <div>Kelas luka: {WOUND[r.wound_class] ?? r.wound_class}</div>
          <div>Perdarahan: {r.blood_loss_ml} mL</div>
          <div>Spesimen PA: {r.specimen_pa ? "Ya" : "Tidak"}</div>
          <div className="md:col-span-2">Komplikasi: {r.complications ?? "-"}</div>
          <div className="text-xs text-slate-500">
            {r.author_name} · {formatDateTime(r.created_at)} · narasi di form Laporan Operasi RME
          </div>
        </dl>
      )}
      {!r && !canWrite && <p className="text-sm text-slate-500">Belum ada laporan. Laporan dibuat operator saat operasi berjalan atau di ruang pulih.</p>}
      {!r && canWrite && (
        <form onSubmit={submit} className="grid gap-3 md:grid-cols-3">
          <Field label="Form Laporan Operasi (final)">
            <Select aria-label="Form Laporan Operasi" value={f.report_dossier_id} onChange={(e) => setF({ ...f, report_dossier_id: e.target.value })} required>
              <option value="">{data.data?.dossiers.length ? "Pilih…" : "Finalkan form di RME dulu"}</option>
              {data.data?.dossiers.map((d) => (
                <option key={d.id} value={d.id}>
                  {formatDateTime(d.finalized_at ?? d.created_at)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="ICD-9-CM tindakan utama">
            <Input aria-label="ICD-9-CM tindakan utama" value={f.procedure_icd9} onChange={(e) => setF({ ...f, procedure_icd9: e.target.value })} required />
          </Field>
          <Field label="Kelas luka">
            <Select aria-label="Kelas luka" value={f.wound_class} onChange={(e) => setF({ ...f, wound_class: e.target.value })}>
              {Object.entries(WOUND).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Perdarahan (mL)">
            <Input aria-label="Perdarahan (mL)" inputMode="numeric" value={f.blood_loss_ml} onChange={(e) => setF({ ...f, blood_loss_ml: e.target.value })} required />
          </Field>
          <Field label="Komplikasi">
            <Input aria-label="Komplikasi" value={f.complications} onChange={(e) => setF({ ...f, complications: e.target.value })} />
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.specimen_pa} onChange={(e) => setF({ ...f, specimen_pa: e.target.checked })} />
            Spesimen dikirim ke Patologi Anatomi
          </label>
          <div>
            <Button type="submit" disabled={!f.report_dossier_id || !f.procedure_icd9.trim()}>
              Simpan laporan
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
