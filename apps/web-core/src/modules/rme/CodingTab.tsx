import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { CodeSearch } from "./CodeSearch";
import { notInProgress } from "./shared";

type Diagnosis = Schemas["DiagnosisView"];
type Procedure = Schemas["ProcedureView"];
type Code = Schemas["CodeView"];

export function DiagnosisTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can } = useAuth();
  const path = { params: { path: { encounter_id: encounterId } } };
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/diagnoses", { params: { path: { encounter_id: encounterId } } }))).diagnoses ?? [],
    [encounterId],
  );
  const { data, error, reload } = useLoad<Diagnosis[]>(load);
  const [picked, setPicked] = useState<Code | null>(null);
  const [rank, setRank] = useState<Schemas["DiagnosisBody"]["rank"]>("primary");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const writer = can("rme.icd.write");
  const blocked = notInProgress(status);

  async function run(action: () => Promise<unknown>) {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      setPicked(null);
      await reload();
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {writer && blocked && <p className="text-sm text-amber-800">{blocked}</p>}
      {writer && !blocked && (
        <Card title="Tambah diagnosis ICD-10">
          <div className="grid gap-3 md:grid-cols-[1fr_12rem]">
            <CodeSearch kind="icd10" onPick={setPicked} />
            <div className="flex flex-col gap-2">
              <Field label="Jenis">
                <Select value={rank} onChange={(e) => setRank(e.target.value as typeof rank)}>
                  <option value="primary">Utama</option>
                  <option value="secondary">Sekunder</option>
                </Select>
              </Field>
              {picked && (
                <p className="text-sm">
                  Dipilih: <span className="font-mono font-bold">{picked.code}</span>
                </p>
              )}
              <Button
                disabled={!picked}
                onClick={() =>
                  void run(() => unwrap(api.POST("/api/v1/encounters/{encounter_id}/diagnoses", { ...path, body: { icd10_code: picked?.code ?? "", rank } })))
                }
              >
                Tambahkan
              </Button>
            </div>
          </div>
        </Card>
      )}
      <Card title="Diagnosis">
        {data?.length === 0 && <p className="text-sm text-slate-600">Belum ada diagnosis.</p>}
        <ul className="divide-y divide-slate-100">
          {data?.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>
                <span className="font-mono font-bold">{d.icd10_code}</span> — {d.display}
              </span>
              <span className="flex items-center gap-2">
                <Badge tone={d.rank === "primary" ? "blue" : "slate"}>{d.rank === "primary" ? "Utama" : "Sekunder"}</Badge>
                {writer && !blocked && (
                  <Button variant="secondary" onClick={() => void run(() => unwrap(api.DELETE("/api/v1/diagnoses/{diagnosis_id}", { params: { path: { diagnosis_id: d.id } } })))}>
                    Hapus
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

/** `datetime-local` (waktu perangkat) → ISO dengan zona waktu; server menolak waktu tanpa zona. */
export function localToIso(value: string): string {
  return new Date(value).toISOString();
}

export function ProcedureTab({ encounterId, status }: { encounterId: string; status: string }) {
  const { can } = useAuth();
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/encounters/{encounter_id}/procedures", { params: { path: { encounter_id: encounterId } } }))).procedures ?? [],
    [encounterId],
  );
  const { data, error, reload } = useLoad<Procedure[]>(load);
  const [picked, setPicked] = useState<Code | null>(null);
  const [performedAt, setPerformedAt] = useState("");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const writer = can("rme.icd.write");
  const blocked = notInProgress(status);

  async function run(action: () => Promise<unknown>) {
    const err = await attempt(action);
    setActionError(err);
    if (!err) {
      setPicked(null);
      setPerformedAt("");
      await reload();
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {writer && blocked && <p className="text-sm text-amber-800">{blocked}</p>}
      {writer && !blocked && (
        <Card title="Tambah tindakan ICD-9-CM">
          <div className="grid gap-3 md:grid-cols-[1fr_14rem]">
            <CodeSearch kind="icd9cm" onPick={setPicked} />
            <div className="flex flex-col gap-2">
              <Field label="Waktu tindakan" hint="Kosongkan = sekarang">
                <Input type="datetime-local" value={performedAt} onChange={(e) => setPerformedAt(e.target.value)} />
              </Field>
              {picked && (
                <p className="text-sm">
                  Dipilih: <span className="font-mono font-bold">{picked.code}</span>
                </p>
              )}
              <Button
                disabled={!picked}
                onClick={() =>
                  void run(() =>
                    unwrap(
                      api.POST("/api/v1/encounters/{encounter_id}/procedures", {
                        params: { path: { encounter_id: encounterId } },
                        body: { icd9cm_code: picked?.code ?? "", performed_at: performedAt ? localToIso(performedAt) : null },
                      }),
                    ),
                  )
                }
              >
                Tambahkan
              </Button>
            </div>
          </div>
        </Card>
      )}
      <Card title="Tindakan">
        {data?.length === 0 && <p className="text-sm text-slate-600">Belum ada tindakan.</p>}
        <ul className="divide-y divide-slate-100">
          {data?.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>
                <span className="font-mono font-bold">{p.icd9cm_code}</span> — {p.display}
                <span className="block text-xs text-slate-500">{formatDateTime(p.performed_at)}</span>
              </span>
              {writer && !blocked && (
                <Button variant="secondary" onClick={() => void run(() => unwrap(api.DELETE("/api/v1/procedures/{procedure_id}", { params: { path: { procedure_id: p.id } } })))}>
                  Hapus
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
