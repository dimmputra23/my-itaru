import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { LockBadge, NoteBody, TextArea, notInProgress } from "./shared";

type Soap = Schemas["SoapView"];
type Body = Schemas["SoapBody"];
const EMPTY = { subjective: "", objective: "", assessment: "", plan: "" };

const toBody = (f: typeof EMPTY): Body => ({
  subjective: f.subjective.trim() || null,
  objective: f.objective.trim() || null,
  assessment: f.assessment.trim() || null,
  plan: f.plan.trim() || null,
});

export function SoapTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can, state } = useAuth();
  const me = state.status === "authenticated" ? state.user.id : "";
  const path = { params: { path: { encounter_id: encounterId } } };
  const load = useCallback(
    async () =>
      (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/soap", { params: { path: { encounter_id: encounterId } } }))).soap_notes ?? [],
    [encounterId],
  );
  const { data: notes, error, reload } = useLoad<Soap[]>(load);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState<Soap | null>(null);
  const [addendumOf, setAddendumOf] = useState<Soap | null>(null);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const writer = can("rme.soap.write");
  const blocked = notInProgress(status);
  const empty = !Object.values(form).some((v) => v.trim());

  function startEdit(n: Soap | null, addendum: Soap | null = null) {
    setEditing(n);
    setAddendumOf(addendum);
    setForm(n ? { subjective: n.subjective ?? "", objective: n.objective ?? "", assessment: n.assessment ?? "", plan: n.plan ?? "" } : EMPTY);
  }

  async function run(action: () => Promise<unknown>) {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      startEdit(null);
      await reload();
    }
  }

  const save = () =>
    run(() =>
      addendumOf
        ? unwrap(api.POST("/api/v1/soap-notes/{note_id}/addenda", { params: { path: { note_id: addendumOf.id } }, body: toBody(form) }))
        : editing
          ? unwrap(api.PUT("/api/v1/soap-notes/{note_id}", { params: { path: { note_id: editing.id } }, body: toBody(form) }))
          : unwrap(api.POST("/api/v1/encounters/{encounter_id}/soap", { ...path, body: toBody(form) })),
    );
  const lock = (n: Soap) => run(() => unwrap(api.POST("/api/v1/soap-notes/{note_id}/lock", { params: { path: { note_id: n.id } } })));

  const showForm = writer && (addendumOf || editing || !blocked);
  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {writer && blocked && !addendumOf && <p className="text-sm text-amber-800">{blocked}</p>}
      {showForm && (
        <Card title={addendumOf ? "Addendum SOAP" : editing ? "Ubah draf SOAP" : "SOAP baru"}>
          <div className="grid gap-3 md:grid-cols-2">
            <TextArea label="S — Subjective" value={form.subjective} onChange={(v) => setForm({ ...form, subjective: v })} />
            <TextArea label="O — Objective" value={form.objective} onChange={(v) => setForm({ ...form, objective: v })} />
            <TextArea label="A — Assessment" value={form.assessment} onChange={(v) => setForm({ ...form, assessment: v })} />
            <TextArea label="P — Plan" value={form.plan} onChange={(v) => setForm({ ...form, plan: v })} />
          </div>
          <div className="mt-3 flex gap-2">
            <Button onClick={() => void save()} disabled={empty}>
              {addendumOf ? "Simpan addendum" : "Simpan draf"}
            </Button>
            {(editing || addendumOf) && (
              <Button variant="secondary" onClick={() => startEdit(null)}>
                Batal
              </Button>
            )}
          </div>
        </Card>
      )}
      <Card title="Catatan SOAP">
        {notes?.length === 0 && <p className="text-sm text-slate-600">Belum ada catatan SOAP.</p>}
        <ul className="flex flex-col gap-3">
          {notes?.map((n) => (
            <li key={n.id} className={`rounded-xl border border-slate-200 p-3 ${n.amends_id ? "ml-6 border-l-4 border-l-blue-300" : ""}`}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                <span>{formatDateTime(n.created_at)}</span>
                <LockBadge locked={!!n.locked_at} addendum={!!n.amends_id} />
              </div>
              <NoteBody parts={[["S", n.subjective], ["O", n.objective], ["A", n.assessment], ["P", n.plan]]} />
              {writer && (
                <div className="mt-2 flex gap-2">
                  {!n.locked_at && n.author_id === me && (
                    <>
                      <Button variant="secondary" onClick={() => startEdit(n)}>
                        Ubah
                      </Button>
                      <Button onClick={() => void lock(n)}>Kunci</Button>
                    </>
                  )}
                  {n.locked_at && (
                    <Button variant="secondary" onClick={() => startEdit(null, n)}>
                      Addendum
                    </Button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
