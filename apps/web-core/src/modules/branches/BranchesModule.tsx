import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { ArrowLeftRight, Building2, Network } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

export const MANAGE = "admin.branches.manage";
const REGISTER = "patient.register";
export const BRANCH_PERMISSIONS = [MANAGE, REGISTER, "patient.read"];

type Branch = Schemas["BranchView"];
type Transfer = Schemas["TransferView"];
type ConfigKey = "timezone" | "kode_ppk_bpjs" | "satusehat_organization_id" | "jam_operasional";
type TransferStatus = "requested" | "accepted" | "completed" | "rejected" | "cancelled";

const KIND: Record<string, string> = { rumah_sakit: "Rumah sakit", klinik: "Klinik" };
const CONFIG: Record<ConfigKey, string> = {
  timezone: "Zona waktu (IANA)",
  kode_ppk_bpjs: "Kode PPK BPJS",
  satusehat_organization_id: "ID Organisasi SATUSEHAT",
  jam_operasional: "Jam operasional",
};
const TRANSFER_STATUS: Record<TransferStatus, string> = { requested: "Diajukan", accepted: "Diterima", completed: "Selesai", rejected: "Ditolak", cancelled: "Dibatalkan" };

function BranchConfigs({ branch }: { branch: Branch }) {
  const [key, setKey] = useState<ConfigKey>("timezone");
  const [value, setValue] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const path = { params: { path: { branch_id: branch.id } } };
  const load = useCallback(async () => unwrap(api.GET("/api/v1/branches/{branch_id}/configs", { params: { path: { branch_id: branch.id } } })), [branch.id]);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) {
      setValue("");
      void reload();
    }
  };

  return (
    <Card title={`Konfigurasi ${branch.name}`}>
      <ErrorBanner error={error ?? loadError} />
      <p className="mb-2 text-xs text-slate-500">Hanya nilai non-rahasia. Kredensial integrasi tetap lewat env server.</p>
      <Table head={["Kunci", "Nilai", "Diubah", ""]} empty={data?.length === 0}>
        {data?.map((c) => (
          <tr key={c.key}>
            <td className="px-2 py-2">{CONFIG[c.key as ConfigKey] ?? c.key}</td>
            <td className="px-2 py-2">{c.value}</td>
            <td className="px-2 py-2 text-xs text-slate-500">
              {c.updated_by_name} · {formatDateTime(c.updated_at)}
            </td>
            <td className="px-2 py-2">
              <Button variant="secondary" onClick={async () => done(await attempt(() => unwrap(api.DELETE("/api/v1/branches/{branch_id}/configs/{key}", { params: { path: { branch_id: branch.id, key: c.key as ConfigKey } } }))))}>
                Hapus
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <form
        className="mt-3 flex flex-wrap items-end gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          done(await attempt(() => unwrap(api.PUT("/api/v1/branches/{branch_id}/configs/{key}", { params: { path: { ...path.params.path, key } }, body: { value } }))));
        }}
      >
        <Field label="Kunci">
          <Select aria-label="Kunci konfigurasi" value={key} onChange={(e) => setKey(e.target.value as ConfigKey)}>
            {Object.entries(CONFIG).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Nilai">
          <Input aria-label="Nilai konfigurasi" maxLength={500} value={value} onChange={(e) => setValue(e.target.value)} />
        </Field>
        <Button type="submit" disabled={!value.trim()}>
          Simpan
        </Button>
      </form>
    </Card>
  );
}

function Branches() {
  const { can } = useAuth();
  const manage = can(MANAGE);
  const [form, setForm] = useState({ code: "", name: "", kind: "klinik", address: "", phone: "", is_main: false });
  const [selected, setSelected] = useState<Branch | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/branches", { params: { query: { include_inactive: true } } })), []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };
  const patch = async (b: Branch, body: Schemas["BranchUpdate"]) => done(await attempt(() => unwrap(api.PATCH("/api/v1/branches/{branch_id}", { params: { path: { branch_id: b.id } }, body }))));

  async function create(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(api.POST("/api/v1/branches", { body: { ...form, kind: form.kind as "klinik" | "rumah_sakit", address: form.address.trim() || null, phone: form.phone.trim() || null } })),
    );
    if (!err) setForm({ code: "", name: "", kind: "klinik", address: "", phone: "", is_main: false });
    done(err);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Cabang Faskes">
        <ErrorBanner error={error ?? loadError} />
        <Table head={["Kode", "Nama", "Jenis", "Kontak", "Status", ""]} empty={data?.length === 0}>
          {data?.map((b) => (
            <tr key={b.id}>
              <td className="px-2 py-2 font-mono">{b.code}</td>
              <td className="px-2 py-2">
                {b.name} {b.is_main && <Badge tone="blue">Induk</Badge>}
                {b.address && <div className="text-xs text-slate-500">{b.address}</div>}
              </td>
              <td className="px-2 py-2">{KIND[b.kind] ?? b.kind}</td>
              <td className="px-2 py-2">{b.phone ?? "—"}</td>
              <td className="px-2 py-2">
                <Badge tone={b.status === "active" ? "green" : "slate"}>{b.status === "active" ? "Aktif" : "Nonaktif"}</Badge>
              </td>
              <td className="px-2 py-2">
                {manage && (
                  <div className="flex flex-wrap gap-1">
                    {!b.is_main && b.status === "active" && (
                      <Button variant="secondary" onClick={() => patch(b, { is_main: true })}>
                        Jadikan induk
                      </Button>
                    )}
                    {!b.is_main && (
                      <Button variant="secondary" onClick={() => patch(b, { status: b.status === "active" ? "inactive" : "active" })}>
                        {b.status === "active" ? "Nonaktifkan" : "Aktifkan"}
                      </Button>
                    )}
                    <Button variant="secondary" onClick={() => setSelected(selected?.id === b.id ? null : b)}>
                      Konfigurasi
                    </Button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {manage && selected && <BranchConfigs key={selected.id} branch={selected} />}
      {manage && (
        <Card title="Tambah Cabang">
          <form onSubmit={create} className="flex flex-wrap items-end gap-2">
            <Field label="Kode" hint="2–16 huruf kapital/angka">
              <Input aria-label="Kode cabang" maxLength={16} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} />
            </Field>
            <Field label="Nama">
              <Input aria-label="Nama cabang" maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <Field label="Jenis">
              <Select aria-label="Jenis cabang" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                {Object.entries(KIND).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Alamat">
              <Input aria-label="Alamat cabang" maxLength={500} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </Field>
            <Field label="Telepon">
              <Input aria-label="Telepon cabang" maxLength={20} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </Field>
            <label className="flex items-center gap-1 text-sm">
              <input type="checkbox" checked={form.is_main} onChange={(e) => setForm({ ...form, is_main: e.target.checked })} /> Cabang induk
            </label>
            <Button type="submit" disabled={!/^[A-Z0-9]{2,16}$/.test(form.code) || !form.name.trim()}>
              Tambah
            </Button>
          </form>
        </Card>
      )}
    </div>
  );
}

function TransferActions({ t, onDone }: { t: Transfer; onDone: (err: ApiFailure | null) => void }) {
  const [note, setNote] = useState("");
  const path = { params: { path: { transfer_id: t.id } } };
  const run = async (fn: () => Promise<unknown>) => onDone(await attempt(fn));
  if (t.status !== "requested" && t.status !== "accepted") return <span className="text-xs text-slate-500">{t.decision_note ?? ""}</span>;
  return (
    <div className="flex flex-wrap items-end gap-1">
      {t.status === "requested" ? (
        <Button onClick={() => run(() => unwrap(api.POST("/api/v1/branch-transfers/{transfer_id}/accept", path)))}>Terima</Button>
      ) : (
        <Button onClick={() => run(() => unwrap(api.POST("/api/v1/branch-transfers/{transfer_id}/complete", path)))}>Pasien tiba</Button>
      )}
      <Input aria-label="Alasan tolak/batal" placeholder="Alasan tolak/batal" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      {t.status === "requested" && (
        <Button variant="secondary" disabled={!note.trim()} onClick={() => run(() => unwrap(api.POST("/api/v1/branch-transfers/{transfer_id}/reject", { ...path, body: { note } })))}>
          Tolak
        </Button>
      )}
      <Button variant="secondary" disabled={!note.trim()} onClick={() => run(() => unwrap(api.POST("/api/v1/branch-transfers/{transfer_id}/cancel", { ...path, body: { note } })))}>
        Batal
      </Button>
    </div>
  );
}

function Transfers() {
  const { can } = useAuth();
  const write = can(REGISTER);
  const [filter, setFilter] = useState<TransferStatus | "">("");
  const [mrn, setMrn] = useState("");
  const [form, setForm] = useState({ from: "", to: "", reason: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => {
    const [transfers, branches] = await Promise.all([
      unwrap(api.GET("/api/v1/branch-transfers", { params: { query: filter ? { status: filter } : {} } })),
      unwrap(api.GET("/api/v1/branches")),
    ]);
    return { transfers, branches };
  }, [filter]);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };

  async function create(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(async () => {
      const patient = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients?.[0];
      if (!patient) throw new ApiFailure(404, "PATIENT_NOT_FOUND", "Pasien dengan No. RM tersebut tidak ditemukan.");
      await unwrap(api.POST("/api/v1/branch-transfers", { body: { patient_id: patient.id, from_branch_id: form.from, to_branch_id: form.to, reason: form.reason } }));
    });
    if (!err) {
      setMrn("");
      setForm({ from: "", to: "", reason: "" });
    }
    done(err);
  }

  const branchSelect = (label: string, value: string, set: (v: string) => void) => (
    <Field label={label}>
      <Select aria-label={label} value={value} onChange={(e) => set(e.target.value)}>
        <option value="">Pilih…</option>
        {data?.branches.map((b) => (
          <option key={b.id} value={b.id}>
            {b.code} · {b.name}
          </option>
        ))}
      </Select>
    </Field>
  );

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Transfer Antar Cabang"
        actions={
          <Select aria-label="Filter transfer" value={filter} onChange={(e) => setFilter(e.target.value as TransferStatus | "")}>
            <option value="">Aktif</option>
            {Object.entries(TRANSFER_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
        }
      >
        <ErrorBanner error={error ?? loadError} />
        <Table head={["Pasien", "Asal → Tujuan", "Alasan", "Status", "Diajukan", ""]} empty={data?.transfers.length === 0}>
          {data?.transfers.map((t) => (
            <tr key={t.id}>
              <td className="px-2 py-2">
                {t.patient_name}
                <div className="font-mono text-xs text-slate-500">{t.mrn}</div>
              </td>
              <td className="px-2 py-2">
                {t.from_branch_name} → {t.to_branch_name}
              </td>
              <td className="px-2 py-2">{t.reason}</td>
              <td className="px-2 py-2">
                <Badge tone={t.status === "completed" ? "green" : t.status === "rejected" || t.status === "cancelled" ? "slate" : "amber"}>{TRANSFER_STATUS[t.status as TransferStatus] ?? t.status}</Badge>
              </td>
              <td className="px-2 py-2 text-xs text-slate-500">
                {t.requested_by_name} · {formatDateTime(t.requested_at)}
              </td>
              <td className="px-2 py-2">{write && <TransferActions t={t} onDone={done} />}</td>
            </tr>
          ))}
        </Table>
      </Card>
      {write && (
        <Card title="Ajukan Transfer">
          <form onSubmit={create} className="flex flex-wrap items-end gap-2">
            <Field label="No. RM">
              <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
            </Field>
            {branchSelect("Cabang asal", form.from, (from) => setForm({ ...form, from }))}
            {branchSelect("Cabang tujuan", form.to, (to) => setForm({ ...form, to }))}
            <Field label="Alasan">
              <Input aria-label="Alasan transfer" maxLength={1000} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
            </Field>
            <Button type="submit" disabled={mrn.replace(/\D/g, "").length !== 8 || !form.from || !form.to || form.from === form.to || !form.reason.trim()}>
              Ajukan
            </Button>
          </form>
        </Card>
      )}
    </div>
  );
}

const TITLE = "Multi-Cabang";

export function BranchesModule() {
  const tabs = [
    { label: "Cabang", icon: Building2 },
    { label: "Transfer", icon: ArrowLeftRight },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={Network} tabs={tabs}>
        {(tab) => (tab === "Transfer" ? <Transfers /> : <Branches />)}
      </ModuleLayout>
    </AppShell>
  );
}
