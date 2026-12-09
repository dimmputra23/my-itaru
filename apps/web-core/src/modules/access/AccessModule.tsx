import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Link2, ShieldCheck, UserCog, Users } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

const AUDIT = "audit.read";
const OVERRIDE = "rbac.override.manage";
const USERS = "admin.users.manage";
export const ACCESS_PERMISSIONS = [USERS, AUDIT, OVERRIDE];
const TITLE = "Keamanan Akses";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function AuditChain() {
  // Verifikasi memindai seluruh rantai: jalankan atas permintaan, bukan saat tab dibuka.
  const [result, setResult] = useState<{ checked: number; intact: boolean; first_broken_id: number | null; last_id: number | null; last_hash: string | null } | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const [busy, setBusy] = useState(false);
  async function verify() {
    setBusy(true);
    setError(await attempt(async () => setResult(await unwrap(api.GET("/admin/audit/verify")))));
    setBusy(false);
  }
  return (
    <Card title="Rantai Audit" actions={<Button onClick={() => void verify()} disabled={busy}>{busy ? "Memverifikasi…" : "Verifikasi"}</Button>}>
      <ErrorBanner error={error} />
      <p className="mb-2 text-xs text-slate-500">Memeriksa hash berantai setiap entri audit; entri yang diubah/dihapus memutus rantai.</p>
      {result && (
        <div className="flex flex-col gap-1 text-sm">
          <div>{result.intact ? <Badge tone="green">Utuh</Badge> : <Badge tone="rose">Rantai putus</Badge>}</div>
          <div>Entri diperiksa: <b>{result.checked}</b></div>
          {!result.intact && <div>Putus pertama di entri ID <b className="font-mono">{result.first_broken_id}</b></div>}
          <div>Entri terakhir: <span className="font-mono">{result.last_id ?? "–"}</span></div>
          {result.last_hash && <div className="break-all font-mono text-xs text-slate-500">{result.last_hash}</div>}
        </div>
      )}
    </Card>
  );
}

type Effect = "allow" | "deny";
const EMPTY = { permission: "", effect: "allow" as Effect, reason: "", expires_at: "" };

export function Overrides({ userId: fixed }: { userId?: string }) {
  const [input, setInput] = useState(fixed ?? "");
  const [userId, setUserId] = useState(fixed ?? "");
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(
    async (): Promise<Schemas["Override"][] | null> => (userId ? (await unwrap(api.GET("/admin/users/{id}/overrides", { params: { path: { id: userId } } }))).overrides : null),
    [userId],
  );
  const { data, error: loadError, reload } = useLoad(load);
  const path = (permission: string) => ({ params: { path: { id: userId, permission } } });
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
    return err;
  };

  async function save(e: FormEvent) {
    e.preventDefault();
    const body = { effect: form.effect, reason: form.reason.trim(), expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null };
    if (!done(await attempt(() => unwrap(api.PUT("/admin/users/{id}/overrides/{permission}", { ...path(form.permission.trim()), body }))))) setForm(EMPTY);
  }

  return (
    <Card title="Override Izin per Pengguna">
      {!fixed && (
        <form
          className="mb-3 flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            setUserId(input.trim());
          }}
        >
          <Field label="ID pengguna staf" hint="UUID akun staf">
            <Input aria-label="ID pengguna staf" value={input} onChange={(e) => setInput(e.target.value)} />
          </Field>
          <Button type="submit" disabled={!UUID.test(input.trim())}>
            Tampilkan
          </Button>
        </form>
      )}
      <ErrorBanner error={error ?? loadError} />
      {userId && data && (
        <>
          <Table head={["Izin", "Efek", "Alasan", "Kedaluwarsa", "Dibuat", ""]} empty={data.length === 0}>
            {data.map((o) => (
              <tr key={o.permission} className="border-b border-slate-100">
                <td className="px-2 py-2 font-mono text-xs">{o.permission}</td>
                <td className="px-2">{o.effect === "allow" ? <Badge tone="green">Izinkan</Badge> : <Badge tone="rose">Tolak</Badge>}</td>
                <td className="px-2">{o.reason}</td>
                <td className="px-2">{o.expires_at ? formatDateTime(o.expires_at) : "–"}</td>
                <td className="px-2">{formatDateTime(o.created_at)}</td>
                <td className="px-2">
                  <Button variant="secondary" onClick={async () => done(await attempt(() => unwrap(api.DELETE("/admin/users/{id}/overrides/{permission}", path(o.permission)))))}>
                    Hapus
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
          <form onSubmit={save} className="mt-3 flex flex-wrap items-end gap-2">
            <Field label="Izin" hint="mis. patient.read">
              <Input aria-label="Izin override" value={form.permission} onChange={(e) => setForm({ ...form, permission: e.target.value })} />
            </Field>
            <Field label="Efek">
              <Select aria-label="Efek override" value={form.effect} onChange={(e) => setForm({ ...form, effect: e.target.value as Effect })}>
                <option value="allow">Izinkan</option>
                <option value="deny">Tolak</option>
              </Select>
            </Field>
            <Field label="Alasan">
              <Input aria-label="Alasan override" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
            </Field>
            <Field label="Kedaluwarsa" hint="Opsional">
              <Input aria-label="Kedaluwarsa override" type="datetime-local" value={form.expires_at} onChange={(e) => setForm({ ...form, expires_at: e.target.value })} />
            </Field>
            <Button type="submit" disabled={!form.permission.trim() || !form.reason.trim()}>
              Simpan
            </Button>
          </form>
        </>
      )}
    </Card>
  );
}

const NEW_USER = { username: "", full_name: "", role: "", password: "" };

function StaffAccounts() {
  const { state, can } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : null;
  const [form, setForm] = useState(NEW_USER);
  // Kata sandi hanya di state form; dikosongkan setelah dikirim, tidak di-log.
  const [reset, setReset] = useState<{ id: string; password: string } | null>(null);
  const [overridesFor, setOverridesFor] = useState<string | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => Promise.all([unwrap(api.GET("/admin/users")), unwrap(api.GET("/admin/roles"))]), []);
  const { data, error: loadError, reload } = useLoad(load);
  const [users, roles] = data ? [data[0].users, data[1].roles] : [undefined, []];
  const roleName = (code: string) => roles.find((r) => r.code === code)?.name ?? code;
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setError(err);
    if (!err) void reload();
    return err;
  };
  const patch = (id: string, body: { role?: string; is_active?: boolean }) => run(() => unwrap(api.PATCH("/admin/users/{id}", { params: { path: { id } }, body })));

  async function create(e: FormEvent) {
    e.preventDefault();
    const body = { username: form.username.trim().toLowerCase(), full_name: form.full_name.trim(), role: form.role, password: form.password };
    const err = await run(() => unwrap(api.POST("/admin/users", { body })));
    setForm(err ? { ...form, password: "" } : NEW_USER);
  }

  async function resetPassword(e: FormEvent) {
    e.preventDefault();
    if (!reset) return;
    const { id, password } = reset;
    const err = await run(() => unwrap(api.POST("/admin/users/{id}/reset-password", { params: { path: { id } }, body: { password } })));
    setReset(err ? { id, password: "" } : null);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Akun Staf">
        <ErrorBanner error={error ?? loadError} />
        <Table head={["Username", "Nama", "Peran", "Status", "Login terakhir", ""]} empty={users?.length === 0}>
          {users?.map((u) => {
            const self = u.id === me;
            return (
              <tr key={u.id} className="border-b border-slate-100">
                <td className="px-2 py-2 font-mono text-xs">{u.username}</td>
                <td className="px-2">{u.full_name}</td>
                <td className="px-2">
                  {self ? (
                    roleName(u.role)
                  ) : (
                    <Select aria-label={`Peran ${u.username}`} value={u.role} onChange={(e) => void patch(u.id, { role: e.target.value })}>
                      {roles.map((r) => (
                        <option key={r.code} value={r.code}>
                          {r.name}
                        </option>
                      ))}
                    </Select>
                  )}
                </td>
                <td className="flex gap-1 px-2 py-2">
                  {u.is_active ? <Badge tone="green">Aktif</Badge> : <Badge tone="slate">Nonaktif</Badge>}
                  {u.locked_until && new Date(u.locked_until) > new Date() && <Badge tone="amber">Terkunci</Badge>}
                </td>
                <td className="px-2">{u.last_login_at ? formatDateTime(u.last_login_at) : "–"}</td>
                <td className="px-2">
                  {!self && (
                    <div className="flex flex-wrap gap-1">
                      <Button variant="secondary" onClick={() => void patch(u.id, { is_active: !u.is_active })}>
                        {u.is_active ? "Nonaktifkan" : "Aktifkan"}
                      </Button>
                      <Button variant="secondary" onClick={() => setReset(reset?.id === u.id ? null : { id: u.id, password: "" })}>
                        Reset sandi
                      </Button>
                      {can(OVERRIDE) && (
                        <Button variant="secondary" onClick={() => setOverridesFor(overridesFor === u.id ? null : u.id)}>
                          Override
                        </Button>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </Table>
        {reset && (
          <form onSubmit={resetPassword} className="mt-3 flex flex-wrap items-end gap-2">
            <Field label="Kata sandi baru" hint="Minimal 12 karakter; sesi lama dicabut">
              <Input aria-label="Kata sandi baru" type="password" autoComplete="new-password" value={reset.password} onChange={(e) => setReset({ ...reset, password: e.target.value })} />
            </Field>
            <Button type="submit" disabled={reset.password.length < 12}>
              Setel ulang
            </Button>
          </form>
        )}
      </Card>
      {overridesFor && <Overrides key={overridesFor} userId={overridesFor} />}
      <Card title="Tambah Akun Staf">
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <Field label="Username" hint="huruf kecil/angka/._-">
            <Input aria-label="Username baru" maxLength={64} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          </Field>
          <Field label="Nama lengkap">
            <Input aria-label="Nama lengkap staf" maxLength={200} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </Field>
          <Field label="Peran">
            <Select aria-label="Peran staf baru" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="">Pilih peran</option>
              {roles.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Kata sandi awal" hint="Minimal 12 karakter">
            <Input aria-label="Kata sandi awal" type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </Field>
          <Button type="submit" disabled={!form.username.trim() || !form.full_name.trim() || !form.role || form.password.length < 12}>
            Buat akun
          </Button>
        </form>
      </Card>
    </div>
  );
}

const TABS = [
  { label: "Akun Staf", icon: Users, perm: USERS, view: StaffAccounts },
  { label: "Rantai Audit", icon: Link2, perm: AUDIT, view: AuditChain },
  { label: "Override Izin", icon: UserCog, perm: OVERRIDE, view: () => <Overrides /> },
];

export function AccessModule() {
  const { can } = useAuth();
  const tabs = TABS.filter((t) => can(t.perm));
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={ShieldCheck} tabs={tabs}>
        {(tab) => {
          const View = tabs.find((t) => t.label === tab)?.view;
          return View ? <View /> : null;
        }}
      </ModuleLayout>
    </AppShell>
  );
}
