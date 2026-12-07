import { type FormEvent, useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { COMPLAINT_STATUS, EncounterLookup, MANAGE } from "./CrmModule";

/** Ringkasan 30 hari (server), daftar survei, dan input survei untuk kunjungan selesai. */
export function Surveys() {
  const { can } = useAuth();
  const load = useCallback(
    async () => Promise.all([unwrap(api.GET("/api/v1/crm/summary")), unwrap(api.GET("/api/v1/crm/surveys"))]),
    [],
  );
  const { data, error, reload } = useLoad(load);
  const [summary, surveys] = data ?? [];

  return (
    <div className="flex flex-col gap-4">
      <Card title="Ringkasan Kepuasan">
        <ErrorBanner error={error} />
        {summary && (
          <dl className="grid gap-3 text-sm md:grid-cols-4">
            <div>
              <dt className="text-slate-500">Periode</dt>
              <dd>
                {summary.date_from} s.d. {summary.date_to}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Jumlah survei</dt>
              <dd className="text-lg font-semibold">{summary.surveys}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Rata-rata skor (1–5)</dt>
              <dd className="text-lg font-semibold">{summary.avg_score ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">NPS</dt>
              <dd className="text-lg font-semibold">{summary.nps ?? "—"}</dd>
            </div>
            <div className="md:col-span-4">
              <dt className="text-slate-500">Keluhan periode ini</dt>
              <dd>
                {Object.entries(summary.complaints_by_status).length === 0
                  ? "Tidak ada"
                  : Object.entries(summary.complaints_by_status)
                      .map(([k, v]) => `${COMPLAINT_STATUS[k] ?? k}: ${v}`)
                      .join(" · ")}
              </dd>
            </div>
          </dl>
        )}
      </Card>
      <Card title="Survei Terbaru">
        <Table head={["Waktu", "Pasien", "Skor", "NPS", "Komentar"]} empty={surveys?.length === 0}>
          {surveys?.map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-2">{formatDateTime(s.recorded_at)}</td>
              <td className="px-2 py-2">
                {s.patient_name}
                <span className="block text-xs text-slate-500">{s.mrn}</span>
              </td>
              <td className="px-2 py-2">{s.overall_score}</td>
              <td className="px-2 py-2">{s.nps ?? "—"}</td>
              <td className="px-2 py-2">{s.comment ?? ""}</td>
            </tr>
          ))}
        </Table>
      </Card>
      {can(MANAGE) && <NewSurvey onCreated={() => void reload()} />}
    </div>
  );
}

function NewSurvey({ onCreated }: { onCreated: () => void }) {
  const [encounterId, setEncounterId] = useState("");
  const [score, setScore] = useState("5");
  const [nps, setNps] = useState("");
  const [comment, setComment] = useState("");
  const [channel, setChannel] = useState<"petugas" | "kiosk" | "whatsapp" | "portal">("petugas");
  const [error, setError] = useState<ApiFailure | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = { encounter_id: encounterId, overall_score: Number(score), nps: nps === "" ? null : Number(nps), comment: comment.trim() || null, channel };
    const err = await attempt(() => unwrap(api.POST("/api/v1/crm/surveys", { body })));
    setError(err);
    if (!err) (setEncounterId(""), setComment(""), setNps(""), onCreated());
  }

  return (
    <Card title="Input Survei Kepuasan">
      <ErrorBanner error={error} />
      <EncounterLookup keep={(x) => x.status === "finished"} value={encounterId} onChange={setEncounterId} emptyText="Tidak ada kunjungan selesai untuk No. RM ini." />
      {encounterId && (
        <form onSubmit={submit} className="mt-3 grid gap-3 md:grid-cols-4">
          <Field label="Skor umum (1–5)">
            <Select aria-label="Skor umum" value={score} onChange={(e) => setScore(e.target.value)}>
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Rekomendasi (0–10)">
            <Input aria-label="Skor NPS" type="number" min={0} max={10} value={nps} onChange={(e) => setNps(e.target.value)} />
          </Field>
          <Field label="Kanal">
            <Select aria-label="Kanal survei" value={channel} onChange={(e) => setChannel(e.target.value as typeof channel)}>
              <option value="petugas">Petugas</option>
              <option value="kiosk">Kiosk</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="portal">Portal pasien</option>
            </Select>
          </Field>
          <Field label="Komentar">
            <Input aria-label="Komentar" maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
          </Field>
          <div>
            <Button type="submit">Simpan survei</Button>
          </div>
        </form>
      )}
    </Card>
  );
}
