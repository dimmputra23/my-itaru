import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { LEAVE_TYPE, SHIFT, Table, useMyEmployee } from "./shared";

type Stage = "pending" | "unit_approved";

/** Persetujuan cuti berjenjang dan tukar shift. Lingkup unit ditentukan server. */
export function Approvals() {
  const { can } = useAuth();
  const manage = can("hr.employee.manage");
  const { data: me } = useMyEmployee();
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={actionError} />
      {can("hr.leave.approve", "hr.employee.manage") && <LeaveApprovals manage={manage} onError={setActionError} />}
      {can("hr.shift_swap.approve", "hr.employee.manage") && <SwapApprovals unit={manage ? null : (me?.unit ?? null)} onError={setActionError} />}
    </div>
  );
}

function LeaveApprovals({ manage, onError }: { manage: boolean; onError: (e: ApiFailure | null) => void }) {
  // Kepala Unit memutus tingkat 1; SDM terutama tingkat 2 (unit_approved).
  const [status, setStatus] = useState<Stage>(manage ? "unit_approved" : "pending");
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/hr/leave-requests", { params: { query: { status } } }))).items ?? [],
    [status],
  );
  const { data, error, reload } = useLoad(load);
  const decide = async (id: string, approve: boolean) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/hr/leave-requests/{leave_id}/decide", { params: { path: { leave_id: id } }, body: { approve } })));
    onError(err);
    if (!err) await reload();
  };
  return (
    <Card
      title="Persetujuan Cuti"
      actions={
        <Select aria-label="Tahap" value={status} onChange={(e) => setStatus(e.target.value as Stage)}>
          <option value="pending">Tahap 1 · menunggu Kepala Unit</option>
          <option value="unit_approved">Tahap 2 · menunggu SDM</option>
        </Select>
      }
    >
      <ErrorBanner error={error} />
      <Table head={["Pegawai", "Jenis", "Tanggal", "Alasan", ""]} empty={data?.length === 0}>
        {data?.map((l) => (
          <tr key={l.id}>
            <td className="px-2 py-2">
              <span className="font-semibold">{l.full_name}</span>
              <span className="block text-xs text-slate-500">{l.unit}</span>
            </td>
            <td className="px-2 py-2">{LEAVE_TYPE[l.leave_type] ?? l.leave_type}</td>
            <td className="px-2 py-2">
              {formatDate(l.start_date)} – {formatDate(l.end_date)}
            </td>
            <td className="max-w-xs px-2 py-2 text-xs">{l.reason}</td>
            <td className="px-2 py-2">
              <div className="flex justify-end gap-2">
                <Button onClick={() => void decide(l.id, true)}>Setujui</Button>
                <Button variant="danger" onClick={() => void decide(l.id, false)}>
                  Tolak
                </Button>
              </div>
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function SwapApprovals({ unit: ownUnit, onError }: { unit: string | null; onError: (e: ApiFailure | null) => void }) {
  const [unitInput, setUnitInput] = useState("");
  const [picked, setPicked] = useState("");
  const unit = ownUnit ?? picked;
  const load = useCallback(
    async () => (unit ? ((await unwrap(api.GET("/api/v1/hr/shift-swaps", { params: { query: { scope: "approval", unit } } }))).items ?? []) : []),
    [unit],
  );
  const { data, error, reload } = useLoad(load);
  const decide = async (id: string, approve: boolean) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/hr/shift-swaps/{swap_id}/decide", { params: { path: { swap_id: id } }, body: { approve } })));
    onError(err);
    if (!err) await reload();
  };
  return (
    <Card title={`Persetujuan Tukar Shift${unit ? ` · ${unit}` : ""}`}>
      <ErrorBanner error={error} />
      {ownUnit === null && (
        <form
          className="mb-3 flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setPicked(unitInput.trim());
          }}
        >
          <Field label="Kode unit">
            <Input value={unitInput} onChange={(e) => setUnitInput(e.target.value)} placeholder="mis. igd" />
          </Field>
          <Button type="submit" variant="secondary">
            Tampilkan
          </Button>
        </form>
      )}
      <Table head={["Pengaju", "Rekan", ""]} empty={!!unit && data?.length === 0}>
        {data?.map((s) => (
          <tr key={s.id}>
            <td className="px-2 py-2">
              <span className="font-semibold">{s.requester_name}</span>
              <span className="block text-xs text-slate-500">
                {formatDate(s.requester_roster.duty_date)} · {SHIFT[s.requester_roster.shift]}
              </span>
            </td>
            <td className="px-2 py-2">
              <span className="font-semibold">{s.target_name}</span>
              <span className="block text-xs text-slate-500">
                {formatDate(s.target_roster.duty_date)} · {SHIFT[s.target_roster.shift]}
              </span>
            </td>
            <td className="px-2 py-2">
              <div className="flex justify-end gap-2">
                <Button onClick={() => void decide(s.id, true)}>Setujui</Button>
                <Button variant="danger" onClick={() => void decide(s.id, false)}>
                  Tolak
                </Button>
              </div>
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

/** Rekap kehadiran bulanan per unit (EMP-04). */
export function AttendanceRecap() {
  const { can } = useAuth();
  const manage = can("hr.employee.manage");
  const { data: me } = useMyEmployee();
  const [month, setMonth] = useState(todayWib().slice(0, 7));
  const [unitInput, setUnitInput] = useState("");
  const [picked, setPicked] = useState("");
  const unit = manage ? picked : (me?.unit ?? "");
  const load = useCallback(
    async () => (unit && month ? ((await unwrap(api.GET("/api/v1/hr/attendance/recap", { params: { query: { month, unit } } }))).items ?? []) : []),
    [unit, month],
  );
  const { data, error } = useLoad(load);
  return (
    <Card title="Rekap Kehadiran Bulanan">
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Field label="Bulan">
          <Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
        </Field>
        {manage ? (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setPicked(unitInput.trim());
            }}
          >
            <Field label="Kode unit">
              <Input value={unitInput} onChange={(e) => setUnitInput(e.target.value)} placeholder="mis. igd" />
            </Field>
            <Button type="submit" variant="secondary">
              Tampilkan
            </Button>
          </form>
        ) : (
          <p className="text-sm">Unit: <span className="font-semibold">{unit || "—"}</span></p>
        )}
      </div>
      <ErrorBanner error={error} />
      <Table head={["Pegawai", "Shift terjadwal", "Hadir", "Lengkap (masuk+pulang)", "Hari cuti"]} empty={!!unit && data?.length === 0}>
        {data?.map((r) => (
          <tr key={r.employee_id}>
            <td className="px-2 py-2">
              <span className="font-semibold">{r.full_name}</span>
              <span className="block text-xs text-slate-500">{r.employee_no}</span>
            </td>
            <td className="px-2 py-2">{r.rostered_shifts}</td>
            <td className="px-2 py-2">{r.days_present}</td>
            <td className="px-2 py-2">{r.days_complete}</td>
            <td className="px-2 py-2">{r.leave_days}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

/** STR/SIP pegawai aktif yang kedaluwarsa atau akan kedaluwarsa (EMP-04). */
export function Credentials() {
  const [days, setDays] = useState(90);
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/hr/credentials/expiring", { params: { query: { days } } }))).items ?? [], [days]);
  const { data, error } = useLoad(load);
  return (
    <Card
      title="Masa Berlaku STR / SIP"
      actions={
        <Select aria-label="Rentang" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 60, 90, 180, 365].map((d) => (
            <option key={d} value={d}>
              ≤ {d} hari
            </option>
          ))}
        </Select>
      }
    >
      <ErrorBanner error={error} />
      <Table head={["Pegawai", "Unit", "Dokumen", "Berlaku s.d.", "Status"]} empty={data?.length === 0}>
        {data?.map((c) => (
          <tr key={`${c.employee_id}-${c.document}`}>
            <td className="px-2 py-2 font-semibold">{c.full_name}</td>
            <td className="px-2 py-2">{c.unit}</td>
            <td className="px-2 py-2">{c.document}</td>
            <td className="px-2 py-2">{formatDate(c.expires_on)}</td>
            <td className="px-2 py-2">
              {c.expired ? <span className="font-semibold text-rose-700">Kedaluwarsa</span> : <span className="text-amber-800">Segera habis</span>}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

