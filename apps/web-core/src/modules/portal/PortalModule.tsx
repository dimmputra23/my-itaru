import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { CalendarCheck, HeartPulse, IdCard, Smartphone } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { EncounterLookup } from "../crm/CrmModule";
import { Table } from "../hr/shared";
import { Bookings } from "./Bookings";

export const REGISTER = "patient.register";
export const QUEUE = "queue.poli.manage";
const RECOVERY_WRITE = ["nursing.care.write", "crm.manage"];
export const PORTAL_PERMISSIONS = [REGISTER, QUEUE, "patient.read", "triage.write", ...RECOVERY_WRITE];

const CONDITION: Record<string, string> = { membaik: "Membaik", sama: "Sama", memburuk: "Memburuk" };
const CONDITION_TONE: Record<string, "green" | "slate" | "rose"> = { membaik: "green", sama: "slate", memburuk: "rose" };
const ADHERENCE: Record<string, string> = { teratur: "Teratur", terlewat: "Ada yang terlewat", berhenti: "Berhenti", tidak_ada_obat: "Tidak ada obat" };

type Patient = Schemas["PatientView"];

/** Cari pasien lewat No. RM; `onFound(null)` bila tidak ada. */
export function PatientLookup({ onFound }: { onFound: (p: Patient | null) => void }) {
  const [mrn, setMrn] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const digits = mrn.replace(/\D/g, "");

  async function find(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(async () => {
      const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: digits } }))).patients ?? [];
      onFound(found[0] ?? null);
    });
    setError(err);
  }

  return (
    <form onSubmit={find} className="flex flex-wrap items-end gap-2">
      <ErrorBanner error={error} />
      <Field label="No. RM">
        <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
      </Field>
      <Button type="submit" variant="secondary" disabled={digits.length !== 8}>
        Cari pasien
      </Button>
    </form>
  );
}

/** Akun portal & kartu digital: dibuat petugas setelah verifikasi identitas di loket. */
function Accounts() {
  const [patient, setPatient] = useState<Patient | null | undefined>(undefined);
  const [account, setAccount] = useState<Schemas["PortalAccountView"] | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function load(p: Patient | null) {
    setPatient(p);
    setAccount(null);
    setError(null);
    if (!p) return;
    const res = await api.GET("/api/v1/portal/accounts/by-patient/{patient_id}", { params: { path: { patient_id: p.id } } });
    if (res.response.status === 404) return;
    setError(await attempt(async () => setAccount(await unwrap(Promise.resolve(res)))));
  }

  async function run(fn: () => Promise<Schemas["PortalAccountView"]>) {
    setError(await attempt(async () => setAccount(await fn())));
  }

  const create = () => run(() => unwrap(api.POST("/api/v1/portal/accounts", { body: { patient_id: patient!.id } })));
  const act = (action: "suspend" | "activate" | "reissue-card") =>
    run(() => unwrap(api.POST("/api/v1/portal/accounts/{account_id}/{action}", { params: { path: { account_id: account!.id, action } } })));

  return (
    <Card title="Akun Portal & Kartu Digital">
      <div className="flex flex-col gap-3">
        <PatientLookup onFound={(p) => void load(p)} />
        <ErrorBanner error={error} />
        {patient === null && <p className="text-sm text-slate-500">Pasien tidak ditemukan.</p>}
        {patient && !account && (
          <div className="flex items-center gap-3 text-sm">
            <span>
              {patient.full_name} ({patient.mrn}) belum punya akun portal.
            </span>
            <Button onClick={() => void create()}>Buat akun (identitas terverifikasi)</Button>
          </div>
        )}
        {account && (
          <dl className="grid gap-3 text-sm md:grid-cols-3">
            <div>
              <dt className="text-slate-500">Pasien</dt>
              <dd>
                {account.patient_name} ({account.mrn})
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Status</dt>
              <dd>
                <Badge tone={account.status === "active" ? "green" : "rose"}>{account.status === "active" ? "Aktif" : "Dibekukan"}</Badge>
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Diverifikasi</dt>
              <dd>
                {account.verified_by_name} · {formatDateTime(account.verified_at)}
              </dd>
            </div>
            <div className="md:col-span-3">
              <dt className="text-slate-500">Kode kartu (isi QR)</dt>
              <dd className="break-all font-mono text-xs">{account.card_token}</dd>
            </div>
            <div className="flex gap-2 md:col-span-3">
              {account.status === "active" ? (
                <Button variant="secondary" onClick={() => void act("suspend")}>
                  Bekukan
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => void act("activate")}>
                  Aktifkan
                </Button>
              )}
              <Button variant="secondary" onClick={() => void act("reissue-card")}>
                Terbitkan ulang kartu
              </Button>
            </div>
          </dl>
        )}
        <p className="text-xs text-slate-500">Login pasien (OTP WhatsApp) dan aplikasi pasien menyusul (ADR-0026).</p>
      </div>
    </Card>
  );
}

/** Pemantauan pemulihan pasca-kunjungan; `memburuk` di atas. */
function Recovery() {
  const { can } = useAuth();
  const load = useCallback(() => unwrap(api.GET("/api/v1/portal/recovery-checkins")), []);
  const { data, error, reload } = useLoad(load);

  return (
    <div className="flex flex-col gap-4">
      <Card title="Recovery Check-in 7 Hari Terakhir">
        <ErrorBanner error={error} />
        <Table head={["Waktu", "Pasien", "Kondisi", "Nyeri", "Kepatuhan obat", "Catatan"]} empty={data?.length === 0}>
          {data?.map((r) => (
            <tr key={r.id}>
              <td className="px-2 py-2">{formatDateTime(r.recorded_at)}</td>
              <td className="px-2 py-2">
                {r.patient_name}
                <span className="block text-xs text-slate-500">{r.mrn}</span>
              </td>
              <td className="px-2 py-2">
                <Badge tone={CONDITION_TONE[r.condition]}>{CONDITION[r.condition] ?? r.condition}</Badge>
              </td>
              <td className="px-2 py-2">{r.pain_score ?? "—"}</td>
              <td className="px-2 py-2">{ADHERENCE[r.medication_adherence] ?? r.medication_adherence}</td>
              <td className="px-2 py-2">{r.note ?? ""}</td>
            </tr>
          ))}
        </Table>
      </Card>
      {can(...RECOVERY_WRITE) && <NewRecovery onCreated={() => void reload()} />}
    </div>
  );
}

type RecoveryBody = Schemas["RecoveryCheckinCreate"];

function NewRecovery({ onCreated }: { onCreated: () => void }) {
  const [encounterId, setEncounterId] = useState("");
  const [condition, setCondition] = useState<RecoveryBody["condition"]>("membaik");
  const [pain, setPain] = useState("");
  const [adherence, setAdherence] = useState<RecoveryBody["medication_adherence"]>("teratur");
  const [channel, setChannel] = useState<RecoveryBody["channel"]>("telepon");
  const [note, setNote] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { encounter_id: encounterId, condition, pain_score: pain === "" ? null : Number(pain), medication_adherence: adherence, channel, note: note.trim() || null };
    const err = await attempt(() => unwrap(api.POST("/api/v1/portal/recovery-checkins", { body })));
    setError(err);
    if (!err) (setEncounterId(""), setNote(""), setPain(""), onCreated());
  }

  return (
    <Card title="Catat Recovery Check-in">
      <ErrorBanner error={error} />
      <EncounterLookup keep={(x) => x.status === "finished"} value={encounterId} onChange={setEncounterId} emptyText="Tidak ada kunjungan selesai untuk No. RM ini." />
      {encounterId && (
        <form onSubmit={submit} className="mt-3 grid gap-3 md:grid-cols-3">
          <Field label="Kondisi">
            <Select aria-label="Kondisi" value={condition} onChange={(e) => setCondition(e.target.value as typeof condition)}>
              {Object.entries(CONDITION).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Nyeri (0–10)">
            <Input aria-label="Skala nyeri" type="number" min={0} max={10} value={pain} onChange={(e) => setPain(e.target.value)} />
          </Field>
          <Field label="Kepatuhan obat">
            <Select aria-label="Kepatuhan obat" value={adherence} onChange={(e) => setAdherence(e.target.value as typeof adherence)}>
              {Object.entries(ADHERENCE).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Kanal">
            <Select aria-label="Kanal check-in" value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
              <option value="telepon">Telepon</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="kunjungan">Kunjungan</option>
            </Select>
          </Field>
          <Field label="Catatan">
            <Input aria-label="Catatan pemulihan" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="self-end">
            <Button type="submit">Simpan check-in</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

const TITLE = "Portal Pasien";

export function PortalModule() {
  const tabs = [
    { label: "Booking & Check-in", icon: CalendarCheck },
    { label: "Akun & Kartu", icon: IdCard },
    { label: "Pemulihan", icon: HeartPulse },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Pelayanan" icon={Smartphone} tabs={tabs}>
        {(tab) => (tab === "Akun & Kartu" ? <Accounts /> : tab === "Pemulihan" ? <Recovery /> : <Bookings />)}
      </ModuleLayout>
    </AppShell>
  );
}
