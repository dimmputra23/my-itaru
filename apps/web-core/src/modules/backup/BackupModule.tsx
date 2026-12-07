import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Archive, CalendarClock, DatabaseBackup } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table, WEEKDAY } from "../hr/shared";

export const BACKUP_PERMISSIONS = ["admin.backup.manage"];
const TITLE = "Pemulihan Bencana";

type Schedule = Schemas["BackupScheduleView"];
type Frequency = Schemas["BackupScheduleCreate"]["frequency"];
type Scope = Schemas["BackupScheduleCreate"]["scope"];

const SCOPE: Record<string, string> = { database: "Database", files: "Berkas", full: "Penuh" };
const FREQ: Record<string, string> = { hourly: "Per jam", daily: "Harian", weekly: "Mingguan" };
const STATUS: Record<string, { label: string; tone: "green" | "amber" | "rose" }> = {
  running: { label: "Berjalan", tone: "amber" },
  completed: { label: "Selesai", tone: "green" },
  failed: { label: "Gagal", tone: "rose" },
};
const pad = (n: number) => String(n).padStart(2, "0");
const timing = (s: Schedule) =>
  s.frequency === "hourly" ? `menit ke-${pad(s.run_minute)}` : `${s.weekday ? `${WEEKDAY[s.weekday]} ` : ""}${pad(s.run_hour ?? 0)}:${pad(s.run_minute)}`;
const size = (b: number | null | undefined) => (b == null ? "–" : `${(b / 1024 ** 2).toFixed(1)} MB`);
const EMPTY = { code: "", scope: "database" as Scope, frequency: "daily" as Frequency, run_hour: "1", run_minute: "0", weekday: "7", retention_days: "30", target_code: "" };

function Schedules() {
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/backup/schedules")), []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };
  const toggle = async (s: Schedule) =>
    done(await attempt(() => unwrap(api.PATCH("/api/v1/backup/schedules/{schedule_id}", { params: { path: { schedule_id: s.id } }, body: { is_active: !s.is_active } }))));

  async function create(e: FormEvent) {
    e.preventDefault();
    const f = form.frequency;
    const body: Schemas["BackupScheduleCreate"] = {
      code: form.code.trim().toUpperCase(),
      scope: form.scope,
      frequency: f,
      run_minute: Number(form.run_minute),
      run_hour: f === "hourly" ? null : Number(form.run_hour),
      weekday: f === "weekly" ? Number(form.weekday) : null,
      retention_days: Number(form.retention_days),
      target_code: form.target_code.trim().toUpperCase(),
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/backup/schedules", { body })));
    if (!err) setForm(EMPTY);
    done(err);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Jadwal Backup">
        <ErrorBanner error={error ?? loadError} />
        <p className="mb-2 text-xs text-slate-500">Backup dijalankan job terenkripsi di server; halaman ini memantau hasil yang dilaporkan. Terlambat = tidak ada backup sukses dalam 2× interval.</p>
        <Table head={["Kode", "Cakupan", "Waktu", "Simpan", "Target", "Terakhir", "Uji restore", "Status", ""]} empty={data?.length === 0}>
          {data?.map((s) => (
            <tr key={s.id} className="border-b border-slate-100">
              <td className="px-2 py-2 font-mono text-xs">{s.code}</td>
              <td className="px-2">{SCOPE[s.scope] ?? s.scope}</td>
              <td className="px-2">
                {FREQ[s.frequency] ?? s.frequency} · {timing(s)}
              </td>
              <td className="px-2">{s.retention_days} hari</td>
              <td className="px-2 font-mono text-xs">{s.target_code}</td>
              <td className="px-2">
                {s.last_status && <Badge tone={STATUS[s.last_status]?.tone}>{STATUS[s.last_status]?.label ?? s.last_status}</Badge>}
                <div className="text-xs text-slate-500">{s.last_completed_at ? formatDateTime(s.last_completed_at) : "Belum pernah sukses"}</div>
              </td>
              <td className="px-2">{s.last_verified_at ? formatDateTime(s.last_verified_at) : "–"}</td>
              <td className="flex gap-1 px-2 py-2">
                <Badge tone={s.is_active ? "green" : "slate"}>{s.is_active ? "Aktif" : "Nonaktif"}</Badge>
                {s.is_overdue && <Badge tone="rose">Terlambat</Badge>}
              </td>
              <td className="px-2">
                <Button variant="secondary" onClick={() => void toggle(s)}>
                  {s.is_active ? "Nonaktifkan" : "Aktifkan"}
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Tambah Jadwal">
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <Field label="Kode" hint="Huruf kapital/angka/_">
            <Input aria-label="Kode jadwal" maxLength={64} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
          <Field label="Cakupan">
            <Select aria-label="Cakupan backup" value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value as Scope })}>
              {Object.entries(SCOPE).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Frekuensi">
            <Select aria-label="Frekuensi backup" value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value as Frequency })}>
              {Object.entries(FREQ).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          {form.frequency === "weekly" && (
            <Field label="Hari">
              <Select aria-label="Hari backup" value={form.weekday} onChange={(e) => setForm({ ...form, weekday: e.target.value })}>
                {WEEKDAY.slice(1).map((d, i) => (
                  <option key={d} value={i + 1}>
                    {d}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {form.frequency !== "hourly" && (
            <Field label="Jam">
              <Input aria-label="Jam backup" type="number" min={0} max={23} value={form.run_hour} onChange={(e) => setForm({ ...form, run_hour: e.target.value })} />
            </Field>
          )}
          <Field label="Menit">
            <Input aria-label="Menit backup" type="number" min={0} max={59} value={form.run_minute} onChange={(e) => setForm({ ...form, run_minute: e.target.value })} />
          </Field>
          <Field label="Simpan (hari)">
            <Input aria-label="Masa simpan" type="number" min={1} max={3650} value={form.retention_days} onChange={(e) => setForm({ ...form, retention_days: e.target.value })} />
          </Field>
          <Field label="Target" hint="Kode lokasi, bukan URL/kredensial">
            <Input aria-label="Kode target" maxLength={64} value={form.target_code} onChange={(e) => setForm({ ...form, target_code: e.target.value })} />
          </Field>
          <Button type="submit" disabled={!form.code.trim() || !form.target_code.trim()}>
            Simpan
          </Button>
        </form>
      </Card>
    </div>
  );
}

function Archives() {
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState({ result: "passed", duration: "", error_code: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/backup/archives", { params: { query: { limit: 100 } } })), []);
  const { data, error: loadError, reload } = useLoad(load);

  async function verify(e: FormEvent) {
    e.preventDefault();
    if (!selected) return;
    const passed = form.result === "passed";
    const body: Schemas["RestoreVerificationCreate"] = {
      result: passed ? "passed" : "failed",
      checksum_match: passed,
      duration_seconds: form.duration ? Number(form.duration) : null,
      error_code: passed ? null : form.error_code.trim().toUpperCase(),
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/backup/archives/{archive_id}/verifications", { params: { path: { archive_id: selected } }, body })));
    setError(err);
    if (!err) {
      setSelected(null);
      setForm({ result: "passed", duration: "", error_code: "" });
      void reload();
    }
  }

  return (
    <Card title="Arsip Backup">
      <ErrorBanner error={error ?? loadError} />
      <Table head={["Mulai", "Target", "Status", "Ukuran", "Terenkripsi", "Kedaluwarsa", "Uji restore", ""]} empty={data?.length === 0}>
        {data?.map((a) => (
          <tr key={a.id} className="border-b border-slate-100">
            <td className="px-2 py-2">{formatDateTime(a.started_at)}</td>
            <td className="px-2 font-mono text-xs">{a.target_code}</td>
            <td className="px-2">
              <Badge tone={STATUS[a.status]?.tone}>{STATUS[a.status]?.label ?? a.status}</Badge>
              {a.error_code && <div className="font-mono text-xs">{a.error_code}</div>}
            </td>
            <td className="px-2">{size(a.size_bytes)}</td>
            <td className="px-2">{a.is_encrypted ? "Ya" : "–"}</td>
            <td className="px-2">{a.expires_at ? formatDateTime(a.expires_at) : "–"}</td>
            <td className="px-2">{a.last_restore_result ? <Badge tone={a.last_restore_result === "passed" ? "green" : "rose"}>{a.last_restore_result === "passed" ? "Lulus" : "Gagal"}</Badge> : "–"}</td>
            <td className="px-2">
              {a.status === "completed" && (
                <Button variant="secondary" onClick={() => setSelected(selected === a.id ? null : a.id)}>
                  Catat uji restore
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {selected && (
        <form onSubmit={verify} className="mt-3 flex flex-wrap items-end gap-2">
          <Field label="Hasil">
            <Select aria-label="Hasil uji restore" value={form.result} onChange={(e) => setForm({ ...form, result: e.target.value })}>
              <option value="passed">Lulus (checksum cocok)</option>
              <option value="failed">Gagal</option>
            </Select>
          </Field>
          <Field label="Durasi (detik)">
            <Input aria-label="Durasi restore" type="number" min={0} value={form.duration} onChange={(e) => setForm({ ...form, duration: e.target.value })} />
          </Field>
          {form.result === "failed" && (
            <Field label="Kode error" hint="Huruf kapital/angka/_">
              <Input aria-label="Kode error restore" maxLength={64} value={form.error_code} onChange={(e) => setForm({ ...form, error_code: e.target.value })} />
            </Field>
          )}
          <Button type="submit" disabled={form.result === "failed" && !form.error_code.trim()}>
            Simpan hasil
          </Button>
        </form>
      )}
    </Card>
  );
}

export function BackupModule() {
  const tabs = [
    { label: "Jadwal", icon: CalendarClock },
    { label: "Arsip", icon: Archive },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={DatabaseBackup} tabs={tabs}>
        {(tab) => (tab === "Arsip" ? <Archives /> : <Schedules />)}
      </ModuleLayout>
    </AppShell>
  );
}
