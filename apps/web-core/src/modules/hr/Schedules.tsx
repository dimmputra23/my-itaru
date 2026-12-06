import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table, WEEKDAY } from "./shared";

const hhmm = (t: string) => t.slice(0, 5);

/** Jadwal praktik dokter per poli; semua staf melihat, SDM menambah/menghapus. */
export function DoctorSchedules() {
  const { can } = useAuth();
  const manage = can("hr.employee.manage");
  const [clinicId, setClinicId] = useState("");
  const load = useCallback(async () => {
    const [schedules, clinics, doctors] = await Promise.all([
      unwrap(api.GET("/api/v1/hr/doctor-schedules", { params: { query: { clinic_id: clinicId || undefined } } })),
      unwrap(api.GET("/api/v1/clinics")),
      manage ? unwrap(api.GET("/api/v1/hr/employees")) : Promise.resolve({ items: [] }),
    ]);
    return {
      schedules: schedules.items ?? [],
      clinics: clinics.clinics ?? [],
      doctors: (doctors.items ?? []).filter((e) => e.profession === "medis"),
    };
  }, [clinicId, manage]);
  const { data, error, reload } = useLoad(load);
  const empty = { employee_id: "", clinic_id: "", weekday: 1, start_time: "08:00", end_time: "12:00", quota: "", valid_from: todayWib(), valid_until: "" };
  const [form, setForm] = useState(empty);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (action: () => Promise<unknown>, reset = false) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      if (reset) setForm(empty);
      await reload();
    }
  };
  const create = () =>
    run(
      () =>
        unwrap(
          api.POST("/api/v1/hr/doctor-schedules", {
            body: { ...form, quota: form.quota ? Number(form.quota) : null, valid_until: form.valid_until || null },
          }),
        ),
      true,
    );

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {manage && (
        <Card title="Tambah jadwal praktik">
          <div className="grid gap-3 md:grid-cols-4">
            <Field label="Dokter">
              <Select value={form.employee_id} onChange={(e) => setForm({ ...form, employee_id: e.target.value })}>
                <option value="">— pilih —</option>
                {data?.doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Poli">
              <Select value={form.clinic_id} onChange={(e) => setForm({ ...form, clinic_id: e.target.value })}>
                <option value="">— pilih —</option>
                {data?.clinics.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Hari">
              <Select value={form.weekday} onChange={(e) => setForm({ ...form, weekday: Number(e.target.value) })}>
                {WEEKDAY.slice(1).map((d, i) => (
                  <option key={d} value={i + 1}>
                    {d}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Kuota (opsional)">
              <Input type="number" min={1} value={form.quota} onChange={(e) => setForm({ ...form, quota: e.target.value })} />
            </Field>
            <Field label="Jam mulai">
              <Input type="time" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} />
            </Field>
            <Field label="Jam selesai">
              <Input type="time" value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} />
            </Field>
            <Field label="Berlaku dari">
              <Input type="date" value={form.valid_from} onChange={(e) => setForm({ ...form, valid_from: e.target.value })} />
            </Field>
            <Field label="Berlaku sampai (opsional)">
              <Input type="date" value={form.valid_until} onChange={(e) => setForm({ ...form, valid_until: e.target.value })} />
            </Field>
          </div>
          <Button className="mt-3" disabled={!form.employee_id || !form.clinic_id} onClick={() => void create()}>
            Simpan jadwal
          </Button>
        </Card>
      )}
      <Card
        title="Jadwal Praktik Dokter (berlaku hari ini)"
        actions={
          <Select aria-label="Filter poli" value={clinicId} onChange={(e) => setClinicId(e.target.value)}>
            <option value="">Semua poli</option>
            {data?.clinics.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        }
      >
        <Table head={["Hari", "Jam", "Dokter", "Poli", "Kuota", ""]} empty={data?.schedules.length === 0}>
          {data?.schedules.map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-2">{WEEKDAY[s.weekday]}</td>
              <td className="px-2 py-2">
                {hhmm(s.start_time)}–{hhmm(s.end_time)}
              </td>
              <td className="px-2 py-2 font-semibold">{s.doctor_name}</td>
              <td className="px-2 py-2">{s.clinic_name}</td>
              <td className="px-2 py-2">{s.quota ?? "—"}</td>
              <td className="px-2 py-2 text-right">
                {manage && (
                  <Button
                    variant="danger"
                    onClick={() => void run(() => unwrap(api.DELETE("/api/v1/hr/doctor-schedules/{schedule_id}", { params: { path: { schedule_id: s.id } } })))}
                  >
                    Hapus
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
