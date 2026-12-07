import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt } from "../../lib/useLoad";
import { SOAP } from "./TelemedicineModule";

type Encounter = Schemas["EncounterView"];

/** Cari No. RM → pilih kunjungan aktif → jadwalkan telekonsultasi (dokter sesi = pengguna). */
export function NewSession() {
  const { can } = useAuth();
  const [mrn, setMrn] = useState("");
  const [encounters, setEncounters] = useState<Encounter[] | null>(null);
  const [encounterId, setEncounterId] = useState("");
  const [when, setWhen] = useState("");
  const [complaint, setComplaint] = useState("");
  const [created, setCreated] = useState(false);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function find(e: FormEvent) {
    e.preventDefault();
    setEncounters(null);
    setEncounterId("");
    const err = await attempt(async () => {
      const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients ?? [];
      if (!found[0]) return setEncounters([]);
      const list = (await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: found[0].id } } }))).encounters ?? [];
      setEncounters(list.filter((x) => x.status === "arrived" || x.status === "in-progress"));
    });
    setError(err);
  }

  async function schedule(e: FormEvent) {
    e.preventDefault();
    const body = { encounter_id: encounterId, scheduled_at: new Date(when).toISOString(), chief_complaint: complaint.trim() || null };
    const err = await attempt(() => unwrap(api.POST("/api/v1/telemedicine/sessions", { body })));
    setError(err);
    setCreated(!err);
  }

  return (
    <Card title="Jadwalkan Telekonsultasi">
      <ErrorBanner error={error} />
      {created && <p className="mb-3 text-sm text-emerald-700">Sesi terjadwal. Buka tab Sesi Telekonsultasi untuk memulai.</p>}
      <form onSubmit={find} className="mb-3 flex flex-wrap items-end gap-2">
        <Field label="No. RM">
          <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
        </Field>
        <Button type="submit" variant="secondary" disabled={mrn.replace(/\D/g, "").length !== 8}>
          Cari kunjungan
        </Button>
      </form>
      {encounters?.length === 0 && <p className="text-sm text-slate-500">Tidak ada kunjungan aktif untuk No. RM ini.</p>}
      {encounters && encounters.length > 0 && (
        <form onSubmit={schedule} className="grid gap-3 md:grid-cols-3">
          <Field label="Kunjungan aktif">
            <Select aria-label="Kunjungan" value={encounterId} onChange={(e) => setEncounterId(e.target.value)}>
              <option value="">Pilih…</option>
              {encounters.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.encounter_class} · {formatDateTime(x.started_at)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Jadwal">
            <Input aria-label="Jadwal sesi" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
          </Field>
          <Field label="Keluhan utama">
            <Input aria-label="Keluhan utama" maxLength={500} value={complaint} onChange={(e) => setComplaint(e.target.value)} />
          </Field>
          <div>
            <Button type="submit" disabled={!can(SOAP) || !encounterId || !when}>
              Jadwalkan sesi
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
