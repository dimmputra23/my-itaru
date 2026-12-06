import type { Schemas } from "@myitaru/api-client";
import { LogIn, LogOut } from "lucide-react";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { formatDate, formatTime, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { TextArea } from "../rme/shared";
import { type Employee, LEAVE_TYPE, LeaveBadge, NotLinked, PROFESSION, SHIFT, SwapBadge, Table, addDays, useMyEmployee } from "./shared";

type Roster = Schemas["RosterView"];
type LeaveType = Schemas["LeaveCreate"]["leave_type"];

/** Portal pegawai (EMP-02/03): presensi, roster, cuti, tukar shift milik akun ini. */
export function MyPortal() {
  const { data: me, error } = useMyEmployee();
  if (error) return <ErrorBanner error={error} />;
  if (me === null) return <NotLinked />;
  if (!me) return <p className="text-sm text-slate-500">Memuat…</p>;
  return (
    <div className="flex flex-col gap-4">
      <Profile me={me} />
      <Attendance />
      <Leave />
      <Swaps me={me} />
    </div>
  );
}

function Profile({ me }: { me: Employee }) {
  return (
    <Card title="Profil Kepegawaian">
      <dl className="grid gap-2 text-sm sm:grid-cols-3">
        <Item label="Nama" value={me.full_name} />
        <Item label="No. Pegawai" value={me.employee_no} />
        <Item label="Unit" value={me.unit} />
        <Item label="Jabatan" value={me.position} />
        <Item label="Profesi" value={PROFESSION[me.profession] ?? me.profession} />
        <Item label="STR berlaku s.d." value={me.str_expires_on ? formatDate(me.str_expires_on) : "—"} />
        <Item label="SIP berlaku s.d." value={me.sip_expires_on ? formatDate(me.sip_expires_on) : "—"} />
      </dl>
    </Card>
  );
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs font-semibold text-slate-500">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

function Attendance() {
  const month = todayWib().slice(0, 7);
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/hr/me/attendance", { params: { query: { month } } }))).items ?? [], [month]);
  const { data, error, reload } = useLoad(load);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) await reload();
  };
  return (
    <Card
      title="Presensi Bulan Ini"
      actions={
        <div className="flex gap-2">
          <Button onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/me/attendance/clock-in")))}>
            <LogIn className="h-4 w-4" /> Presensi Masuk
          </Button>
          <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/me/attendance/clock-out")))}>
            <LogOut className="h-4 w-4" /> Presensi Pulang
          </Button>
        </div>
      }
    >
      <ErrorBanner error={error ?? actionError} />
      <Table head={["Tanggal", "Masuk", "Pulang"]} empty={data?.length === 0}>
        {data?.map((a) => (
          <tr key={a.id}>
            <td className="px-2 py-2">{formatDate(a.work_date)}</td>
            <td className="px-2 py-2">{formatTime(a.clock_in_at)}</td>
            <td className="px-2 py-2">{a.clock_out_at ? formatTime(a.clock_out_at) : <Badge tone="amber">Belum pulang</Badge>}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Leave() {
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/hr/me/leave-requests"))).items ?? [], []);
  const { data, error, reload } = useLoad(load);
  const today = todayWib();
  const empty = { leave_type: "tahunan" as LeaveType, start_date: today, end_date: today, reason: "" };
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
  return (
    <Card title="Cuti & Izin">
      <ErrorBanner error={error ?? actionError} />
      <div className="mb-4 grid gap-3 md:grid-cols-3">
        <Field label="Jenis">
          <Select value={form.leave_type} onChange={(e) => setForm({ ...form, leave_type: e.target.value as LeaveType })}>
            {Object.entries(LEAVE_TYPE).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Mulai">
          <Input type="date" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} />
        </Field>
        <Field label="Selesai">
          <Input type="date" value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} />
        </Field>
        <div className="md:col-span-3">
          <TextArea label="Alasan" value={form.reason} onChange={(v) => setForm({ ...form, reason: v })} />
        </div>
      </div>
      <p className="mb-2 text-xs text-slate-500">Persetujuan berjenjang: Kepala Unit, lalu SDM. Lampiran dokumen menyusul.</p>
      <Button disabled={!form.reason.trim()} onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/me/leave-requests", { body: form })), true)}>
        Ajukan
      </Button>
      <div className="mt-4">
        <Table head={["Jenis", "Tanggal", "Status", ""]} empty={data?.length === 0}>
          {data?.map((l) => (
            <tr key={l.id}>
              <td className="px-2 py-2">{LEAVE_TYPE[l.leave_type] ?? l.leave_type}</td>
              <td className="px-2 py-2">
                {formatDate(l.start_date)} – {formatDate(l.end_date)}
              </td>
              <td className="px-2 py-2">
                <LeaveBadge status={l.status} />
              </td>
              <td className="px-2 py-2 text-right">
                {(l.status === "pending" || l.status === "unit_approved") && (
                  <Button
                    variant="secondary"
                    onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/me/leave-requests/{leave_id}/cancel", { params: { path: { leave_id: l.id } } })))}
                  >
                    Batalkan
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </div>
    </Card>
  );
}

const rosterLabel = (r: Roster) => `${formatDate(r.duty_date)} · ${SHIFT[r.shift] ?? r.shift}`;

function Swaps({ me }: { me: Employee }) {
  const today = todayWib();
  const until = addDays(today, 30);
  const load = useCallback(async () => {
    const [mine, unit, swaps] = await Promise.all([
      unwrap(api.GET("/api/v1/hr/me/rosters", { params: { query: { from: today, to: until } } })),
      unwrap(api.GET("/api/v1/hr/rosters", { params: { query: { unit: me.unit, from: today, to: until } } })),
      unwrap(api.GET("/api/v1/hr/shift-swaps", { params: { query: { scope: "mine" } } })),
    ]);
    return { mine: mine.items ?? [], peers: (unit.items ?? []).filter((r) => r.employee_id !== me.id), swaps: swaps.items ?? [] };
  }, [today, until, me.unit, me.id]);
  const { data, error, reload } = useLoad(load);
  const [pick, setPick] = useState({ requester_roster_id: "", target_roster_id: "" });
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      setPick({ requester_roster_id: "", target_roster_id: "" });
      await reload();
    }
  };
  const swapPath = (id: string) => ({ params: { path: { swap_id: id } } });

  return (
    <Card title="Jadwal Shift Saya & Tukar Shift (30 hari)">
      <ErrorBanner error={error ?? actionError} />
      <Table head={["Tanggal", "Shift"]} empty={data?.mine.length === 0}>
        {data?.mine.map((r) => (
          <tr key={r.id}>
            <td className="px-2 py-2">{formatDate(r.duty_date)}</td>
            <td className="px-2 py-2">{SHIFT[r.shift] ?? r.shift}</td>
          </tr>
        ))}
      </Table>
      <div className="mt-4 grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
        <Field label="Shift saya">
          <Select value={pick.requester_roster_id} onChange={(e) => setPick({ ...pick, requester_roster_id: e.target.value })}>
            <option value="">— pilih —</option>
            {data?.mine.map((r) => (
              <option key={r.id} value={r.id}>
                {rosterLabel(r)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Ditukar dengan (rekan satu unit)">
          <Select value={pick.target_roster_id} onChange={(e) => setPick({ ...pick, target_roster_id: e.target.value })}>
            <option value="">— pilih —</option>
            {data?.peers.map((r) => (
              <option key={r.id} value={r.id}>
                {r.full_name} · {rosterLabel(r)}
              </option>
            ))}
          </Select>
        </Field>
        <Button
          disabled={!pick.requester_roster_id || !pick.target_roster_id}
          onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/shift-swaps", { body: pick })))}
        >
          Ajukan Tukar
        </Button>
      </div>
      <h3 className="mb-2 mt-5 text-sm font-bold">Pengajuan tukar shift</h3>
      <Table head={["Pengaju", "Rekan", "Status", ""]} empty={data?.swaps.length === 0}>
        {data?.swaps.map((s) => (
          <tr key={s.id}>
            <td className="px-2 py-2">
              {s.requester_name}
              <span className="block text-xs text-slate-500">{rosterLabel(s.requester_roster)}</span>
            </td>
            <td className="px-2 py-2">
              {s.target_name}
              <span className="block text-xs text-slate-500">{rosterLabel(s.target_roster)}</span>
            </td>
            <td className="px-2 py-2">
              <SwapBadge status={s.status} />
            </td>
            <td className="flex justify-end gap-2 px-2 py-2">
              {s.status === "pending_peer" && s.target_employee_id === me.id && (
                <>
                  <Button onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/shift-swaps/{swap_id}/respond", { ...swapPath(s.id), body: { approve: true } })))}>
                    Terima
                  </Button>
                  <Button
                    variant="danger"
                    onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/shift-swaps/{swap_id}/respond", { ...swapPath(s.id), body: { approve: false } })))}
                  >
                    Tolak
                  </Button>
                </>
              )}
              {(s.status === "pending_peer" || s.status === "pending_approval") && s.requester_employee_id === me.id && (
                <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/hr/shift-swaps/{swap_id}/cancel", swapPath(s.id))))}>
                  Batalkan
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}
