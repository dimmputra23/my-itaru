import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { PROGRAM, STATUS, STATUS_TONE, THERAPY, options } from "./shared";

type Encounter = Schemas["EncounterView"];

/** Cari No. RM → pilih kunjungan aktif → buat program rehabilitasi (dokter SpKFR). */
export function NewProgram() {
  const [mrn, setMrn] = useState("");
  const [encounters, setEncounters] = useState<Encounter[] | null>(null);
  const [encounter, setEncounter] = useState<Encounter | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function find(e: FormEvent) {
    e.preventDefault();
    setEncounters(null);
    setEncounter(null);
    const err = await attempt(async () => {
      const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients ?? [];
      if (!found[0]) return setEncounters([]);
      const list = (await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: found[0].id } } }))).encounters ?? [];
      setEncounters(list.filter((x) => x.status === "arrived" || x.status === "in-progress"));
    });
    setError(err);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Pilih Pasien">
        <ErrorBanner error={error} />
        <form onSubmit={find} className="mb-3 flex flex-wrap items-end gap-2">
          <Field label="No. RM">
            <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
          </Field>
          <Button type="submit" variant="secondary" disabled={mrn.replace(/\D/g, "").length !== 8}>
            Cari kunjungan
          </Button>
        </form>
        {encounters?.length === 0 && <p className="text-sm text-slate-500">Tidak ada kunjungan aktif untuk No. RM ini.</p>}
        {encounters && encounters.length > 0 && (
          <Field label="Kunjungan aktif">
            <Select aria-label="Kunjungan" value={encounter?.id ?? ""} onChange={(e) => setEncounter(encounters.find((x) => x.id === e.target.value) ?? null)}>
              <option value="">Pilih…</option>
              {encounters.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.encounter_class} · {formatDateTime(x.started_at)}
                </option>
              ))}
            </Select>
          </Field>
        )}
      </Card>
      {encounter && <EncounterPrograms key={encounter.id} encounterId={encounter.id} />}
    </div>
  );
}

function EncounterPrograms({ encounterId }: { encounterId: string }) {
  const { can } = useAuth();
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/encounters/{encounter_id}/rehab", { params: { path: { encounter_id: encounterId } } })), [encounterId]);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => (setError(err), err ? undefined : void reload());

  return (
    <Card title="Program Rehabilitasi Pasien">
      <ErrorBanner error={loadError ?? error} />
      {can(PROGRAM) && <ProgramForm encounterId={encounterId} onDone={done} />}
      <Table head={["Mulai", "Jenis", "Tujuan", "Sesi hadir", "Status"]} empty={data?.length === 0}>
        {data?.map((p) => (
          <tr key={p.id}>
            <td className="px-2 py-2">
              {formatDateTime(p.started_at)}
              <span className="block text-xs text-slate-500">{p.ordered_by_name}</span>
            </td>
            <td className="px-2 py-2">{THERAPY[p.therapy_type] ?? p.therapy_type}</td>
            <td className="px-2 py-2 text-xs">{p.goals}</td>
            <td className="px-2 py-2">
              {p.sessions_attended}/{p.planned_sessions}
            </td>
            <td className="px-2 py-2">
              <Badge tone={STATUS_TONE[p.status] ?? "slate"}>{STATUS[p.status] ?? p.status}</Badge>
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function ProgramForm({ encounterId, onDone }: { encounterId: string; onDone: (err: ApiFailure | null) => void }) {
  const [type, setType] = useState("fisioterapi");
  const [goals, setGoals] = useState("");
  const [plan, setPlan] = useState("");
  const [planned, setPlanned] = useState("8");
  const [perWeek, setPerWeek] = useState("2");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/rehab/programs", {
          body: {
            encounter_id: encounterId,
            therapy_type: type as "fisioterapi",
            goals,
            plan: plan || null,
            planned_sessions: Number(planned),
            sessions_per_week: Number(perWeek),
          },
        }),
      ),
    );
    onDone(err);
    if (!err) (setGoals(""), setPlan(""));
  }

  return (
    <form onSubmit={submit} className="mb-3 grid gap-3 md:grid-cols-3">
      <Field label="Jenis terapi">
        <Select aria-label="Jenis terapi" value={type} onChange={(e) => setType(e.target.value)}>
          {options(THERAPY)}
        </Select>
      </Field>
      <Field label="Jumlah sesi" hint="1–60">
        <Input aria-label="Jumlah sesi" type="number" min={1} max={60} value={planned} onChange={(e) => setPlanned(e.target.value)} required />
      </Field>
      <Field label="Frekuensi per minggu" hint="1–14">
        <Input aria-label="Frekuensi per minggu" type="number" min={1} max={14} value={perWeek} onChange={(e) => setPerWeek(e.target.value)} required />
      </Field>
      <Field label="Tujuan terapi">
        <Input aria-label="Tujuan terapi" maxLength={1000} value={goals} onChange={(e) => setGoals(e.target.value)} required />
      </Field>
      <Field label="Rencana/modalitas">
        <Input aria-label="Rencana terapi" maxLength={1000} value={plan} onChange={(e) => setPlan(e.target.value)} />
      </Field>
      <div className="flex items-end">
        <Button type="submit" disabled={!goals.trim()}>
          Buat program
        </Button>
      </div>
    </form>
  );
}
