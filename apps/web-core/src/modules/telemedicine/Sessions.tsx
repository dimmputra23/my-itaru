import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import type { Item } from "../pharmacy/shared";
import { ItemPicker } from "../pharmacy/Stock";
import { RX, SOAP, STATUS, STATUS_TONE } from "./TelemedicineModule";

type Done = (err: ApiFailure | null) => void;
type Filter = "open" | "completed" | "cancelled";
const SOAP_FIELDS = [
  ["subjective", "Subjektif (S)"],
  ["objective", "Objektif (O)"],
  ["assessment", "Asesmen (A)"],
  ["plan", "Rencana (P)"],
] as const;

/** Daftar sesi (terbuka/riwayat) → detail: mulai, video, catatan SOAP, e-resep, selesai/batal. */
export function Sessions() {
  const [filter, setFilter] = useState<Filter>("open");
  const [selected, setSelected] = useState<string | null>(null);
  const load = useCallback(
    async () => unwrap(api.GET("/api/v1/telemedicine/sessions", { params: { query: filter === "open" ? {} : { status: filter } } })),
    [filter],
  );
  const { data, error, reload } = useLoad(load);

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Daftar Sesi"
        actions={
          <Select aria-label="Filter sesi" value={filter} onChange={(e) => (setSelected(null), setFilter(e.target.value as Filter))}>
            <option value="open">Terbuka</option>
            <option value="completed">Selesai</option>
            <option value="cancelled">Dibatalkan</option>
          </Select>
        }
      >
        <ErrorBanner error={error} />
        <Table head={["Pasien", "Dokter", "Jadwal", "Status", ""]} empty={data?.length === 0}>
          {data?.map((s) => (
            <tr key={s.id} className={s.id === selected ? "bg-slate-50" : undefined}>
              <td className="px-2 py-2">
                {s.patient_name}
                <span className="block text-xs text-slate-500">{s.mrn}</span>
              </td>
              <td className="px-2 py-2">{s.doctor_name}</td>
              <td className="px-2 py-2">{formatDateTime(s.scheduled_at)}</td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[s.status] ?? "slate"}>{STATUS[s.status] ?? s.status}</Badge>
              </td>
              <td className="px-2 py-2">
                <Button variant="secondary" onClick={() => setSelected(s.id)}>
                  Buka
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {selected && <SessionDetail key={selected} sessionId={selected} onChanged={() => void reload()} />}
    </div>
  );
}

function SessionDetail({ sessionId, onChanged }: { sessionId: string; onChanged: () => void }) {
  const { state, can } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : null;
  const [error, setError] = useState<ApiFailure | null>(null);
  const [room, setRoom] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const load = useCallback(async () => unwrap(api.GET("/api/v1/telemedicine/sessions/{session_id}", { params: { path: { session_id: sessionId } } })), [sessionId]);
  const { data, error: loadError, reload } = useLoad(load);
  const path = { params: { path: { session_id: sessionId } } };
  const done: Done = (err) => {
    setError(err);
    if (!err) (void reload(), onChanged());
  };
  if (!data) return <ErrorBanner error={loadError} />;
  const s = data.session;
  const mine = s.doctor_id === me && can(SOAP);
  const live = s.status === "in_progress";

  async function video() {
    const err = await attempt(async () => setRoom((await unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/video", path))).join_url));
    setError(err);
  }

  return (
    <>
      <Card title={`Telekonsultasi · ${s.patient_name}`}>
        <ErrorBanner error={loadError ?? error} />
        <dl className="mb-3 grid gap-2 text-sm md:grid-cols-3">
          <div>
            <dt className="text-slate-500">Dokter</dt>
            <dd>{s.doctor_name}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Jadwal</dt>
            <dd>{formatDateTime(s.scheduled_at)}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Status</dt>
            <dd>
              <Badge tone={STATUS_TONE[s.status] ?? "slate"}>{STATUS[s.status] ?? s.status}</Badge>
            </dd>
          </div>
          <div className="md:col-span-3">
            <dt className="text-slate-500">Keluhan utama</dt>
            <dd>{s.chief_complaint ?? "—"}</dd>
          </div>
          {s.cancel_reason && (
            <div className="md:col-span-3">
              <dt className="text-slate-500">Alasan batal</dt>
              <dd>{s.cancel_reason}</dd>
            </div>
          )}
        </dl>
        {mine && (
          <div className="flex flex-wrap items-end gap-2">
            {s.status === "scheduled" && (
              <>
                <Button onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/start", path))))}>Mulai sesi</Button>
                <Field label="Alasan batal">
                  <Input aria-label="Alasan batal" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
                </Field>
                <Button
                  variant="secondary"
                  disabled={!reason.trim()}
                  onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/cancel", { ...path, body: { reason } }))))}
                >
                  Batalkan sesi
                </Button>
              </>
            )}
            {live && (
              <>
                <Button variant="secondary" onClick={() => void video()}>
                  Buka ruang video
                </Button>
                <Button onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/complete", path))))}>
                  Selesaikan sesi
                </Button>
              </>
            )}
          </div>
        )}
        {room && (
          <p className="mt-3 text-sm">
            Ruang video:{" "}
            <a className="text-sky-700 underline" href={room} target="_blank" rel="noreferrer noopener">
              {room}
            </a>
          </p>
        )}
      </Card>

      <Card title="Catatan SOAP">
        {data.notes.length === 0 && <p className="mb-3 text-sm text-slate-500">Belum ada catatan.</p>}
        {data.notes.map((n) => (
          <div key={n.id} className="mb-3 border-b border-slate-100 pb-2 text-sm">
            <p className="text-xs text-slate-500">
              {formatDateTime(n.written_at)} · {n.author_name}
            </p>
            {SOAP_FIELDS.map(([k, label]) => n[k] && <p key={k}><span className="font-semibold">{label}:</span> {n[k]}</p>)}
          </div>
        ))}
        {mine && live && <NoteForm sessionId={sessionId} done={done} />}
      </Card>

      <Card title="E-Resep Sesi">
        {data.prescriptions.length === 0 && <p className="mb-3 text-sm text-slate-500">Belum ada resep.</p>}
        {data.prescriptions.map((rx) => (
          <p key={rx.id} className="mb-2 text-sm">
            {formatDateTime(rx.created_at)} · {rx.items.map((i) => `${i.name} ×${i.quantity} (${i.signa})`).join(", ")} · <Badge>{rx.status}</Badge>
          </p>
        ))}
        {s.doctor_id === me && live && can(RX) && <RxForm sessionId={sessionId} done={done} />}
      </Card>
    </>
  );
}

function NoteForm({ sessionId, done }: { sessionId: string; done: Done }) {
  const empty = { subjective: "", objective: "", assessment: "", plan: "" };
  const [note, setNote] = useState(empty);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = Object.fromEntries(Object.entries(note).map(([k, v]) => [k, v.trim() || null]));
    const err = await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/notes", { params: { path: { session_id: sessionId } }, body })));
    if (!err) setNote(empty);
    done(err);
  }
  return (
    <form onSubmit={submit} className="grid gap-3 md:grid-cols-2">
      {SOAP_FIELDS.map(([k, label]) => (
        <Field key={k} label={label}>
          <Input aria-label={label} maxLength={2000} value={note[k]} onChange={(e) => setNote({ ...note, [k]: e.target.value })} />
        </Field>
      ))}
      <div>
        <Button type="submit" disabled={!Object.values(note).some((v) => v.trim())}>
          Simpan catatan
        </Button>
      </div>
    </form>
  );
}

function RxForm({ sessionId, done }: { sessionId: string; done: Done }) {
  const [item, setItem] = useState<Item | null>(null);
  const [quantity, setQuantity] = useState("");
  const [signa, setSigna] = useState("");
  const [ack, setAck] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!item) return;
    const body = { items: [{ item_id: item.id, quantity: Number(quantity), signa: signa.trim() }], safety_acknowledged: ack };
    const err = await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions/{session_id}/prescriptions", { params: { path: { session_id: sessionId } }, body })));
    if (!err) (setItem(null), setQuantity(""), setSigna(""), setAck(false));
    done(err);
  }
  return (
    <form onSubmit={submit} className="grid gap-3 md:grid-cols-3">
      <Field label="Obat">
        <ItemPicker value={item} onPick={setItem} />
      </Field>
      <Field label="Jumlah">
        <Input aria-label="Jumlah obat" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />
      </Field>
      <Field label="Signa">
        <Input aria-label="Signa" maxLength={200} value={signa} onChange={(e) => setSigna(e.target.value)} />
      </Field>
      <label className="flex items-center gap-2 text-sm md:col-span-2">
        <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> Konfirmasi Clinical Safety Check (LASA/alergi/high-alert)
      </label>
      <div>
        <Button type="submit" disabled={!item || Number(quantity) < 1 || !signa.trim()}>
          Kirim resep
        </Button>
      </div>
    </form>
  );
}
