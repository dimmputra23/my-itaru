import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime, formatTime, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { nowLocal, toIso } from "../icu/shared";
import { BookingDetail } from "./BookingDetail";
import { ANESTHESIA, ORDER, ROOMS, SCHEDULE, StatusBadge, URGENCY } from "./shared";

type Encounter = Schemas["EncounterView"];

/** Jadwal OK per hari, urut kamar dan jam; klik baris membuka detail booking. */
export function Schedule() {
  const { can } = useAuth();
  const [day, setDay] = useState(todayWib());
  const [room, setRoom] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/ok/bookings", { params: { query: { on: day, room: room || undefined } } }))).items ?? [],
    [day, room],
  );
  const { data, error, reload } = useLoad(load);

  if (openId) return <BookingDetail id={openId} onBack={() => (setOpenId(null), void reload())} />;
  return (
    <div className="flex flex-col gap-4">
      {can(ORDER, SCHEDULE) && <BookingForm onDone={() => void reload()} />}
      <Card
        title="Jadwal Kamar Operasi"
        actions={
          <div className="flex gap-2">
            <Input aria-label="Tanggal jadwal" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
            <Select aria-label="Filter kamar" value={room} onChange={(e) => setRoom(e.target.value)}>
              <option value="">Semua kamar</option>
              {ROOMS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>
          </div>
        }
      >
        <ErrorBanner error={error} />
        <Table head={["Kamar", "Jam", "Pasien", "Tindakan", "Operator", "Status", ""]} empty={data?.length === 0}>
          {data?.map((b) => (
            <tr key={b.id}>
              <td className="px-2 py-2 font-semibold">{b.room_code}</td>
              <td className="px-2 py-2">
                {formatTime(b.scheduled_start)} · {b.duration_min} mnt
                {b.urgency === "cito" && <span className="ml-1 text-xs font-semibold text-rose-700">CITO</span>}
              </td>
              <td className="px-2 py-2">
                {b.patient_name}
                <span className="block text-xs text-slate-500">No. RM {b.mrn}</span>
              </td>
              <td className="px-2 py-2">{b.procedure_name}</td>
              <td className="px-2 py-2">{b.surgeon_name}</td>
              <td className="px-2 py-2">
                <StatusBadge status={b.status} />
              </td>
              <td className="px-2 py-2">
                <Button variant="secondary" onClick={() => setOpenId(b.id)}>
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

/** Booking: No. RM → kunjungan aktif → paket/tindakan, kamar, jam, tim. */
function BookingForm({ onDone }: { onDone: () => void }) {
  const { state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const [mrn, setMrn] = useState("");
  const [encounters, setEncounters] = useState<Encounter[] | null>(null);
  const [f, setF] = useState({
    encounter_id: "",
    package_id: "",
    procedure_name: "",
    room_code: "ok_1",
    start: nowLocal(),
    duration_min: "",
    surgeon_id: me,
    anesthetist_id: "",
    anesthesia_type: "umum",
    urgency: "elektif",
  });
  const [error, setError] = useState<ApiFailure | null>(null);
  const loadRefs = useCallback(async () => {
    const [packages, doctors] = await Promise.all([
      unwrap(api.GET("/api/v1/ok/packages")),
      unwrap(api.GET("/api/v1/hr/employees", { params: { query: {} } })),
    ]);
    return { packages: packages.items ?? [], doctors: (doctors.items ?? []).filter((d) => d.profession === "medis" && d.staff_user_id) };
  }, []);
  const refs = useLoad(loadRefs);
  const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: v });

  async function find(e: FormEvent) {
    e.preventDefault();
    setEncounters(null);
    setError(
      await attempt(async () => {
        const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients ?? [];
        if (!found[0]) return setEncounters([]);
        const list = (await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: found[0].id } } }))).encounters ?? [];
        setEncounters(list.filter((x) => x.status === "arrived" || x.status === "in-progress"));
      }),
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      encounter_id: f.encounter_id,
      package_id: f.package_id || null,
      procedure_name: f.procedure_name.trim() || null,
      room_code: f.room_code,
      scheduled_start: toIso(f.start),
      duration_min: f.duration_min ? Number(f.duration_min) : null,
      surgeon_id: f.surgeon_id,
      anesthetist_id: f.anesthetist_id || null,
      anesthesia_type: f.anesthesia_type as "umum",
      urgency: f.urgency as "elektif",
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/ok/bookings", { body })));
    setError(err);
    if (!err) {
      setEncounters(null);
      setMrn("");
      onDone();
    }
  }

  return (
    <Card title="Booking Kamar Operasi">
      <ErrorBanner error={error ?? refs.error} />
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
        <form onSubmit={submit} className="grid gap-3 md:grid-cols-4">
          <Field label="Kunjungan">
            <Select aria-label="Kunjungan" value={f.encounter_id} onChange={(e) => set("encounter_id", e.target.value)} required>
              <option value="">Pilih…</option>
              {encounters.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.encounter_class} · {formatDateTime(x.started_at)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Paket operasi">
            <Select aria-label="Paket operasi" value={f.package_id} onChange={(e) => set("package_id", e.target.value)}>
              <option value="">Tanpa paket</option>
              {refs.data?.packages.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.est_duration_min} mnt)
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Nama tindakan" hint={f.package_id ? "Kosong = nama paket" : undefined}>
            <Input aria-label="Nama tindakan" value={f.procedure_name} onChange={(e) => set("procedure_name", e.target.value)} />
          </Field>
          <Field label="Durasi (menit)" hint={f.package_id ? "Kosong = estimasi paket" : undefined}>
            <Input aria-label="Durasi (menit)" inputMode="numeric" value={f.duration_min} onChange={(e) => set("duration_min", e.target.value)} />
          </Field>
          <Field label="Kamar">
            <Input aria-label="Kamar" list="ok-rooms" value={f.room_code} pattern="[a-z0-9_]{1,32}" onChange={(e) => set("room_code", e.target.value)} required />
            <datalist id="ok-rooms">
              {ROOMS.map((r) => (
                <option key={r} value={r} />
              ))}
            </datalist>
          </Field>
          <Field label="Mulai">
            <Input aria-label="Mulai operasi" type="datetime-local" value={f.start} onChange={(e) => set("start", e.target.value)} required />
          </Field>
          <Field label="Operator">
            <Select aria-label="Operator" value={f.surgeon_id} onChange={(e) => set("surgeon_id", e.target.value)} required>
              <option value="">Pilih…</option>
              {refs.data?.doctors.map((d) => (
                <option key={d.id} value={d.staff_user_id ?? ""}>
                  {d.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Dokter anestesi">
            <Select aria-label="Dokter anestesi" value={f.anesthetist_id} onChange={(e) => set("anesthetist_id", e.target.value)}>
              <option value="">Belum ditentukan</option>
              {refs.data?.doctors.map((d) => (
                <option key={d.id} value={d.staff_user_id ?? ""}>
                  {d.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Anestesi">
            <Select aria-label="Jenis anestesi" value={f.anesthesia_type} onChange={(e) => set("anesthesia_type", e.target.value)}>
              {Object.entries(ANESTHESIA).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Urgensi">
            <Select aria-label="Urgensi" value={f.urgency} onChange={(e) => set("urgency", e.target.value)}>
              {Object.entries(URGENCY).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end">
            <Button type="submit" disabled={!f.encounter_id || !f.surgeon_id}>
              Simpan booking
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
