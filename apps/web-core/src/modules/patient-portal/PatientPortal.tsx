import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { CalendarPlus, ClipboardList, FileText, LogOut, Printer, Receipt } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { ENCOUNTER_CLASS, formatDate, formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";

/** Portal pasien (B8, ADR-0040): sesi OTP WhatsApp di security-edge, data milik sendiri saja. */

type Appointment = Schemas["PortalAppointmentView"];
type Resume = Schemas["PatientResume"];

const STATUS: Record<string, [string, "blue" | "green" | "slate" | "rose"]> = {
  booked: ["Terjadwal", "blue"],
  checked_in: ["Sudah check-in", "green"],
  cancelled: ["Dibatalkan", "slate"],
  no_show: ["Tidak hadir", "rose"],
};
const PAYER: Record<string, string> = { umum: "Umum", bpjs: "BPJS", asuransi: "Asuransi" };
const hhmm = (t: string) => t.slice(0, 5);
const todayJakarta = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Jakarta" });

function Shell({ children, onLogout }: { children: React.ReactNode; onLogout?: () => void }) {
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-navy text-white print:hidden">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-2 px-4 py-3">
          <div>
            <p className="text-lg font-extrabold">
              <span className="rounded-lg bg-gold px-2 py-0.5 text-navy">MY</span>ITARU
            </p>
            <p className="text-xs text-white/70">Portal Pasien</p>
          </div>
          {onLogout && (
            <Button variant="secondary" onClick={onLogout}>
              <LogOut size={16} /> Keluar
            </Button>
          )}
        </div>
      </header>
      <main className="mx-auto flex max-w-3xl flex-col gap-4 p-4">{children}</main>
    </div>
  );
}

// ---------- masuk ----------

function Login({ onDone }: { onDone: () => void }) {
  const [mrn, setMrn] = useState("");
  const [birth, setBirth] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(await attempt(action));
    setBusy(false);
  }

  const requestOtp = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const r = await unwrap(api.POST("/portal/auth/otp", { body: { medical_record_no: mrn, birth_date: birth } }));
      setChallenge(r.challenge_id);
      setCode("");
    });
  };
  const verify = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await unwrap(api.POST("/portal/auth/verify", { body: { challenge_id: challenge ?? "", code } }));
      onDone();
    });
  };

  return (
    <Card title="Masuk Portal Pasien">
      <ErrorBanner error={error} />
      {challenge === null ? (
        <form onSubmit={requestOtp} className="mt-2 flex flex-col gap-3">
          <Field label="No. Rekam Medis" hint="8 digit, tertera di kartu berobat.">
            <Input inputMode="numeric" maxLength={8} value={mrn} onChange={(e) => setMrn(e.target.value.replace(/\D/g, ""))} />
          </Field>
          <Field label="Tanggal lahir">
            <Input type="date" value={birth} onChange={(e) => setBirth(e.target.value)} />
          </Field>
          <Button type="submit" disabled={busy || mrn.length !== 8 || !birth}>
            Kirim kode lewat WhatsApp
          </Button>
          <p className="text-xs text-slate-500">
            Kode dikirim ke nomor HP yang terdaftar di loket. Belum punya akun portal? Minta petugas pendaftaran.
          </p>
        </form>
      ) : (
        <form onSubmit={verify} className="mt-2 flex flex-col gap-3">
          <p className="text-sm text-slate-600">
            Bila data cocok, kode 6 digit telah dikirim ke WhatsApp Anda (berlaku 5 menit). Bila tidak menerima, tunggu
            beberapa menit sebelum meminta ulang.
          </p>
          <Field label="Kode OTP">
            <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
          </Field>
          <Button type="submit" disabled={busy || code.length !== 6}>
            Masuk
          </Button>
          <Button variant="secondary" onClick={() => setChallenge(null)}>
            Ubah data / minta kode baru
          </Button>
        </form>
      )}
    </Card>
  );
}

// ---------- booking ----------

function NewBooking({ onBooked }: { onBooked: () => void }) {
  const [on, setOn] = useState(todayJakarta());
  const [slot, setSlot] = useState("");
  const [payer, setPayer] = useState<"umum" | "bpjs" | "asuransi">("umum");
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(
    () => unwrap(api.GET("/api/v1/patient/schedules", { params: { query: { on } } })),
    [on],
  );
  const slots = useLoad(load);

  async function book(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(api.POST("/api/v1/patient/appointments", { body: { doctor_schedule_id: slot, appointment_date: on, payer_type: payer } })),
    );
    setError(err);
    if (!err) {
      setSlot("");
      onBooked();
    }
  }

  return (
    <Card title="Buat booking poli">
      <form onSubmit={book} className="flex flex-col gap-3">
        <ErrorBanner error={error ?? slots.error} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Tanggal kunjungan">
            <Input type="date" min={todayJakarta()} value={on} onChange={(e) => { setOn(e.target.value); setSlot(""); }} />
          </Field>
          <Field label="Penjamin" hint="BPJS/asuransi diverifikasi petugas saat check-in.">
            <Select value={payer} onChange={(e) => setPayer(e.target.value as typeof payer)}>
              {Object.entries(PAYER).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </Select>
          </Field>
        </div>
        {slots.data?.length === 0 && <p className="text-sm text-slate-500">Tidak ada jadwal dokter pada tanggal ini.</p>}
        <div className="grid gap-2">
          {slots.data?.map((s) => {
            const full = s.quota !== null && s.booked >= s.quota;
            return (
              <label
                key={s.doctor_schedule_id}
                className={`flex cursor-pointer items-center justify-between gap-2 rounded-xl border p-3 text-sm ${slot === s.doctor_schedule_id ? "border-navy bg-navy/5" : "border-slate-200"} ${full ? "opacity-50" : ""}`}
              >
                <span className="flex items-center gap-2">
                  <input type="radio" name="slot" disabled={full} checked={slot === s.doctor_schedule_id} onChange={() => setSlot(s.doctor_schedule_id)} />
                  <span>
                    <span className="block font-semibold text-slate-900">{s.clinic_name}</span>
                    <span className="text-slate-600">{s.doctor_name} · {hhmm(s.start_time)}–{hhmm(s.end_time)}</span>
                  </span>
                </span>
                <Badge tone={full ? "rose" : "green"}>{s.quota === null ? `${s.booked} terdaftar` : full ? "Penuh" : `Sisa ${s.quota - s.booked}`}</Badge>
              </label>
            );
          })}
        </div>
        <Button type="submit" disabled={!slot}>
          <CalendarPlus size={16} /> Booking
        </Button>
      </form>
    </Card>
  );
}

function IntakeForm({ appointment, onSaved }: { appointment: Appointment; onSaved: () => void }) {
  const [complaint, setComplaint] = useState("");
  const [days, setDays] = useState("");
  const [allergies, setAllergies] = useState("");
  const [meds, setMeds] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/patient/appointments/{appointment_id}/intake", {
          params: { path: { appointment_id: appointment.id } },
          body: {
            chief_complaint: complaint,
            symptom_days: days === "" ? null : Number(days),
            allergies: allergies || null,
            current_medications: meds || null,
          },
        }),
      ),
    );
    setError(err);
    if (!err) onSaved();
  }

  return (
    <form onSubmit={save} className="mt-3 flex flex-col gap-3 rounded-xl bg-slate-50 p-3">
      <ErrorBanner error={error} />
      <p className="text-xs text-slate-500">Keluhan awal hanya bisa dikirim sekali dan dibaca perawat/dokter.</p>
      <Field label="Keluhan utama">
        <textarea className="rounded-xl border border-slate-300 px-3 py-2 text-sm" rows={3} maxLength={1000} value={complaint} onChange={(e) => setComplaint(e.target.value)} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Sudah berapa hari?">
          <Input type="number" min={0} max={3650} value={days} onChange={(e) => setDays(e.target.value)} />
        </Field>
        <Field label="Alergi (bila ada)">
          <Input maxLength={500} value={allergies} onChange={(e) => setAllergies(e.target.value)} />
        </Field>
      </div>
      <Field label="Obat yang sedang diminum">
        <Input maxLength={1000} value={meds} onChange={(e) => setMeds(e.target.value)} />
      </Field>
      <Button type="submit" disabled={!complaint.trim()}>Kirim keluhan awal</Button>
    </form>
  );
}

function AppointmentCard({ a, onChange }: { a: Appointment; onChange: () => void }) {
  const [open, setOpen] = useState<"intake" | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const [status, tone] = STATUS[a.status] ?? [a.status, "slate"];
  const path = { params: { path: { appointment_id: a.id } } };

  async function act(action: () => Promise<unknown>) {
    const err = await attempt(action);
    setError(err);
    if (!err) onChange();
  }
  const cancel = () => {
    const reason = window.prompt("Alasan pembatalan:")?.trim();
    if (reason) void act(() => unwrap(api.POST("/api/v1/patient/appointments/{appointment_id}/cancel", { ...path, body: { reason } })));
  };

  return (
    <li className="rounded-xl border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-semibold text-slate-900">{a.clinic_name} · {a.doctor_name}</p>
          <p className="text-sm text-slate-600">
            {formatDate(a.appointment_date)} · {hhmm(a.start_time)}–{hhmm(a.end_time)} · {PAYER[a.payer_type] ?? a.payer_type}
          </p>
        </div>
        <div className="text-right">
          <Badge tone={tone}>{status}</Badge>
          <p className="mt-1 text-2xl font-extrabold text-navy">No. {a.queue_number}</p>
        </div>
      </div>
      <ErrorBanner error={error} />
      {a.status === "booked" && (
        <div className="mt-2 flex flex-wrap gap-2">
          {a.appointment_date === todayJakarta() && (
            <Button onClick={() => void act(() => unwrap(api.POST("/api/v1/patient/appointments/{appointment_id}/check-in", path)))}>
              Check-in sekarang
            </Button>
          )}
          {!a.has_intake && (
            <Button variant="secondary" onClick={() => setOpen(open ? null : "intake")}>
              <ClipboardList size={16} /> Isi keluhan awal
            </Button>
          )}
          <Button variant="secondary" onClick={cancel}>Batalkan</Button>
        </div>
      )}
      {a.has_intake && <p className="mt-2 text-xs text-emerald-700">Keluhan awal sudah dikirim.</p>}
      {a.status === "booked" && a.appointment_date === todayJakarta() && (
        <p className="mt-2 text-xs text-slate-500">Check-in mandiri dibuka 60 menit sebelum jam praktik.</p>
      )}
      {open === "intake" && <IntakeForm appointment={a} onSaved={() => { setOpen(null); onChange(); }} />}
    </li>
  );
}

function Bookings() {
  const load = useCallback(() => unwrap(api.GET("/api/v1/patient/appointments")), []);
  const list = useLoad(load);
  return (
    <>
      <NewBooking onBooked={() => void list.reload()} />
      <Card title="Booking saya">
        <ErrorBanner error={list.error} />
        {list.data?.length === 0 && <p className="text-sm text-slate-500">Belum ada booking.</p>}
        <ul className="flex flex-col gap-2">
          {list.data?.map((a) => <AppointmentCard key={a.id} a={a} onChange={() => void list.reload()} />)}
        </ul>
      </Card>
    </>
  );
}

// ---------- kunjungan, resume, hasil & tagihan ----------

function ResumeView({ resume, onClose }: { resume: Resume; onClose: () => void }) {
  return (
    <Card
      title="Resume Medis"
      actions={
        <div className="flex gap-2 print:hidden">
          <Button onClick={() => window.print()}><Printer size={16} /> Cetak / simpan PDF</Button>
          <Button variant="secondary" onClick={onClose}>Tutup</Button>
        </div>
      }
    >
      <p className="text-sm text-slate-600">
        {resume.clinic_name ?? "—"} · {formatDateTime(resume.started_at)}
        {resume.ended_at && ` s.d. ${formatDateTime(resume.ended_at)}`}
      </p>
      <dl className="mt-3 flex flex-col gap-3">
        {resume.fields.map((f) => (
          <div key={f.label}>
            <dt className="text-xs font-semibold uppercase text-slate-500">{f.label}</dt>
            <dd className="whitespace-pre-wrap text-sm text-slate-900">{f.value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 text-xs text-slate-500">
        Disusun oleh {resume.doctor_name}, final {formatDateTime(resume.finalized_at)}.
      </p>
    </Card>
  );
}

function Visits() {
  const load = useCallback(() => unwrap(api.GET("/api/v1/patient/encounters")), []);
  const list = useLoad(load);
  const [resume, setResume] = useState<Resume | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function open(id: string) {
    setError(
      await attempt(async () =>
        setResume(await unwrap(api.GET("/api/v1/patient/encounters/{encounter_id}/resume", { params: { path: { encounter_id: id } } }))),
      ),
    );
  }

  if (resume) return <ResumeView resume={resume} onClose={() => setResume(null)} />;
  return (
    <Card title="Riwayat kunjungan">
      <ErrorBanner error={list.error ?? error} />
      {list.data?.length === 0 && <p className="text-sm text-slate-500">Belum ada kunjungan.</p>}
      <ul className="flex flex-col gap-2">
        {list.data?.map((v) => (
          <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 p-3">
            <div>
              <p className="font-semibold text-slate-900">{v.clinic_name ?? ENCOUNTER_CLASS[v.encounter_class] ?? v.encounter_class}</p>
              <p className="text-sm text-slate-600">{formatDateTime(v.started_at)}</p>
            </div>
            {v.has_resume ? (
              <Button variant="secondary" onClick={() => void open(v.id)}><FileText size={16} /> Resume medis</Button>
            ) : (
              <span className="text-xs text-slate-500">{v.status === "finished" ? "Resume belum tersedia" : "Kunjungan berjalan"}</span>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function NotYet() {
  const [errors, setErrors] = useState<(ApiFailure | null)[]>([]);
  useEffect(() => {
    void Promise.all([
      attempt(() => unwrap(api.GET("/api/v1/patient/results"))),
      attempt(() => unwrap(api.GET("/api/v1/patient/bills"))),
    ]).then(setErrors);
  }, []);
  return (
    <Card title="Hasil pemeriksaan & tagihan">
      <div className="flex flex-col gap-2">
        {errors.map((e, i) => <ErrorBanner key={i} error={e} />)}
      </div>
    </Card>
  );
}

// ---------- halaman ----------

const TABS = [
  { key: "booking", label: "Booking", icon: CalendarPlus },
  { key: "visits", label: "Kunjungan", icon: FileText },
  { key: "docs", label: "Hasil & Tagihan", icon: Receipt },
] as const;

export function PatientPortalPage() {
  const [state, setState] = useState<"loading" | "anonymous" | "in" | ApiFailure>("loading");
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("booking");
  const profile = useLoad(useCallback(async () => (state === "in" ? unwrap(api.GET("/api/v1/patient/profile")) : null), [state]));

  const refresh = useCallback(async () => {
    const err = await attempt(() => unwrap(api.GET("/portal/auth/me")));
    setState(err === null ? "in" : err.status === 401 ? "anonymous" : err);
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function logout() {
    await attempt(() => unwrap(api.POST("/portal/auth/logout")));
    setState("anonymous");
  }

  if (state === "loading") return <Shell><p className="text-sm text-slate-500">Memuat sesi…</p></Shell>;
  if (state instanceof ApiFailure) return <Shell><ErrorBanner error={state} /></Shell>;
  if (state === "anonymous") return <Shell><Login onDone={() => void refresh()} /></Shell>;
  return (
    <Shell onLogout={() => void logout()}>
      <ErrorBanner error={profile.error} />
      {profile.data && (
        <div className="print:hidden">
          <p className="text-lg font-bold text-slate-900">Halo, {profile.data.full_name}</p>
          <p className="text-sm text-slate-500">No. RM {profile.data.mrn}</p>
        </div>
      )}
      <nav className="grid grid-cols-3 gap-1 rounded-2xl bg-white p-1 shadow-xs print:hidden">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`flex items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-sm font-semibold ${tab === key ? "bg-navy text-white" : "text-slate-600 hover:bg-slate-100"}`}
          >
            <Icon size={16} /> {label}
          </button>
        ))}
      </nav>
      {tab === "booking" && <Bookings />}
      {tab === "visits" && <Visits />}
      {tab === "docs" && <NotYet />}
    </Shell>
  );
}
