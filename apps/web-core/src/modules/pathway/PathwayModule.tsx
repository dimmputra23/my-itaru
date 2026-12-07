import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Route as RouteIcon } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

export const PATHWAY_TEMPLATE = "pathway.template.manage";
export const PATHWAY_PERMISSIONS = [PATHWAY_TEMPLATE, "rme.cppt.write", "patient.read"];
const TITLE = "Clinical Pathway";

type Template = Schemas["PathwayTemplateView"];
type Category = Schemas["PathwayStepInput"]["category"];

export const CATEGORY: Record<string, string> = {
  asesmen: "Asesmen",
  laboratorium: "Laboratorium",
  radiologi: "Radiologi",
  konsultasi: "Konsultasi",
  tindakan: "Tindakan",
  obat: "Obat",
  nutrisi: "Nutrisi",
  mobilisasi: "Mobilisasi",
  edukasi: "Edukasi",
  rencana_pulang: "Rencana pulang",
};
const STEP = { day_no: "1", category: "asesmen" as Category, activity: "" };
const EMPTY = { code: "", name: "", icd10_code: "", los_days: "3" };

function TemplateForm({ onSaved }: { onSaved: () => void }) {
  const [form, setForm] = useState(EMPTY);
  const [steps, setSteps] = useState([STEP]);
  const [error, setError] = useState<ApiFailure | null>(null);
  const setStep = (i: number, patch: Partial<typeof STEP>) => setSteps(steps.map((s, j) => (j === i ? { ...s, ...patch } : s)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body: Schemas["PathwayTemplateCreate"] = {
      code: form.code.trim().toUpperCase(),
      name: form.name.trim(),
      icd10_code: form.icd10_code.trim().toUpperCase() || null,
      los_days: Number(form.los_days),
      steps: steps.map((s) => ({ day_no: Number(s.day_no), category: s.category, activity: s.activity.trim() })),
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/pathways/templates", { body })));
    setError(err);
    if (!err) {
      setForm(EMPTY);
      setSteps([STEP]);
      onSaved();
    }
  }

  return (
    <Card title="Templat Baru">
      <ErrorBanner error={error} />
      <p className="mb-2 text-xs text-slate-500">Isi templat tidak bisa diubah setelah disimpan; revisi = templat baru, lalu nonaktifkan yang lama.</p>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Kode" hint="Huruf kapital/angka/_/-">
            <Input aria-label="Kode templat" maxLength={32} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
          <Field label="Nama">
            <Input aria-label="Nama templat" maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="ICD-10 (opsional)">
            <Input aria-label="Kode ICD-10 templat" maxLength={8} value={form.icd10_code} onChange={(e) => setForm({ ...form, icd10_code: e.target.value })} />
          </Field>
          <Field label="Lama rawat (hari)">
            <Input aria-label="Lama rawat" type="number" min={1} max={60} value={form.los_days} onChange={(e) => setForm({ ...form, los_days: e.target.value })} />
          </Field>
        </div>
        {steps.map((s, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <Field label="Hari">
              <Input aria-label={`Hari langkah ${i + 1}`} type="number" min={1} max={Number(form.los_days) || 60} value={s.day_no} onChange={(e) => setStep(i, { day_no: e.target.value })} />
            </Field>
            <Field label="Kategori">
              <Select aria-label={`Kategori langkah ${i + 1}`} value={s.category} onChange={(e) => setStep(i, { category: e.target.value as Category })}>
                {Object.entries(CATEGORY).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Aktivitas">
              <Input aria-label={`Aktivitas langkah ${i + 1}`} maxLength={300} value={s.activity} onChange={(e) => setStep(i, { activity: e.target.value })} />
            </Field>
            {steps.length > 1 && (
              <Button type="button" variant="secondary" onClick={() => setSteps(steps.filter((_, j) => j !== i))}>
                Hapus
              </Button>
            )}
          </div>
        ))}
        <div className="flex gap-2">
          <Button type="button" variant="secondary" onClick={() => setSteps([...steps, { ...STEP, day_no: steps.at(-1)?.day_no ?? "1" }])}>
            Tambah langkah
          </Button>
          <Button type="submit" disabled={!form.code.trim() || !form.name.trim() || steps.some((s) => !s.activity.trim())}>
            Simpan templat
          </Button>
        </div>
      </form>
    </Card>
  );
}

function Templates() {
  const { can } = useAuth();
  const manager = can(PATHWAY_TEMPLATE);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/pathways/templates", { params: { query: { active: null } } })), []);
  const { data, error: loadError, reload } = useLoad(load);
  const toggle = async (t: Template) => {
    const err = await attempt(() =>
      unwrap(api.POST("/api/v1/pathways/templates/{template_id}/status", { params: { path: { template_id: t.id } }, body: { is_active: !t.is_active } })),
    );
    setError(err);
    if (!err) void reload();
  };

  return (
    <div className="flex flex-col gap-4">
      <Card title="Templat Clinical Pathway">
        <ErrorBanner error={error ?? loadError} />
        <Table head={["Kode", "Nama", "ICD-10", "Lama rawat", "Langkah", "Status", ""]} empty={data?.length === 0}>
          {data?.map((t) => (
            <tr key={t.id} className="border-b border-slate-100">
              <td className="px-2 py-2 font-mono text-xs">{t.code}</td>
              <td className="px-2">{t.name}</td>
              <td className="px-2 font-mono text-xs">{t.icd10_code ?? "–"}</td>
              <td className="px-2">{t.los_days} hari</td>
              <td className="px-2">{t.step_count}</td>
              <td className="px-2">
                <Badge tone={t.is_active ? "green" : "slate"}>{t.is_active ? "Aktif" : "Nonaktif"}</Badge>
              </td>
              <td className="px-2 py-2">
                {manager && (
                  <Button variant="secondary" onClick={() => void toggle(t)}>
                    {t.is_active ? "Nonaktifkan" : "Aktifkan"}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {manager && <TemplateForm onSaved={() => void reload()} />}
    </div>
  );
}

export function PathwayModule() {
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Pelayanan" icon={RouteIcon} tabs={[{ label: "Templat", icon: RouteIcon }]}>
        {() => <Templates />}
      </ModuleLayout>
    </AppShell>
  );
}
