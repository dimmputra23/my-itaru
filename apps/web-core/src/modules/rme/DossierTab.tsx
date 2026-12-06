import type { Schemas } from "@myitaru/api-client";
import { useCallback, useMemo, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { DossierFields } from "./DossierFields";
import { type FormDef, type RawForm, fromData, toData } from "./dossierForm";

type Dossier = Schemas["DossierView"];
type Editing = { form: FormDef; dossier: Dossier | null; mode: "draft" | "addendum" };

export function DossierTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const loadForms = useCallback(async () => (await unwrap(api.GET("/api/v1/dossier-forms"))).forms as unknown as FormDef[], []);
  const loadDossiers = useCallback(
    async () => (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/dossiers", { params: { path: { encounter_id: encounterId } } }))).dossiers ?? [],
    [encounterId],
  );
  const forms = useLoad<FormDef[]>(loadForms);
  const dossiers = useLoad<Dossier[]>(loadDossiers);
  const byCode = useMemo(() => new Map((forms.data ?? []).map((f) => [f.code, f])), [forms.data]);
  const writable = (forms.data ?? []).filter((f) => can(...f.write));
  const open = status === "arrived" || status === "in-progress";

  const [newCode, setNewCode] = useState("");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [raw, setRaw] = useState<RawForm>({});
  const [actionError, setActionError] = useState<ApiFailure | null>(null);

  function edit(form: FormDef, dossier: Dossier | null, mode: Editing["mode"] = "draft") {
    setEditing({ form, dossier, mode });
    setRaw(fromData(form.fields, (dossier?.data ?? {}) as Record<string, unknown>));
    setActionError(null);
  }

  async function save(finalize: boolean) {
    if (!editing) return;
    const data = toData(editing.form.fields, raw);
    let saved: Dossier | null = null;
    const err = await attempt(async () => {
      const { form, dossier, mode } = editing;
      if (mode === "addendum" && dossier) {
        saved = await unwrap(api.POST("/api/v1/dossiers/{dossier_id}/addenda", { params: { path: { dossier_id: dossier.id } }, body: { data } }));
      } else if (dossier) {
        saved = await unwrap(api.PUT("/api/v1/dossiers/{dossier_id}", { params: { path: { dossier_id: dossier.id } }, body: { data } }));
      } else {
        saved = await unwrap(
          api.POST("/api/v1/encounters/{encounter_id}/dossiers", { params: { path: { encounter_id: encounterId } }, body: { form_code: form.code, data } }),
        );
      }
      if (finalize && mode === "draft" && saved) {
        saved = await unwrap(api.POST("/api/v1/dossiers/{dossier_id}/finalize", { params: { path: { dossier_id: (saved as Dossier).id } } }));
      }
    });
    setActionError(err);
    await dossiers.reload();
    if (saved) {
      const s = saved as Dossier;
      // Tetap di editor untuk draf (agar skor/kekurangan dari server terlihat); tutup bila final.
      if (s.finalized_at) setEditing(null);
      else setEditing({ ...editing, dossier: s, mode: "draft" });
    }
  }

  const current = editing?.dossier && dossiers.data?.find((d) => d.id === editing.dossier?.id);
  const readOnly = !!editing && editing.mode === "draft" && !!editing.dossier?.finalized_at;

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={forms.error ?? dossiers.error ?? actionError} />
      {open && writable.length > 0 && (
        <Card title="Isi form dossier">
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Form">
              <Select value={newCode} onChange={(e) => setNewCode(e.target.value)}>
                <option value="">Pilih form</option>
                {writable.map((f) => (
                  <option key={f.code} value={f.code}>
                    {f.title}
                  </option>
                ))}
              </Select>
            </Field>
            <Button disabled={!newCode} onClick={() => byCode.get(newCode) && edit(byCode.get(newCode) as FormDef, null)}>
              Buat draf
            </Button>
          </div>
        </Card>
      )}
      {!open && <p className="text-sm text-amber-800">Kunjungan sudah ditutup; form baru tidak bisa dibuat, koreksi lewat addendum.</p>}

      {editing && (
        <Card
          title={`${editing.form.title}${editing.mode === "addendum" ? " — Addendum" : editing.dossier ? "" : " — Draf baru"}`}
          actions={
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Tutup
            </Button>
          }
        >
          {current && <ScoreLine dossier={current} form={editing.form} />}
          <DossierFields fields={editing.form.fields} raw={raw} onChange={setRaw} disabled={readOnly} />
          {!readOnly && (
            <div className="mt-4 flex flex-wrap gap-2">
              {editing.mode === "addendum" ? (
                <Button onClick={() => void save(false)}>Simpan addendum (final)</Button>
              ) : (
                <>
                  <Button variant="secondary" onClick={() => void save(false)}>
                    Simpan draf
                  </Button>
                  <Button onClick={() => void save(true)}>Simpan & finalisasi</Button>
                </>
              )}
            </div>
          )}
        </Card>
      )}

      <Card title="Form tersimpan">
        {dossiers.data?.length === 0 && <p className="text-sm text-slate-600">Belum ada form dossier pada kunjungan ini.</p>}
        <ul className="divide-y divide-slate-100">
          {dossiers.data?.map((d) => {
            const form = byCode.get(d.form_code);
            return (
              <li key={d.id} className={`flex flex-wrap items-center justify-between gap-2 py-2 text-sm ${d.amends_id ? "pl-6" : ""}`}>
                <span>
                  <span className="font-semibold">{form?.title ?? d.form_code}</span>
                  <span className="block text-xs text-slate-500">{formatDateTime(d.created_at)}</span>
                </span>
                <span className="flex flex-wrap items-center gap-2">
                  {d.score !== null && (
                    <Badge tone="blue">
                      Skor {d.score} {form?.score?.unit !== "poin" ? form?.score?.unit : ""}
                      {d.score_label ? ` · ${d.score_label}` : ""}
                    </Badge>
                  )}
                  {d.amends_id && <Badge tone="blue">Addendum</Badge>}
                  {d.finalized_at ? <Badge tone="green">Final</Badge> : <Badge tone="amber">Draf</Badge>}
                  {d.missing_required.length > 0 && <Badge tone="rose">Belum lengkap ({d.missing_required.length})</Badge>}
                  {form && (
                    <Button variant="secondary" onClick={() => edit(form, d, "draft")}>
                      {!d.finalized_at && d.author_id === me && open ? "Lanjutkan" : "Lihat"}
                    </Button>
                  )}
                  {form && d.finalized_at && can(...form.write) && (
                    <Button variant="secondary" onClick={() => edit(form, d, "addendum")}>
                      Addendum
                    </Button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
}

function ScoreLine({ dossier, form }: { dossier: Dossier; form: FormDef }) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-2 text-sm">
      {form.score &&
        (dossier.score !== null ? (
          <span>
            Skor server: <b>{dossier.score}</b> {form.score.unit} {dossier.score_label && <Badge tone="blue">{dossier.score_label}</Badge>}
          </span>
        ) : (
          <span className="text-slate-600">Skor dihitung server setelah semua item skor terisi.</span>
        ))}
      {dossier.missing_required.length > 0 ? (
        <span className="text-rose-700">Belum diisi: {dossier.missing_required.map((c) => form.fields.find((f) => f.code === c)?.label ?? c).join(", ")}</span>
      ) : (
        <span className="text-emerald-700">Field wajib lengkap.</span>
      )}
    </div>
  );
}
