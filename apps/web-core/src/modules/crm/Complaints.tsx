import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { CATEGORY, CHANNEL, COMPLAINT_STATUS, EncounterLookup, FOLLOWUP_STATUS, MANAGE, METHOD, SEVERITY, SEVERITY_TONE } from "./CrmModule";
import { FollowupActions } from "./Followups";

type Filter = "open" | "resolved" | "closed";
type Done = (err: ApiFailure | null) => void;

/** Daftar keluhan (terbuka/riwayat) → detail: tangani, selesaikan, tutup, tindak lanjut. */
export function Complaints() {
  const { can } = useAuth();
  const [filter, setFilter] = useState<Filter>("open");
  const [selected, setSelected] = useState<string | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/crm/complaints", { params: { query: filter === "open" ? {} : { status: filter } } })), [filter]);
  const { data, error, reload } = useLoad(load);

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Daftar Keluhan"
        actions={
          <Select aria-label="Filter keluhan" value={filter} onChange={(e) => (setSelected(null), setFilter(e.target.value as Filter))}>
            <option value="open">Terbuka</option>
            <option value="resolved">Selesai</option>
            <option value="closed">Ditutup</option>
          </Select>
        }
      >
        <ErrorBanner error={error} />
        <Table head={["Diterima", "Pasien", "Kategori", "Tingkat", "Status", ""]} empty={data?.length === 0}>
          {data?.map((c) => (
            <tr key={c.id} className={c.id === selected ? "bg-slate-50" : undefined}>
              <td className="px-2 py-2">
                {formatDateTime(c.received_at)}
                <span className="block text-xs text-slate-500">{CHANNEL[c.channel] ?? c.channel}</span>
              </td>
              <td className="px-2 py-2">
                {c.patient_name ?? "Anonim / pengunjung"}
                {c.mrn && <span className="block text-xs text-slate-500">{c.mrn}</span>}
              </td>
              <td className="px-2 py-2">{CATEGORY[c.category] ?? c.category}</td>
              <td className="px-2 py-2">
                <Badge tone={SEVERITY_TONE[c.severity] ?? "slate"}>{SEVERITY[c.severity] ?? c.severity}</Badge>
              </td>
              <td className="px-2 py-2">{COMPLAINT_STATUS[c.status] ?? c.status}</td>
              <td className="px-2 py-2">
                <Button variant="secondary" onClick={() => setSelected(c.id)}>
                  Buka
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {selected && <ComplaintDetail key={selected} complaintId={selected} onChanged={() => void reload()} />}
      {can(MANAGE) && <NewComplaint onCreated={() => void reload()} />}
    </div>
  );
}

function ComplaintDetail({ complaintId, onChanged }: { complaintId: string; onChanged: () => void }) {
  const { can } = useAuth();
  const [error, setError] = useState<ApiFailure | null>(null);
  const [resolution, setResolution] = useState("");
  const load = useCallback(async () => unwrap(api.GET("/api/v1/crm/complaints/{complaint_id}", { params: { path: { complaint_id: complaintId } } })), [complaintId]);
  const { data, error: loadError, reload } = useLoad(load);
  const path = { params: { path: { complaint_id: complaintId } } };
  const done: Done = (err) => {
    setError(err);
    if (!err) (void reload(), onChanged());
  };
  if (!data) return <ErrorBanner error={loadError} />;
  const c = data.complaint;
  const manage = can(MANAGE);
  const openish = c.status === "open" || c.status === "in_progress";

  return (
    <Card title={`Keluhan · ${c.patient_name ?? "Anonim / pengunjung"}`}>
      <ErrorBanner error={loadError ?? error} />
      <dl className="mb-3 grid gap-2 text-sm md:grid-cols-3">
        <div>
          <dt className="text-slate-500">Diterima</dt>
          <dd>
            {formatDateTime(c.received_at)} · {c.received_by_name}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Kanal · Kategori</dt>
          <dd>
            {CHANNEL[c.channel] ?? c.channel} · {CATEGORY[c.category] ?? c.category}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Status</dt>
          <dd>
            {COMPLAINT_STATUS[c.status] ?? c.status}
            {c.handled_by_name && ` · ${c.handled_by_name}`}
          </dd>
        </div>
        <div className="md:col-span-3">
          <dt className="text-slate-500">Uraian</dt>
          <dd className="whitespace-pre-wrap">{c.description}</dd>
        </div>
        {c.resolution && (
          <div className="md:col-span-3">
            <dt className="text-slate-500">Penyelesaian</dt>
            <dd className="whitespace-pre-wrap">{c.resolution}</dd>
          </div>
        )}
      </dl>
      {manage && (
        <div className="mb-4 flex flex-wrap items-end gap-2">
          {c.status === "open" && <Button onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/crm/complaints/{complaint_id}/start", path))))}>Tangani</Button>}
          {openish && (
            <>
              <Field label="Penyelesaian">
                <Input aria-label="Penyelesaian" maxLength={2000} value={resolution} onChange={(e) => setResolution(e.target.value)} />
              </Field>
              <Button disabled={!resolution.trim()} onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/crm/complaints/{complaint_id}/resolve", { ...path, body: { resolution } }))))}>
                Selesaikan
              </Button>
            </>
          )}
          {c.status === "resolved" && <Button onClick={async () => done(await attempt(() => unwrap(api.POST("/api/v1/crm/complaints/{complaint_id}/close", path))))}>Tutup keluhan</Button>}
        </div>
      )}
      <h3 className="mb-2 text-sm font-semibold">Tindak lanjut</h3>
      {data.followups.length === 0 && <p className="mb-2 text-sm text-slate-500">Belum ada tindak lanjut.</p>}
      {data.followups.map((f) => (
        <div key={f.id} className="mb-2 flex flex-wrap items-center gap-3 border-b border-slate-100 pb-2 text-sm">
          <span>
            {METHOD[f.method] ?? f.method} · {formatDate(f.due_date)}
          </span>
          <Badge>{FOLLOWUP_STATUS[f.status] ?? f.status}</Badge>
          <FollowupActions f={f} onDone={done} />
        </div>
      ))}
      {manage && c.status !== "closed" && <NewComplaintFollowup complaintId={complaintId} onDone={done} />}
    </Card>
  );
}

function NewComplaintFollowup({ complaintId, onDone }: { complaintId: string; onDone: Done }) {
  const [method, setMethod] = useState<"telepon" | "whatsapp" | "kunjungan" | "email">("telepon");
  const [due, setDue] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() => unwrap(api.POST("/api/v1/crm/followups", { body: { complaint_id: complaintId, purpose: "keluhan", method, due_date: due } })));
    if (!err) setDue("");
    onDone(err);
  }
  return (
    <form onSubmit={submit} className="mt-2 flex flex-wrap items-end gap-2">
      <Field label="Metode">
        <Select aria-label="Metode tindak lanjut" value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
          {Object.entries(METHOD).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Jatuh tempo">
        <Input aria-label="Jatuh tempo tindak lanjut" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </Field>
      <Button type="submit" variant="secondary" disabled={!due}>
        Tambah tindak lanjut
      </Button>
    </form>
  );
}

function NewComplaint({ onCreated }: { onCreated: () => void }) {
  const empty = { channel: "langsung", category: "pelayanan_medis", severity: "sedang", description: "" };
  const [form, setForm] = useState(empty);
  const [encounterId, setEncounterId] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const [created, setCreated] = useState(false);
  const set = (k: keyof typeof empty) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { ...form, encounter_id: encounterId || null } as Schemas["ComplaintCreate"];
    const err = await attempt(() => unwrap(api.POST("/api/v1/crm/complaints", { body })));
    setError(err);
    setCreated(!err);
    if (!err) (setForm(empty), onCreated());
  }

  return (
    <Card title="Catat Keluhan">
      <ErrorBanner error={error} />
      {created && <p className="mb-3 text-sm text-emerald-700">Keluhan tercatat.</p>}
      <p className="mb-2 text-sm text-slate-500">Kunjungan opsional; kosongkan untuk keluhan pengunjung/anonim.</p>
      <EncounterLookup keep={() => true} value={encounterId} onChange={setEncounterId} emptyText="Tidak ada kunjungan untuk No. RM ini." />
      <form onSubmit={submit} className="mt-3 grid gap-3 md:grid-cols-3">
        <Field label="Kanal">
          <Select aria-label="Kanal" value={form.channel} onChange={set("channel")}>
            {Object.entries(CHANNEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Kategori">
          <Select aria-label="Kategori" value={form.category} onChange={set("category")}>
            {Object.entries(CATEGORY).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Tingkat">
          <Select aria-label="Tingkat" value={form.severity} onChange={set("severity")}>
            {Object.entries(SEVERITY).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        </Field>
        <div className="md:col-span-3">
          <Field label="Uraian keluhan">
            <Input aria-label="Uraian keluhan" maxLength={2000} value={form.description} onChange={set("description")} />
          </Field>
        </div>
        <div>
          <Button type="submit" disabled={!form.description.trim()}>
            Simpan keluhan
          </Button>
        </div>
      </form>
    </Card>
  );
}
