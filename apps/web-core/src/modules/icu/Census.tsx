import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { AdmissionDetail } from "./Flowsheet";
import { type Admission, DISPOSITION, SOURCE, VENT_MODE, nowLocal, toIso } from "./shared";

type Encounter = Schemas["EncounterView"];

/** Sensus ICU aktif (urut bed) atau riwayat pulang; klik baris membuka flowsheet. */
export function Census({ status }: { status: "active" | "discharged" }) {
  const { can } = useAuth();
  const [openId, setOpenId] = useState<string | null>(null);
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/icu/admissions", { params: { query: { status } } }))).items ?? [], [status]);
  const { data, error, reload } = useLoad(load);

  if (openId) return <AdmissionDetail id={openId} onBack={() => (setOpenId(null), void reload())} />;
  return (
    <div className="flex flex-col gap-4">
      {status === "active" && can("icu.admission.manage") && <AdmitForm onDone={() => void reload()} />}
      <Card title={status === "active" ? "Sensus ICU" : "Riwayat Pulang ICU"}>
        <ErrorBanner error={error} />
        <Table head={["Bed", "Pasien", "Asal", "Masuk", status === "active" ? "Vital terakhir" : "Keluar", "Ventilator", ""]} empty={data?.length === 0}>
          {data?.map((a) => (
            <tr key={a.id}>
              <td className="px-2 py-2 font-semibold">{a.bed_code}</td>
              <td className="px-2 py-2">
                {a.patient_name}
                <span className="block text-xs text-slate-500">No. RM {a.mrn}</span>
              </td>
              <td className="px-2 py-2">{SOURCE[a.source] ?? a.source}</td>
              <td className="px-2 py-2">{formatDateTime(a.admitted_at)}</td>
              <td className="px-2 py-2">
                {status === "active"
                  ? a.last_vital_at
                    ? formatDateTime(a.last_vital_at)
                    : <Badge tone="amber">Belum ada</Badge>
                  : `${a.discharged_at ? formatDateTime(a.discharged_at) : "-"} · ${DISPOSITION[a.disposition ?? ""] ?? ""}`}
              </td>
              <td className="px-2 py-2">{a.ventilator_mode ? <Badge tone="blue">{VENT_MODE[a.ventilator_mode] ?? a.ventilator_mode}</Badge> : "-"}</td>
              <td className="px-2 py-2">
                <Button variant="secondary" onClick={() => setOpenId(a.id)}>
                  Buka
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

/** Admisi: cari No. RM → pilih kunjungan rawat inap aktif → bed + asal. */
function AdmitForm({ onDone }: { onDone: () => void }) {
  const [mrn, setMrn] = useState("");
  const [encounters, setEncounters] = useState<Encounter[] | null>(null);
  const [encounterId, setEncounterId] = useState("");
  const [bed, setBed] = useState("");
  const [source, setSource] = useState("igd");
  const [at, setAt] = useState(nowLocal());
  const [error, setError] = useState<ApiFailure | null>(null);

  async function find(e: FormEvent) {
    e.preventDefault();
    setEncounters(null);
    setEncounterId("");
    const err = await attempt(async () => {
      const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients ?? [];
      if (!found[0]) return setEncounters([]);
      const list = (await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: found[0].id } } }))).encounters ?? [];
      setEncounters(list.filter((x) => x.encounter_class === "IMP" && (x.status === "arrived" || x.status === "in-progress")));
    });
    setError(err);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(api.POST("/api/v1/icu/admissions", { body: { encounter_id: encounterId, bed_code: bed.trim(), source: source as "igd", admitted_at: toIso(at) } })),
    );
    setError(err);
    if (!err) {
      setMrn("");
      setEncounters(null);
      setBed("");
      onDone();
    }
  }

  return (
    <Card title="Admisi ICU">
      <ErrorBanner error={error} />
      <form onSubmit={find} className="mb-3 flex flex-wrap items-end gap-2">
        <Field label="No. RM">
          <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
        </Field>
        <Button type="submit" variant="secondary" disabled={mrn.replace(/\D/g, "").length !== 8}>
          Cari kunjungan
        </Button>
      </form>
      {encounters?.length === 0 && <p className="text-sm text-slate-500">Tidak ada kunjungan rawat inap aktif untuk No. RM ini.</p>}
      {encounters && encounters.length > 0 && (
        <form onSubmit={submit} className="grid gap-3 md:grid-cols-5">
          <Field label="Kunjungan rawat inap">
            <Select aria-label="Kunjungan" value={encounterId} onChange={(e) => setEncounterId(e.target.value)} required>
              <option value="">Pilih…</option>
              {encounters.map((x) => (
                <option key={x.id} value={x.id}>
                  {formatDateTime(x.started_at)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Bed" hint="Kode, mis. ICU-01">
            <Input aria-label="Bed" value={bed} pattern="[A-Za-z0-9_.\-]{1,16}" onChange={(e) => setBed(e.target.value)} required />
          </Field>
          <Field label="Asal">
            <Select aria-label="Asal" value={source} onChange={(e) => setSource(e.target.value)}>
              {Object.entries(SOURCE).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Waktu masuk">
            <Input aria-label="Waktu masuk" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} required />
          </Field>
          <div className="flex items-end">
            <Button type="submit" disabled={!encounterId || !bed.trim()}>
              Admisi
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
