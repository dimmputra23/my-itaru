import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { EncounterLookup, FOLLOWUP_STATUS, MANAGE, METHOD, PURPOSE } from "./CrmModule";

type Followup = Schemas["FollowupView"];
type Filter = "planned" | "done" | "cancelled";

/** Aksi tindak lanjut terjadwal: selesai (hasil) atau batal (alasan). */
export function FollowupActions({ f, onDone }: { f: Followup; onDone: (err: ApiFailure | null) => void }) {
  const { can } = useAuth();
  const [outcome, setOutcome] = useState("tercapai");
  const [note, setNote] = useState("");
  if (f.status !== "planned" || !can(MANAGE)) return <span className="text-xs text-slate-500">{f.outcome === "tercapai" ? "Tercapai" : f.outcome === "tidak_tercapai" ? "Tidak tercapai" : (f.notes ?? "")}</span>;
  const path = { params: { path: { followup_id: f.id } } };
  return (
    <div className="flex flex-wrap items-end gap-2">
      <Select aria-label="Hasil tindak lanjut" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
        <option value="tercapai">Tercapai</option>
        <option value="tidak_tercapai">Tidak tercapai</option>
      </Select>
      <Input aria-label="Catatan / alasan" placeholder="Catatan / alasan batal" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      <Button
        onClick={async () =>
          onDone(await attempt(() => unwrap(api.POST("/api/v1/crm/followups/{followup_id}/complete", { ...path, body: { outcome: outcome as "tercapai" | "tidak_tercapai", notes: note.trim() || null } }))))
        }
      >
        Selesai
      </Button>
      <Button variant="secondary" disabled={!note.trim()} onClick={async () => onDone(await attempt(() => unwrap(api.POST("/api/v1/crm/followups/{followup_id}/cancel", { ...path, body: { reason: note } }))))}>
        Batal
      </Button>
    </div>
  );
}

/** Daftar tindak lanjut per status + jadwalkan tindak lanjut pasca-kunjungan. */
export function Followups() {
  const { can } = useAuth();
  const [filter, setFilter] = useState<Filter>("planned");
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/crm/followups", { params: { query: { status: filter } } })), [filter]);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Tindak Lanjut"
        actions={
          <Select aria-label="Filter tindak lanjut" value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
            {Object.entries(FOLLOWUP_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        }
      >
        <ErrorBanner error={loadError ?? error} />
        <Table head={["Pasien", "Tujuan", "Metode", "Jatuh tempo", "Status", ""]} empty={data?.length === 0}>
          {data?.map((f) => (
            <tr key={f.id}>
              <td className="px-2 py-2">
                {f.patient_name ?? "Anonim"}
                {f.mrn && <span className="block text-xs text-slate-500">{f.mrn}</span>}
              </td>
              <td className="px-2 py-2">{PURPOSE[f.purpose] ?? f.purpose}</td>
              <td className="px-2 py-2">{METHOD[f.method] ?? f.method}</td>
              <td className="px-2 py-2">{formatDate(f.due_date)}</td>
              <td className="px-2 py-2">
                <Badge>{FOLLOWUP_STATUS[f.status] ?? f.status}</Badge>
              </td>
              <td className="px-2 py-2">
                <FollowupActions f={f} onDone={done} />
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {can(MANAGE) && <NewVisitFollowup onDone={done} />}
    </div>
  );
}

function NewVisitFollowup({ onDone }: { onDone: (err: ApiFailure | null) => void }) {
  const [encounterId, setEncounterId] = useState("");
  const [purpose, setPurpose] = useState<"pasca_rawat" | "kontrol" | "lainnya">("pasca_rawat");
  const [method, setMethod] = useState<"telepon" | "whatsapp" | "kunjungan" | "email">("telepon");
  const [due, setDue] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() => unwrap(api.POST("/api/v1/crm/followups", { body: { encounter_id: encounterId, purpose, method, due_date: due } })));
    if (!err) setDue("");
    onDone(err);
  }

  return (
    <Card title="Jadwalkan Tindak Lanjut Kunjungan">
      <EncounterLookup keep={() => true} value={encounterId} onChange={setEncounterId} emptyText="Tidak ada kunjungan untuk No. RM ini." />
      {encounterId && (
        <form onSubmit={submit} className="mt-3 grid gap-3 md:grid-cols-4">
          <Field label="Tujuan">
            <Select aria-label="Tujuan" value={purpose} onChange={(e) => setPurpose(e.target.value as typeof purpose)}>
              <option value="pasca_rawat">Pasca-rawat</option>
              <option value="kontrol">Pengingat kontrol</option>
              <option value="lainnya">Lainnya</option>
            </Select>
          </Field>
          <Field label="Metode">
            <Select aria-label="Metode" value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
              {Object.entries(METHOD).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Jatuh tempo">
            <Input aria-label="Jatuh tempo" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          </Field>
          <div className="flex items-end">
            <Button type="submit" disabled={!due}>
              Jadwalkan
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
