import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, ErrorBanner, Field, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { AllergyBanner } from "../safety/AllergyBanner";
import { ENCOUNTER_CLASS, ENCOUNTER_STATUS, PAYER, SEX, formatDate, formatDateTime } from "../../lib/format";

type Patient = Schemas["PatientView"];
type Encounter = Schemas["EncounterView"];
type Clinic = Schemas["ClinicView"];
type Status = Schemas["StatusChange"]["status"];

/** Cermin TRANSITIONS/STATUS_PERMISSIONS core-api hanya untuk menampilkan tombol; server tetap memutuskan. */
export const NEXT_STATUS: Record<string, Status[]> = {
  planned: ["arrived", "cancelled"],
  arrived: ["in-progress", "cancelled"],
  "in-progress": ["finished"],
};
export const STATUS_PERMS: Record<Status, string[]> = {
  planned: [],
  arrived: ["patient.register", "queue.poli.manage", "triage.write"],
  cancelled: ["patient.register", "queue.poli.manage", "triage.write"],
  "in-progress": ["rme.soap.write", "rme.cppt.write"],
  finished: ["rme.soap.write", "rme.cppt.write"],
};

const STATUS_TONE: Record<string, "slate" | "green" | "amber" | "rose" | "blue"> = {
  planned: "slate",
  arrived: "amber",
  "in-progress": "blue",
  finished: "green",
  cancelled: "rose",
};

export function PatientDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const [patient, setPatient] = useState<Patient | null>(null);
  const [encounters, setEncounters] = useState<Encounter[]>([]);
  const [error, setError] = useState<ApiFailure | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const path = { params: { path: { patient_id: id } } };
      const [p, e] = await Promise.all([
        unwrap(api.GET("/api/v1/patients/{patient_id}", path)),
        unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", path)),
      ]);
      setPatient(p);
      setEncounters(e.encounters ?? []);
    } catch (err) {
      setError(err as ApiFailure);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  async function changeStatus(encounterId: string, status: Status) {
    setError(null);
    try {
      await unwrap(
        api.POST("/api/v1/encounters/{encounter_id}/status", {
          params: { path: { encounter_id: encounterId } },
          body: { status },
        }),
      );
      await load();
    } catch (err) {
      setError(err as ApiFailure);
    }
  }

  return (
    <AppShell crumbs={[{ label: "Pendaftaran & Front-Office", to: "/pendaftaran" }, { label: patient ? patient.mrn : "Pasien" }]}>
      <ErrorBanner error={error} />
      {patient && (
        <Card title="Identitas Pasien">
          <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <Item label="No. RM" value={<span className="font-mono font-bold">{patient.mrn}</span>} />
            <Item label="Nama" value={patient.full_name} />
            <Item label="Jenis kelamin" value={SEX[patient.sex] ?? patient.sex} />
            <Item label="Tanggal lahir" value={formatDate(patient.birth_date)} />
            <Item label="NIK" value={patient.nik_masked ?? "—"} />
            <Item label="No. HP" value={patient.phone ?? "—"} />
            <Item label="Alamat" value={patient.address_line ?? "—"} />
            <Item label="Status" value={patient.is_active ? "Aktif" : "Nonaktif"} />
          </dl>
        </Card>
      )}
      {patient && <AllergyBanner patientId={patient.id} />}
      {patient && can("patient.register", "triage.write") && <NewEncounter patientId={patient.id} onCreated={load} />}
      {patient && (
        <Card title="Riwayat Kunjungan">
          {encounters.length === 0 ? (
            <p className="text-sm text-slate-600">Belum ada kunjungan.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {encounters.map((e) => (
                <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <span className="text-sm">
                    <span className="font-semibold">{ENCOUNTER_CLASS[e.encounter_class] ?? e.encounter_class}</span> ·{" "}
                    {PAYER[e.payer_type] ?? e.payer_type}
                    <span className="block text-xs text-slate-500">Mulai {formatDateTime(e.started_at)}</span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    <Badge tone={STATUS_TONE[e.status]}>{ENCOUNTER_STATUS[e.status] ?? e.status}</Badge>
                    {can("patient.read") && (
                      <Link to={`/rme/${e.id}`} className="rounded-xl bg-navy px-3 py-2 text-sm font-semibold text-white hover:bg-navy-700">
                        Buka RME
                      </Link>
                    )}
                    {(NEXT_STATUS[e.status] ?? [])
                      .filter((s) => can(...STATUS_PERMS[s]))
                      .map((s) => (
                        <Button key={s} variant={s === "cancelled" ? "danger" : "secondary"} onClick={() => void changeStatus(e.id, s)}>
                          {ENCOUNTER_STATUS[s]}
                        </Button>
                      ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </AppShell>
  );
}

function Item({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-semibold text-slate-500">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function NewEncounter({ patientId, onCreated }: { patientId: string; onCreated: () => Promise<void> }) {
  const [cls, setCls] = useState<Schemas["EncounterCreate"]["encounter_class"]>("AMB");
  const [payer, setPayer] = useState<Schemas["EncounterCreate"]["payer_type"]>("umum");
  const [clinicId, setClinicId] = useState("");
  const [clinics, setClinics] = useState<Clinic[] | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    unwrap(api.GET("/api/v1/clinics"))
      .then((r) => setClinics(r.clinics ?? []))
      .catch((err: ApiFailure) => setError(err));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await unwrap(
        api.POST("/api/v1/encounters", {
          body: { patient_id: patientId, encounter_class: cls, payer_type: payer, clinic_id: cls === "AMB" ? clinicId : null },
        }),
      );
      setClinicId("");
      await onCreated();
    } catch (err) {
      setError(err as ApiFailure);
    } finally {
      setBusy(false);
    }
  }

  const needsClinic = cls === "AMB";
  return (
    <Card title="Kunjungan Baru">
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <Field label="Jenis kunjungan">
          <Select value={cls} onChange={(e) => setCls(e.target.value as typeof cls)}>
            <option value="AMB">Rawat Jalan</option>
            <option value="EMER">IGD</option>
            <option value="IMP">Rawat Inap</option>
          </Select>
        </Field>
        <Field label="Penjamin">
          <Select value={payer} onChange={(e) => setPayer(e.target.value as typeof payer)}>
            <option value="umum">Umum</option>
            <option value="bpjs">BPJS Kesehatan</option>
            <option value="asuransi">Asuransi</option>
          </Select>
        </Field>
        {needsClinic && (
          <Field label="Poli">
            <Select value={clinicId} onChange={(e) => setClinicId(e.target.value)} disabled={!clinics?.length}>
              <option value="">{clinics?.length === 0 ? "Master poli belum diisi" : "Pilih poli"}</option>
              {clinics?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Button type="submit" disabled={busy || (needsClinic && !clinicId)}>
          {busy ? "Menyimpan…" : "Daftarkan kunjungan"}
        </Button>
      </form>
      {payer === "bpjs" && (
        <p className="mt-2 text-xs text-amber-800">Penerbitan SEP belum tersedia (integrasi BPJS belum dikonfigurasi); kunjungan tercatat tanpa SEP.</p>
      )}
      <div className="mt-2">
        <ErrorBanner error={error} />
      </div>
    </Card>
  );
}
