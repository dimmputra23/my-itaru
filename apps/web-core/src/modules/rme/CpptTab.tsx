import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { NoteBody, TextArea } from "./shared";

type Entry = Schemas["CpptView"];
type Profession = Schemas["CpptCreate"]["profession"];
const PROFESSIONS: [Profession, string][] = [
  ["dokter", "Dokter"],
  ["perawat", "Perawat"],
  ["bidan", "Bidan"],
  ["apoteker", "Apoteker"],
  ["gizi", "Gizi"],
  ["rehab", "Rehab Medik"],
  ["lainnya", "Lainnya"],
];
const EMPTY = { subjective: "", objective: "", assessment: "", plan: "", instruction: "" };

export function CpptTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const load = useCallback(
    async () =>
      (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/cppt", { params: { path: { encounter_id: encounterId } } }))).cppt_entries ?? [],
    [encounterId],
  );
  const { data: entries, error, reload } = useLoad<Entry[]>(load);
  const [form, setForm] = useState(EMPTY);
  const [profession, setProfession] = useState<Profession>(can("rme.soap.write") ? "dokter" : "perawat");
  const [addendumOf, setAddendumOf] = useState<Entry | null>(null);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const writer = can("rme.cppt.write");
  const open = status === "arrived" || status === "in-progress";
  const soapEmpty = ![form.subjective, form.objective, form.assessment, form.plan].some((v) => v.trim());
  const body = {
    subjective: form.subjective.trim() || null,
    objective: form.objective.trim() || null,
    assessment: form.assessment.trim() || null,
    plan: form.plan.trim() || null,
    instruction: form.instruction.trim() || null,
  };

  async function run(action: () => Promise<unknown>) {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      setForm(EMPTY);
      setAddendumOf(null);
      await reload();
    }
  }

  const save = () =>
    run(() =>
      addendumOf
        ? unwrap(api.POST("/api/v1/cppt/{entry_id}/addenda", { params: { path: { entry_id: addendumOf.id } }, body: { ...body, profession } }))
        : unwrap(api.POST("/api/v1/encounters/{encounter_id}/cppt", { params: { path: { encounter_id: encounterId } }, body: { ...body, profession } })),
    );
  const verify = (e: Entry) => run(() => unwrap(api.POST("/api/v1/cppt/{entry_id}/verify", { params: { path: { entry_id: e.id } } })));

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {writer && !open && !addendumOf && <p className="text-sm text-amber-800">Kunjungan sudah ditutup; koreksi CPPT lewat addendum.</p>}
      {writer && (open || addendumOf) && (
        <Card title={addendumOf ? "Addendum CPPT" : "Entri CPPT baru"}>
          <div className="mb-3 max-w-xs">
            <Field label="Profesi pemberi asuhan">
              <Select value={profession} onChange={(e) => setProfession(e.target.value as Profession)}>
                {PROFESSIONS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <TextArea label="S" value={form.subjective} onChange={(v) => setForm({ ...form, subjective: v })} />
            <TextArea label="O" value={form.objective} onChange={(v) => setForm({ ...form, objective: v })} />
            <TextArea label="A" value={form.assessment} onChange={(v) => setForm({ ...form, assessment: v })} />
            <TextArea label="P" value={form.plan} onChange={(v) => setForm({ ...form, plan: v })} />
            <TextArea label="Instruksi PPA" value={form.instruction} onChange={(v) => setForm({ ...form, instruction: v })} />
          </div>
          <p className="mt-2 text-xs text-slate-500">CPPT langsung terkunci setelah disimpan; koreksi hanya lewat addendum.</p>
          <div className="mt-3 flex gap-2">
            <Button onClick={() => void save()} disabled={soapEmpty}>
              Simpan
            </Button>
            {addendumOf && (
              <Button variant="secondary" onClick={() => setAddendumOf(null)}>
                Batal
              </Button>
            )}
          </div>
        </Card>
      )}
      <Card title="CPPT">
        {entries?.length === 0 && <p className="text-sm text-slate-600">Belum ada entri CPPT.</p>}
        <ul className="flex flex-col gap-3">
          {entries?.map((e) => (
            <li key={e.id} className={`rounded-xl border border-slate-200 p-3 ${e.amends_id ? "ml-6 border-l-4 border-l-blue-300" : ""}`}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                <span>
                  {formatDateTime(e.created_at)} · <span className="font-semibold capitalize">{e.profession}</span>
                </span>
                <span className="flex gap-1">
                  {e.amends_id && <Badge tone="blue">Addendum</Badge>}
                  {e.verified_at ? <Badge tone="green">Diverifikasi DPJP</Badge> : <Badge tone="amber">Belum diverifikasi</Badge>}
                </span>
              </div>
              <NoteBody parts={[["S", e.subjective], ["O", e.objective], ["A", e.assessment], ["P", e.plan], ["I", e.instruction]]} />
              <div className="mt-2 flex gap-2">
                {!e.verified_at && can("rme.soap.write") && e.author_id !== me && (
                  <Button onClick={() => void verify(e)}>Verifikasi DPJP</Button>
                )}
                {writer && (
                  <Button variant="secondary" onClick={() => setAddendumOf(e)}>
                    Addendum
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
