import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { CATEGORY } from "../pathway/PathwayModule";

type Step = Schemas["PathwayStepView"];
type Kind = NonNullable<Schemas["PathwayRecordCreate"]["variance_kind"]>;
type Data = { pathway: Schemas["EncounterPathwayView"]; preview: Schemas["PathwayTemplateDetail"] | null; templates: Schemas["PathwayTemplateView"][] };

const KIND: Record<Kind, string> = { pasien: "Pasien", klinisi: "Klinisi", sistem: "Sistem" };

export function PathwayTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can } = useAuth();
  const [chosen, setChosen] = useState("");
  const [varianceOf, setVarianceOf] = useState<Step | null>(null);
  const [kind, setKind] = useState<Kind>("pasien");
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const load = useCallback(async (): Promise<Data> => {
    const pathway = await unwrap(api.GET("/api/v1/encounters/{encounter_id}/pathway", { params: { path: { encounter_id: encounterId } } }));
    if (pathway.template) return { pathway, preview: null, templates: [] };
    const templates = await unwrap(api.GET("/api/v1/pathways/templates"));
    const preview = chosen ? await unwrap(api.GET("/api/v1/pathways/templates/{template_id}", { params: { path: { template_id: chosen } } })) : null;
    return { pathway, preview, templates };
  }, [encounterId, chosen]);
  const { data, error, reload } = useLoad<Data>(load);
  const writer = can("rme.cppt.write") && (status === "arrived" || status === "in-progress");

  async function record(step: Step, outcome: "achieved" | "variance") {
    const body: Schemas["PathwayRecordCreate"] =
      outcome === "achieved" ? { step_id: step.id, outcome } : { step_id: step.id, outcome, variance_kind: kind, reason: reason.trim() };
    const err = await attempt(() => unwrap(api.POST("/api/v1/encounters/{encounter_id}/pathway/records", { params: { path: { encounter_id: encounterId } }, body })));
    setActionError(err);
    if (!err) {
      setVarianceOf(null);
      setReason("");
      await reload();
    }
  }

  const template = data?.pathway.template ?? data?.preview?.template;
  const steps = data?.pathway.template ? data.pathway.steps : (data?.preview?.steps ?? []);
  const records = new Map((data?.pathway.records ?? []).map((r) => [r.step_id, r]));
  const variances = data?.pathway.records.filter((r) => r.outcome === "variance").length ?? 0;

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {data && !data.pathway.template && (
        <Card title="Pilih Clinical Pathway">
          <p className="mb-2 text-xs text-slate-500">Templat ditetapkan saat langkah pertama dicatat.</p>
          <div className="max-w-md">
            <Field label="Templat">
              <Select aria-label="Templat pathway" value={chosen} onChange={(e) => setChosen(e.target.value)}>
                <option value="">— pilih —</option>
                {data.templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.code} · {t.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </Card>
      )}
      {template && (
        <Card title={`${template.code} · ${template.name}`}>
          <p className="mb-3 text-sm text-slate-600">
            Lama rawat {template.los_days} hari · {records.size}/{steps.length} langkah dicatat · {variances} varians
          </p>
          <ul className="flex flex-col gap-2">
            {steps.map((s) => {
              const r = records.get(s.id);
              return (
                <li key={s.id} className="rounded-xl border border-slate-200 p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      <span className="font-bold text-navy">Hari {s.day_no}</span> · {CATEGORY[s.category] ?? s.category} · {s.activity}
                    </span>
                    {r ? (
                      <Badge tone={r.outcome === "achieved" ? "green" : "rose"}>{r.outcome === "achieved" ? "Tercapai" : `Varians ${KIND[r.variance_kind as Kind] ?? ""}`}</Badge>
                    ) : (
                      writer && (
                        <span className="flex gap-1">
                          <Button onClick={() => void record(s, "achieved")}>Tercapai</Button>
                          <Button variant="secondary" onClick={() => setVarianceOf(s)}>
                            Varians
                          </Button>
                        </span>
                      )
                    )}
                  </div>
                  {r && (
                    <p className="mt-1 text-xs text-slate-500">
                      {formatDateTime(r.recorded_at)} · {r.recorded_by_name}
                      {r.reason && ` · ${r.reason}`}
                    </p>
                  )}
                  {varianceOf?.id === s.id && (
                    <div className="mt-2 flex flex-wrap items-end gap-2">
                      <Field label="Jenis varians">
                        <Select aria-label="Jenis varians" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                          {Object.entries(KIND).map(([v, l]) => (
                            <option key={v} value={v}>
                              {l}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field label="Alasan">
                        <Input aria-label="Alasan varians" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
                      </Field>
                      <Button disabled={!reason.trim()} onClick={() => void record(s, "variance")}>
                        Simpan varians
                      </Button>
                      <Button variant="secondary" onClick={() => setVarianceOf(null)}>
                        Batal
                      </Button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </div>
  );
}
