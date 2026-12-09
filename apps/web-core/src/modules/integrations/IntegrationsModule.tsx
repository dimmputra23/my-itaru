import type { Schemas } from "@myitaru/api-client";
import { type ComponentType, type FormEvent, useCallback, useState } from "react";
import { KeyRound, Mail, Plug, Smartphone, Webhook } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout, type ModuleTab } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

const MANAGE = "admin.api_keys.manage";
const WA_PAIR = "admin.wa.pair";
export const INTEGRATIONS_PERMISSIONS = [MANAGE, WA_PAIR];
const TITLE = "Integrasi & API";

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const when = (v: string | null | undefined) => (v ? formatDateTime(v) : "–");
const Active = ({ on }: { on: boolean }) => <Badge tone={on ? "green" : "slate"}>{on ? "Aktif" : "Nonaktif"}</Badge>;

/** Muat daftar `{items}` + jalankan aksi yang memuat ulang bila sukses. */
function useList<T>(load: () => Promise<Record<string, T[]>>) {
  const [error, setError] = useState<ApiFailure | null>(null);
  const { data, error: loadError, reload } = useLoad(load);
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setError(err);
    if (!err) void reload();
    return err;
  };
  return { items: data?.items, empty: data?.items?.length === 0, error: error ?? loadError, run };
}

function ApiKeys() {
  const EMPTY = { name: "", permissions: "", expires_at: "" };
  const [form, setForm] = useState(EMPTY);
  // Kunci mentah hanya di state komponen ini, ditampilkan sekali; tidak disimpan/di-log.
  const [issued, setIssued] = useState<Schemas["ApiKeyIssued"] | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/admin/api-keys")), []);
  const { items, empty, error, run } = useList(load);

  async function create(e: FormEvent) {
    e.preventDefault();
    const body: Schemas["ApiKeyCreate"] = {
      name: form.name.trim(),
      permissions: list(form.permissions),
      expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null,
    };
    const err = await run(async () => setIssued(await unwrap(api.POST("/api/v1/admin/api-keys", { body }))));
    if (!err) setForm(EMPTY);
  }

  return (
    <div className="flex flex-col gap-4">
      {issued && (
        <Card title="API key baru">
          <p className="mb-2 text-sm text-amber-700">Salin sekarang. Kunci ini tidak akan ditampilkan lagi.</p>
          <code aria-label="API key mentah" className="block break-all rounded bg-slate-100 p-2 font-mono text-xs">
            {issued.secret}
          </code>
          <Button className="mt-2" variant="secondary" onClick={() => setIssued(null)}>
            Sudah disalin
          </Button>
        </Card>
      )}
      <Card title="API Key">
        <ErrorBanner error={error} />
        <Table head={["Nama", "Prefiks", "Izin", "Kedaluwarsa", "Status", ""]} empty={empty}>
          {items?.map((k) => (
            <tr key={k.id} className="border-b border-slate-100">
              <td className="px-2 py-2">{k.name}</td>
              <td className="px-2 font-mono text-xs">{k.key_prefix}</td>
              <td className="px-2 text-xs">{k.permissions.join(", ")}</td>
              <td className="px-2">{when(k.expires_at)}</td>
              <td className="px-2">{k.revoked_at ? <Badge tone="rose">Dicabut</Badge> : <Badge tone="green">Aktif</Badge>}</td>
              <td className="px-2">
                {!k.revoked_at && (
                  <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/admin/api-keys/{key_id}/revoke", { params: { path: { key_id: k.id } } })))}>
                    Cabut
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Buat API Key">
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <Field label="Nama">
            <Input aria-label="Nama API key" maxLength={128} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Izin" hint="Pisahkan dengan koma">
            <Input aria-label="Izin API key" value={form.permissions} onChange={(e) => setForm({ ...form, permissions: e.target.value })} />
          </Field>
          <Field label="Kedaluwarsa" hint="Opsional">
            <Input aria-label="Kedaluwarsa API key" type="datetime-local" value={form.expires_at} onChange={(e) => setForm({ ...form, expires_at: e.target.value })} />
          </Field>
          <Button type="submit" disabled={!form.name.trim() || list(form.permissions).length === 0}>
            Buat
          </Button>
        </form>
      </Card>
    </div>
  );
}

function Webhooks() {
  const EMPTY = { name: "", target_url: "", events: "", credential_env: "" };
  const [form, setForm] = useState(EMPTY);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/admin/webhook-subscriptions")), []);
  const { items, empty, error, run } = useList(load);

  async function create(e: FormEvent) {
    e.preventDefault();
    const body: Schemas["WebhookCreate"] = { name: form.name.trim(), target_url: form.target_url.trim(), events: list(form.events), credential_env: form.credential_env.trim().toUpperCase() };
    if (!(await run(() => unwrap(api.POST("/api/v1/admin/webhook-subscriptions", { body }))))) setForm(EMPTY);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Langganan Webhook">
        <ErrorBanner error={error} />
        <Table head={["Nama", "URL tujuan", "Event", "Env rahasia", "Status", ""]} empty={empty}>
          {items?.map((w) => (
            <tr key={w.id} className="border-b border-slate-100">
              <td className="px-2 py-2">{w.name}</td>
              <td className="px-2 break-all text-xs">{w.target_url}</td>
              <td className="px-2 text-xs">{w.events.join(", ")}</td>
              <td className="px-2 font-mono text-xs">{w.credential_env}</td>
              <td className="px-2">
                <Active on={w.is_active} />
              </td>
              <td className="px-2">
                {w.is_active && (
                  <Button variant="secondary" onClick={() => void run(() => unwrap(api.POST("/api/v1/admin/webhook-subscriptions/{subscription_id}/deactivate", { params: { path: { subscription_id: w.id } } })))}>
                    Nonaktifkan
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Tambah Webhook">
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <Field label="Nama">
            <Input aria-label="Nama webhook" maxLength={128} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="URL tujuan" hint="https://">
            <Input aria-label="URL webhook" maxLength={2048} value={form.target_url} onChange={(e) => setForm({ ...form, target_url: e.target.value })} />
          </Field>
          <Field label="Event" hint="mis. patient.created, encounter.created">
            <Input aria-label="Event webhook" value={form.events} onChange={(e) => setForm({ ...form, events: e.target.value })} />
          </Field>
          <Field label="Env rahasia" hint="WEBHOOK_SECRET_…, nilai di server">
            <Input aria-label="Env rahasia webhook" value={form.credential_env} onChange={(e) => setForm({ ...form, credential_env: e.target.value })} />
          </Field>
          <Button type="submit" disabled={!form.name.trim() || !form.target_url.trim() || list(form.events).length === 0 || !form.credential_env.trim()}>
            Simpan
          </Button>
        </form>
      </Card>
    </div>
  );
}

function Bridges() {
  const EMPTY = { code: "", name: "", base_url: "", credential_env: "" };
  const [form, setForm] = useState(EMPTY);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/admin/external-bridges")), []);
  const { items, empty, error, run } = useList(load);

  async function create(e: FormEvent) {
    e.preventDefault();
    const body: Schemas["BridgeCreate"] = { code: form.code.trim().toLowerCase(), name: form.name.trim(), base_url: form.base_url.trim(), credential_env: form.credential_env.trim().toUpperCase() || null };
    if (!(await run(() => unwrap(api.POST("/api/v1/admin/external-bridges", { body }))))) setForm(EMPTY);
  }
  const path = (id: string) => ({ params: { path: { bridge_id: id } } });

  return (
    <div className="flex flex-col gap-4">
      <Card title="Jembatan Eksternal">
        <ErrorBanner error={error} />
        <Table head={["Kode", "Nama", "Base URL", "Env kredensial", "Status", ""]} empty={empty}>
          {items?.map((b) => (
            <tr key={b.id} className="border-b border-slate-100">
              <td className="px-2 py-2 font-mono text-xs">{b.code}</td>
              <td className="px-2">{b.name}</td>
              <td className="px-2 break-all text-xs">{b.base_url}</td>
              <td className="px-2 font-mono text-xs">{b.credential_env ?? "–"}</td>
              <td className="px-2">
                <Active on={b.is_active} />
              </td>
              <td className="px-2">
                <Button
                  variant="secondary"
                  onClick={() =>
                    void run(() =>
                      b.is_active
                        ? unwrap(api.POST("/api/v1/admin/external-bridges/{bridge_id}/deactivate", path(b.id)))
                        : unwrap(api.PATCH("/api/v1/admin/external-bridges/{bridge_id}", { ...path(b.id), body: { is_active: true } })),
                    )
                  }
                >
                  {b.is_active ? "Nonaktifkan" : "Aktifkan"}
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Tambah Jembatan">
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <Field label="Kode" hint="huruf kecil/angka/_">
            <Input aria-label="Kode jembatan" maxLength={64} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
          <Field label="Nama">
            <Input aria-label="Nama jembatan" maxLength={128} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Base URL">
            <Input aria-label="Base URL jembatan" maxLength={2048} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
          </Field>
          <Field label="Env kredensial" hint="Opsional; nama variabel env, bukan nilainya">
            <Input aria-label="Env kredensial jembatan" maxLength={64} value={form.credential_env} onChange={(e) => setForm({ ...form, credential_env: e.target.value })} />
          </Field>
          <Button type="submit" disabled={!form.code.trim() || !form.name.trim() || !form.base_url.trim()}>
            Simpan
          </Button>
        </form>
      </Card>
    </div>
  );
}

const WA_STATUS: Record<string, { label: string; tone: "green" | "amber" | "rose" | "slate" }> = {
  pairing: { label: "Menunggu pindai", tone: "amber" },
  connected: { label: "Terhubung", tone: "green" },
  disconnected: { label: "Terputus", tone: "slate" },
  failed: { label: "Gagal", tone: "rose" },
  pending: { label: "Antre", tone: "amber" },
  sent: { label: "Terkirim", tone: "green" },
};
const WaBadge = ({ status }: { status: string }) => <Badge tone={WA_STATUS[status]?.tone}>{WA_STATUS[status]?.label ?? status}</Badge>;

function WaDevices() {
  const [name, setName] = useState("");
  // QR hanya di state komponen, tidak di-log.
  const [qr, setQr] = useState<string | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/admin/wa/device-sessions")), []);
  const { items, empty, error, run } = useList(load);

  async function pair(e: FormEvent) {
    e.preventDefault();
    const err = await run(async () => setQr((await unwrap(api.POST("/api/v1/admin/wa/device-sessions/pair", { body: { name: name.trim() } }))).qr ?? null));
    if (!err) setName("");
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Perangkat WhatsApp">
        <ErrorBanner error={error} />
        <Table head={["Nama", "Status", "Terhubung", "Error terakhir"]} empty={empty}>
          {items?.map((d) => (
            <tr key={d.id} className="border-b border-slate-100">
              <td className="px-2 py-2">{d.name}</td>
              <td className="px-2">
                <WaBadge status={d.status} />
              </td>
              <td className="px-2">{when(d.connected_at)}</td>
              <td className="px-2 font-mono text-xs">{d.last_error_code ?? "–"}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Pasangkan Perangkat">
        <form onSubmit={pair} className="flex flex-wrap items-end gap-2">
          <Field label="Nama perangkat">
            <Input aria-label="Nama perangkat WA" maxLength={128} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Button type="submit" disabled={!name.trim()}>
            Pasangkan
          </Button>
        </form>
        {qr && (
          <div className="mt-3">
            <p className="mb-2 text-sm text-slate-600">Pindai dari WhatsApp &gt; Perangkat tertaut.</p>
            {qr.startsWith("data:image/") ? <img src={qr} alt="QR pairing WhatsApp" className="h-56 w-56" /> : <code className="block break-all font-mono text-xs">{qr}</code>}
          </div>
        )}
      </Card>
    </div>
  );
}

type OutboxStatus = "pending" | "sent" | "failed";

function WaOutbox() {
  const [status, setStatus] = useState<OutboxStatus | "">("");
  const load = useCallback(async () => unwrap(api.GET("/api/v1/admin/wa/outbox", { params: { query: { status: status || null } } })), [status]);
  const { items, empty, error } = useList(load);
  return (
    <Card
      title="Outbox WhatsApp"
      actions={
        <Select aria-label="Filter status outbox" value={status} onChange={(e) => setStatus(e.target.value as OutboxStatus | "")}>
          <option value="">Semua</option>
          <option value="pending">Antre</option>
          <option value="sent">Terkirim</option>
          <option value="failed">Gagal</option>
        </Select>
      }
    >
      <ErrorBanner error={error} />
      <p className="mb-2 text-xs text-slate-500">Nomor tujuan dan isi pesan tidak ditampilkan.</p>
      <Table head={["Dibuat", "Status", "Percobaan", "Terkirim", "Error terakhir"]} empty={empty}>
        {items?.map((m) => (
          <tr key={m.id} className="border-b border-slate-100">
            <td className="px-2 py-2">{formatDateTime(m.created_at)}</td>
            <td className="px-2">
              <WaBadge status={m.status} />
            </td>
            <td className="px-2">{m.attempts}</td>
            <td className="px-2">{when(m.sent_at)}</td>
            <td className="px-2 font-mono text-xs">{m.last_error_code ?? "–"}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

const TABS: (ModuleTab & { perm: string; view: ComponentType })[] = [
  { label: "API Key", icon: KeyRound, perm: MANAGE, view: ApiKeys },
  { label: "Webhook", icon: Webhook, perm: MANAGE, view: Webhooks },
  { label: "Jembatan", icon: Plug, perm: MANAGE, view: Bridges },
  { label: "Perangkat WA", icon: Smartphone, perm: WA_PAIR, view: WaDevices },
  { label: "Outbox WA", icon: Mail, perm: WA_PAIR, view: WaOutbox },
];

export function IntegrationsModule() {
  const { can } = useAuth();
  const tabs = TABS.filter((t) => can(t.perm));
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={Plug} tabs={tabs}>
        {(tab) => {
          const View = tabs.find((t) => t.label === tab)?.view;
          return View ? <View /> : null;
        }}
      </ModuleLayout>
    </AppShell>
  );
}
