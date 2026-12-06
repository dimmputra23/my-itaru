import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { LOCATIONS, RX_STATUS, RiskFlags, RxBadge, SETTING, itemLabel } from "./shared";

type Status = "submitted" | "reviewed" | "rejected" | "dispensed" | "cancelled";
type Setting = "ralan" | "ranap" | "";
type LabelSheet = Schemas["LabelSheet"];

/** Antrean e-resep Apotek Ralan/Ranap: telaah, penyerahan FEFO, etiket. */
export function Queue() {
  const [status, setStatus] = useState<Status>("submitted");
  const [setting, setSetting] = useState<Setting>("");
  const [selected, setSelected] = useState<string | null>(null);
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/pharmacy/prescriptions", { params: { query: { status, setting: setting || undefined } } }))).items ?? [],
    [status, setting],
  );
  const { data, error, reload } = useLoad(load);

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Antrean E-Resep"
        actions={
          <div className="flex gap-2">
            <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as Status)}>
              {Object.entries(RX_STATUS).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
            <Select aria-label="Apotek" value={setting} onChange={(e) => setSetting(e.target.value as Setting)}>
              <option value="">Ralan + Ranap</option>
              <option value="ralan">Apotek Rawat Jalan</option>
              <option value="ranap">Apotek Rawat Inap</option>
            </Select>
          </div>
        }
      >
        <ErrorBanner error={error} />
        <Table head={["Waktu", "Pasien", "Dokter", "Apotek", "Item", ""]} empty={data?.length === 0}>
          {data?.map((r) => (
            <tr key={r.id} className={r.id === selected ? "bg-amber-50" : ""}>
              <td className="px-2 py-2 text-xs">{formatDateTime(r.created_at)}</td>
              <td className="px-2 py-2">
                <span className="font-semibold">{r.patient_name}</span>
                <span className="block font-mono text-xs text-slate-500">{r.mrn}</span>
              </td>
              <td className="px-2 py-2">{r.prescriber_name}</td>
              <td className="px-2 py-2">{SETTING[r.setting]}</td>
              <td className="px-2 py-2">
                {r.item_count} {r.high_risk && <Badge tone="rose">Verifikasi ganda</Badge>}
              </td>
              <td className="px-2 py-2 text-right">
                <Button variant="secondary" onClick={() => setSelected(r.id)}>
                  Buka
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {selected && <RxDetail key={selected} id={selected} onChanged={reload} />}
    </div>
  );
}

function RxDetail({ id, onChanged }: { id: string; onChanged: () => Promise<void> }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const load = useCallback(async () => unwrap(api.GET("/api/v1/pharmacy/prescriptions/{rx_id}", { params: { path: { rx_id: id } } })), [id]);
  const { data: rx, error, reload } = useLoad(load);
  const [note, setNote] = useState("");
  const [location, setLocation] = useState("depo_ralan");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const [sheet, setSheet] = useState<LabelSheet | null>(null);
  const path = { params: { path: { rx_id: id } } };

  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      await reload();
      await onChanged();
    }
  };
  const labels = async () => {
    const err = await attempt(async () => setSheet(await unwrap(api.GET("/api/v1/pharmacy/prescriptions/{rx_id}/labels", path))));
    setActionError(err);
  };
  const highRisk = rx?.items.some((i) => i.controlled_class !== "none" || i.is_lasa) ?? false;

  return (
    <Card title="Detail resep" actions={rx && <RxBadge status={rx.status} />}>
      <ErrorBanner error={error ?? actionError} />
      {rx && (
        <>
          <p className="mb-2 text-xs text-slate-500">
            {SETTING[rx.setting]} · {rx.prescriber_name} · {formatDateTime(rx.created_at)}
          </p>
          <Table head={["Obat", "Jumlah", "Signa", "Keterangan"]} empty={false}>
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
                <td className="px-2 py-2 text-xs">{i.instructions ?? "—"}</td>
              </tr>
            ))}
          </Table>
          {rx.review_note && <p className="mt-2 text-xs">Catatan telaah: {rx.review_note}</p>}

          {rx.status === "submitted" && can("pharmacy.rx.review") && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label="Catatan telaah (wajib bila ditolak)">
                <Input value={note} onChange={(e) => setNote(e.target.value)} className="w-80" />
              </Field>
              <Button onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/prescriptions/{rx_id}/review", { ...path, body: { approve: true, note: note.trim() || null } })))}>
                Telaah: setujui
              </Button>
              <Button
                variant="danger"
                disabled={!note.trim()}
                onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/prescriptions/{rx_id}/review", { ...path, body: { approve: false, note: note.trim() } })))}
              >
                Tolak
              </Button>
            </div>
          )}

          {rx.status === "reviewed" && can("pharmacy.rx.review") && (
            <div className="mt-3 flex flex-col gap-2">
              {highRisk && (
                <p className="text-sm text-rose-700">
                  Memuat Narkotika/Psikotropika/LASA: wajib diserahkan apoteker lain dari penelaah (verifikasi ganda).
                  {rx.reviewed_by === me && " Anda penelaah resep ini."}
                </p>
              )}
              <div className="flex items-end gap-2">
                <Field label="Depo pengambilan">
                  <Input list="rx-locations" value={location} onChange={(e) => setLocation(e.target.value)} />
                </Field>
                <datalist id="rx-locations">
                  {LOCATIONS.map((l) => (
                    <option key={l} value={l} />
                  ))}
                </datalist>
                <Button onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/prescriptions/{rx_id}/dispense", { ...path, body: { location: location.trim() } })))}>
                  Serahkan (FEFO)
                </Button>
              </div>
            </div>
          )}

          {rx.status === "dispensed" && can("pharmacy.label.print") && (
            <Button className="mt-3" variant="secondary" onClick={() => void labels()}>
              Etiket obat
            </Button>
          )}
          {sheet && <Labels sheet={sheet} />}
        </>
      )}
    </Card>
  );
}

/** Etiket dicetak peramban lewat jendela cetak; tidak disimpan di storage. */
function Labels({ sheet }: { sheet: LabelSheet }) {
  return (
    <div className="mt-3">
      <div id="rx-labels" className="grid gap-3 md:grid-cols-2">
        {sheet.labels.map((l) => (
          <div key={l.item_name} className="rounded-lg border-2 border-slate-800 p-3 text-sm">
            <p className="font-bold">
              {sheet.patient_name} · <span className="font-mono">{sheet.mrn}</span>
            </p>
            <p className="text-xs">Tgl lahir {formatDate(sheet.birth_date)} · {formatDate(sheet.dispensed_at)}</p>
            <p className="mt-1 font-semibold">{itemLabel({ name: l.item_name, strength: l.strength, dosage_form: l.dosage_form })}</p>
            <p>
              {l.quantity} {l.uom}
            </p>
            <p className="text-base font-bold">{l.signa}</p>
            {l.instructions && <p>{l.instructions}</p>}
            {l.warnings.length > 0 && <p className="font-bold text-rose-700">{l.warnings.join(" · ")}</p>}
            <p className="text-xs text-slate-600">
              {l.batches.map((b) => `Batch ${b.batch_no} ED ${formatDate(b.expires_on)}`).join("; ")}
            </p>
          </div>
        ))}
      </div>
      <Button className="mt-2" onClick={() => window.print()}>
        Cetak etiket
      </Button>
    </div>
  );
}
