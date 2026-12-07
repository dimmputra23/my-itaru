import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { PatientLookup, QUEUE, REGISTER } from "./PortalModule";

const STATUS: Record<string, string> = { booked: "Terjadwal", checked_in: "Sudah check-in", cancelled: "Dibatalkan", no_show: "Tidak hadir" };
const STATUS_TONE: Record<string, "blue" | "green" | "slate" | "rose"> = { booked: "blue", checked_in: "green", cancelled: "slate", no_show: "rose" };
const CHANNEL: Record<string, string> = { loket: "Loket", telepon: "Telepon", whatsapp: "WhatsApp" };
const hhmm = (t: string) => t.slice(0, 5);

type Appointment = Schemas["PortalAppointmentView"];

/** Antrean booking per tanggal + check-in (manual / pindai kartu) + booking baru. */
export function Bookings() {
  const { can } = useAuth();
  const [on, setOn] = useState("");
  const load = useCallback(() => unwrap(api.GET("/api/v1/portal/appointments", { params: { query: on ? { on } : {} } })), [on]);
  const { data, error, reload } = useLoad(load);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const [open, setOpen] = useState<{ id: string; kind: "cancel" | "intake" } | null>(null);

  async function run(fn: () => Promise<unknown>) {
    const err = await attempt(fn);
    setActionError(err);
    if (!err) (setOpen(null), void reload());
  }
  const path = (b: Appointment) => ({ params: { path: { appointment_id: b.id } } });

  return (
    <div className="flex flex-col gap-4">
      {can(REGISTER) && <CardCheckin onDone={() => void reload()} />}
      <Card
        title="Antrean Booking"
        actions={
          <Field label="Tanggal">
            <Input aria-label="Tanggal booking" type="date" value={on} onChange={(e) => setOn(e.target.value)} />
          </Field>
        }
      >
        <ErrorBanner error={error ?? actionError} />
        <Table head={["Jam", "Poli · Dokter", "No.", "Pasien", "Kanal", "Status", "Aksi"]} empty={data?.length === 0}>
          {data?.map((b) => (
            <tr key={b.id} className="align-top">
              <td className="px-2 py-2">
                {hhmm(b.start_time)}–{hhmm(b.end_time)}
              </td>
              <td className="px-2 py-2">
                {b.clinic_name}
                <span className="block text-xs text-slate-500">{b.doctor_name}</span>
              </td>
              <td className="px-2 py-2 font-semibold">{b.queue_number}</td>
              <td className="px-2 py-2">
                {b.patient_name}
                <span className="block text-xs text-slate-500">
                  {b.mrn} · {b.payer_type.toUpperCase()}
                </span>
              </td>
              <td className="px-2 py-2">{CHANNEL[b.channel] ?? b.channel}</td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[b.status]}>{STATUS[b.status] ?? b.status}</Badge>
                {b.has_intake && <span className="block text-xs text-slate-500">Intake terisi</span>}
                {b.cancel_reason && <span className="block text-xs text-slate-500">{b.cancel_reason}</span>}
              </td>
              <td className="px-2 py-2">
                <div className="flex flex-wrap gap-1">
                  {b.status === "booked" && can(REGISTER) && (
                    <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/portal/appointments/{appointment_id}/check-in", path(b))))}>
                      Check-in
                    </Button>
                  )}
                  {b.status === "booked" && can(REGISTER, QUEUE) && (
                    <>
                      <Button variant="secondary" onClick={() => setOpen({ id: b.id, kind: "cancel" })}>
                        Batal
                      </Button>
                      <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/portal/appointments/{appointment_id}/no-show", path(b))))}>
                        Tidak hadir
                      </Button>
                    </>
                  )}
                  {!b.has_intake && (b.status === "booked" || b.status === "checked_in") && can(REGISTER, "triage.write") && (
                    <Button variant="secondary" onClick={() => setOpen({ id: b.id, kind: "intake" })}>
                      Isi intake
                    </Button>
                  )}
                </div>
                {open?.id === b.id && open.kind === "cancel" && (
                  <CancelForm onSubmit={(reason) => run(() => unwrap(api.POST("/api/v1/portal/appointments/{appointment_id}/cancel", { ...path(b), body: { reason } })))} />
                )}
                {open?.id === b.id && open.kind === "intake" && (
                  <IntakeForm onSubmit={(body) => run(() => unwrap(api.POST("/api/v1/portal/appointments/{appointment_id}/intake", { ...path(b), body })))} />
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {can(REGISTER) && <NewBooking onCreated={() => void reload()} />}
    </div>
  );
}

function CardCheckin({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const [done, setDone] = useState<Appointment | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setDone(null);
    const err = await attempt(async () => setDone(await unwrap(api.POST("/api/v1/portal/check-in", { body: { card_token: token.trim() } }))));
    setError(err);
    if (!err) (setToken(""), onDone());
  }

  return (
    <Card title="Check-in Pindai Kartu">
      <ErrorBanner error={error} />
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <Field label="Kode kartu (QR)">
          <Input aria-label="Kode kartu pasien" autoComplete="off" maxLength={64} value={token} onChange={(e) => setToken(e.target.value)} />
        </Field>
        <Button type="submit" disabled={!token.trim()}>
          Check-in
        </Button>
      </form>
      {done && (
        <p className="mt-2 text-sm text-green-700">
          {done.patient_name} — {done.clinic_name}, antrean {done.queue_number}. Kunjungan dibuat.
        </p>
      )}
    </Card>
  );
}

function CancelForm({ onSubmit }: { onSubmit: (reason: string) => Promise<void> }) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="mt-2 flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void onSubmit(reason.trim());
      }}
    >
      <Field label="Alasan batal">
        <Input aria-label="Alasan batal" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Button type="submit" disabled={!reason.trim()}>
        Simpan
      </Button>
    </form>
  );
}

function IntakeForm({ onSubmit }: { onSubmit: (body: Schemas["PortalIntakeCreate"]) => Promise<void> }) {
  const [complaint, setComplaint] = useState("");
  const [days, setDays] = useState("");
  const [allergies, setAllergies] = useState("");
  const [meds, setMeds] = useState("");
  return (
    <form
      className="mt-2 grid gap-2 md:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        void onSubmit({ chief_complaint: complaint.trim(), symptom_days: days === "" ? null : Number(days), allergies: allergies.trim() || null, current_medications: meds.trim() || null });
      }}
    >
      <Field label="Keluhan utama">
        <Input aria-label="Keluhan utama" maxLength={1000} value={complaint} onChange={(e) => setComplaint(e.target.value)} />
      </Field>
      <Field label="Lama keluhan (hari)">
        <Input aria-label="Lama keluhan" type="number" min={0} value={days} onChange={(e) => setDays(e.target.value)} />
      </Field>
      <Field label="Alergi">
        <Input aria-label="Alergi" maxLength={500} value={allergies} onChange={(e) => setAllergies(e.target.value)} />
      </Field>
      <Field label="Obat yang sedang diminum">
        <Input aria-label="Obat saat ini" maxLength={1000} value={meds} onChange={(e) => setMeds(e.target.value)} />
      </Field>
      <div>
        <Button type="submit" disabled={!complaint.trim()}>
          Simpan intake
        </Button>
      </div>
    </form>
  );
}

type BookingBody = Schemas["PortalAppointmentCreate"];
/** Hari ISO (1=Senin … 7=Minggu) dari "YYYY-MM-DD". */
const isoWeekday = (d: string) => new Date(`${d}T00:00:00Z`).getUTCDay() || 7;

function NewBooking({ onCreated }: { onCreated: () => void }) {
  const [patient, setPatient] = useState<Schemas["PatientView"] | null | undefined>(undefined);
  const [date, setDate] = useState("");
  const [schedules, setSchedules] = useState<Schemas["ScheduleView"][] | null>(null);
  const [scheduleId, setScheduleId] = useState("");
  const [channel, setChannel] = useState<BookingBody["channel"]>("loket");
  const [payer, setPayer] = useState<BookingBody["payer_type"]>("umum");
  const [error, setError] = useState<ApiFailure | null>(null);

  async function pickDate(d: string) {
    setDate(d);
    setScheduleId("");
    setSchedules(null);
    if (!d) return;
    setError(
      await attempt(async () => {
        const items = (await unwrap(api.GET("/api/v1/hr/doctor-schedules", { params: { query: { on: d } } }))).items ?? [];
        setSchedules(items.filter((s) => s.weekday === isoWeekday(d)));
      }),
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { patient_id: patient!.id, doctor_schedule_id: scheduleId, appointment_date: date, channel, payer_type: payer };
    const err = await attempt(() => unwrap(api.POST("/api/v1/portal/appointments", { body })));
    setError(err);
    if (!err) (setPatient(undefined), setScheduleId(""), onCreated());
  }

  return (
    <Card title="Booking Baru">
      <div className="flex flex-col gap-3">
        <PatientLookup onFound={setPatient} />
        <ErrorBanner error={error} />
        {patient === null && <p className="text-sm text-slate-500">Pasien tidak ditemukan.</p>}
        {patient && (
          <form onSubmit={submit} className="grid gap-3 md:grid-cols-3">
            <p className="text-sm md:col-span-3">
              {patient.full_name} ({patient.mrn})
            </p>
            <Field label="Tanggal kunjungan">
              <Input aria-label="Tanggal kunjungan" type="date" value={date} onChange={(e) => void pickDate(e.target.value)} />
            </Field>
            <Field label="Jadwal dokter">
              <Select aria-label="Jadwal dokter" value={scheduleId} onChange={(e) => setScheduleId(e.target.value)} disabled={!schedules?.length}>
                <option value="">{schedules?.length === 0 ? "Tidak ada jadwal" : "Pilih…"}</option>
                {schedules?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.clinic_name} · {s.doctor_name} · {hhmm(s.start_time)}–{hhmm(s.end_time)}
                    {s.quota != null ? ` · kuota ${s.quota}` : ""}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Kanal">
              <Select aria-label="Kanal booking" value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
                {Object.entries(CHANNEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Penjamin">
              <Select aria-label="Penjamin" value={payer} onChange={(e) => setPayer(e.target.value as typeof payer)}>
                <option value="umum">Umum</option>
                <option value="bpjs">BPJS</option>
                <option value="asuransi">Asuransi</option>
              </Select>
            </Field>
            <div className="self-end">
              <Button type="submit" disabled={!scheduleId}>
                Simpan booking
              </Button>
            </div>
          </form>
        )}
      </div>
    </Card>
  );
}
