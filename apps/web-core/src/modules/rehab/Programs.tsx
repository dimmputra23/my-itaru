import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { MISSED, PROGRAM, PROGRESS, PROGRESS_TONE, RECOMMENDATION, SESSION, STATUS, STATUS_TONE, THERAPY, type Program, options } from "./shared";

type Encounter = Schemas["EncounterView"];
type Done = (err: ApiFailure | null) => void;

/** Daftar kerja program per status → detail program: sesi terapi, evaluasi, penutupan. */
export function Programs() {
  const [status, setStatus] = useState<"active" | "completed" | "stopped">("active");
  const [selected, setSelected] = useState<string | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/rehab/programs", { params: { query: { status } } })), [status]);
  const { data, error, reload } = useLoad(load);

  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Daftar Program"
        actions={
          <Select aria-label="Status program" value={status} onChange={(e) => (setSelected(null), setStatus(e.target.value as "active"))}>
            {options(STATUS)}
          </Select>
        }
      >
        <ErrorBanner error={error} />
        <Table head={["Pasien", "Jenis", "Sesi hadir", "Mulai", "Status", ""]} empty={data?.length === 0}>
          {data?.map((p) => (
            <tr key={p.id} className={p.id === selected ? "bg-slate-50" : undefined}>
              <td className="px-2 py-2">
                {p.patient_name}
                <span className="block text-xs text-slate-500">{p.mrn}</span>
              </td>
              <td className="px-2 py-2">{THERAPY[p.therapy_type] ?? p.therapy_type}</td>
              <td className="px-2 py-2">
                {p.sessions_attended}/{p.planned_sessions}
                {p.sessions_missed > 0 && <span className="block text-xs text-slate-500">{p.sessions_missed} tidak hadir</span>}
              </td>
              <td className="px-2 py-2">{formatDateTime(p.started_at)}</td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[p.status] ?? "slate"}>{STATUS[p.status] ?? p.status}</Badge>
              </td>
              <td className="px-2 py-2">
                <Button variant="secondary" onClick={() => setSelected(p.id)}>
                  Buka
                </Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {selected && <ProgramDetailView key={selected} programId={selected} onChanged={() => void reload()} />}
    </div>
  );
}

function ProgramDetailView({ programId, onChanged }: { programId: string; onChanged: () => void }) {
  const { can } = useAuth();
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/rehab/programs/{program_id}", { params: { path: { program_id: programId } } })), [programId]);
  const { data, error: loadError, reload } = useLoad(load);
  const done: Done = (err) => {
    setError(err);
    if (!err) (void reload(), onChanged());
  };
  if (!data) return <ErrorBanner error={loadError} />;
  const p = data.program;
  const open = p.status === "active";
  const evaluated = new Set(data.evaluations.map((v) => v.session_id));

  return (
    <>
      <Card title={`${THERAPY[p.therapy_type] ?? p.therapy_type} · ${p.patient_name}`}>
        <ErrorBanner error={loadError ?? error} />
        <dl className="grid gap-2 text-sm md:grid-cols-3">
          <div>
            <dt className="text-slate-500">Tujuan</dt>
            <dd>{p.goals}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Rencana</dt>
            <dd>{p.plan ?? "-"}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Target</dt>
            <dd>
              {p.sessions_attended}/{p.planned_sessions} sesi · {p.sessions_per_week}×/minggu
            </dd>
          </div>
        </dl>
        {!open && (
          <p className="mt-2 text-sm text-slate-500">
            {STATUS[p.status]} {p.closed_at ? formatDateTime(p.closed_at) : ""} {p.close_note ? `· ${p.close_note}` : ""}
          </p>
        )}
        {open && can(PROGRAM) && <CloseForm program={p} onDone={done} />}
      </Card>
      <Card title="Sesi Terapi">
        {open && can(SESSION) && <SessionForm program={p} onDone={done} />}
        <Table head={["No.", "Waktu", "Kehadiran", "Intervensi", "Terapis", ""]} empty={data.sessions.length === 0}>
          {data.sessions.map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-2">{s.session_no}</td>
              <td className="px-2 py-2">{formatDateTime(s.performed_at)}</td>
              <td className="px-2 py-2">{s.attended ? <Badge tone="green">Hadir · {s.duration_min} mnt</Badge> : `Tidak hadir (${MISSED[s.missed_reason ?? ""] ?? s.missed_reason})`}</td>
              <td className="px-2 py-2 text-xs">
                {s.interventions ?? "-"}
                {s.notes && <span className="block text-slate-500">{s.notes}</span>}
              </td>
              <td className="px-2 py-2">{s.therapist_name}</td>
              <td className="px-2 py-2 text-xs text-slate-500">{s.attended && (evaluated.has(s.id) ? "Dievaluasi" : "Belum dievaluasi")}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Evaluasi Terapi">
        {open && (can(SESSION) || can(PROGRAM)) && (
          <EvaluationForm programId={p.id} sessions={data.sessions.filter((s) => s.attended && !evaluated.has(s.id))} onDone={done} />
        )}
        <Table head={["Waktu", "Sesi", "Nyeri (NRS)", "Kemajuan", "Rekomendasi", "Catatan", "Petugas"]} empty={data.evaluations.length === 0}>
          {data.evaluations.map((v) => (
            <tr key={v.id}>
              <td className="px-2 py-2">{formatDateTime(v.evaluated_at)}</td>
              <td className="px-2 py-2">{data.sessions.find((s) => s.id === v.session_id)?.session_no ?? "-"}</td>
              <td className="px-2 py-2">{v.pain_nrs ?? "-"}</td>
              <td className="px-2 py-2">
                <Badge tone={PROGRESS_TONE[v.progress] ?? "amber"}>{PROGRESS[v.progress] ?? v.progress}</Badge>
              </td>
              <td className="px-2 py-2">{RECOMMENDATION[v.recommendation] ?? v.recommendation}</td>
              <td className="px-2 py-2 text-xs">{v.notes ?? "-"}</td>
              <td className="px-2 py-2">{v.evaluated_by_name}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}

function SessionForm({ program, onDone }: { program: Program; onDone: Done }) {
  const [attended, setAttended] = useState("1");
  const [encounterId, setEncounterId] = useState("");
  const [duration, setDuration] = useState("45");
  const [interventions, setInterventions] = useState("");
  const [reason, setReason] = useState("tidak_datang");
  const [notes, setNotes] = useState("");
  const load = useCallback(
    async () =>
      ((await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: program.patient_id } } }))).encounters ?? []).filter(
        (x: Encounter) => x.status === "arrived" || x.status === "in-progress",
      ),
    [program.patient_id],
  );
  const { data: encounters } = useLoad(load);
  const hadir = attended === "1";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = hadir
      ? { encounter_id: encounterId, attended: true, duration_min: Number(duration), interventions, notes: notes || null }
      : { encounter_id: encounterId, attended: false, missed_reason: reason as "sakit", notes: notes || null };
    const err = await attempt(() => unwrap(api.POST("/api/v1/rehab/programs/{program_id}/sessions", { params: { path: { program_id: program.id } }, body })));
    onDone(err);
    if (!err) (setInterventions(""), setNotes(""));
  }

  return (
    <form onSubmit={submit} className="mb-3 grid gap-3 md:grid-cols-3">
      <Field label="Kunjungan aktif">
        <Select aria-label="Kunjungan sesi" value={encounterId} onChange={(e) => setEncounterId(e.target.value)} required>
          <option value="">Pilih…</option>
          {encounters?.map((x) => (
            <option key={x.id} value={x.id}>
              {x.encounter_class} · {formatDateTime(x.started_at)}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Kehadiran">
        <Select aria-label="Kehadiran" value={attended} onChange={(e) => setAttended(e.target.value)}>
          <option value="1">Hadir</option>
          <option value="0">Tidak hadir</option>
        </Select>
      </Field>
      {hadir ? (
        <Field label="Durasi (menit)" hint="5–240">
          <Input aria-label="Durasi (menit)" type="number" min={5} max={240} value={duration} onChange={(e) => setDuration(e.target.value)} required />
        </Field>
      ) : (
        <Field label="Alasan tidak hadir">
          <Select aria-label="Alasan tidak hadir" value={reason} onChange={(e) => setReason(e.target.value)}>
            {options(MISSED)}
          </Select>
        </Field>
      )}
      {hadir && (
        <Field label="Intervensi">
          <Input aria-label="Intervensi" maxLength={1000} value={interventions} onChange={(e) => setInterventions(e.target.value)} required />
        </Field>
      )}
      <Field label="Catatan">
        <Input aria-label="Catatan sesi" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="flex items-end">
        <Button type="submit" disabled={!encounterId || (hadir && !interventions.trim())}>
          Simpan sesi
        </Button>
      </div>
    </form>
  );
}

function EvaluationForm({ programId, sessions, onDone }: { programId: string; sessions: Schemas["RehabSessionView"][]; onDone: Done }) {
  const [sessionId, setSessionId] = useState("");
  const [pain, setPain] = useState("");
  const [progress, setProgress] = useState("membaik");
  const [rec, setRec] = useState("lanjut");
  const [notes, setNotes] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/rehab/programs/{program_id}/evaluations", {
          params: { path: { program_id: programId } },
          body: {
            session_id: sessionId || null,
            pain_nrs: pain === "" ? null : Number(pain),
            progress: progress as "membaik",
            recommendation: rec as "lanjut",
            notes: notes || null,
          },
        }),
      ),
    );
    onDone(err);
    if (!err) (setSessionId(""), setPain(""), setNotes(""));
  }

  return (
    <form onSubmit={submit} className="mb-3 grid gap-3 md:grid-cols-3">
      <Field label="Sesi">
        <Select aria-label="Sesi dievaluasi" value={sessionId} onChange={(e) => setSessionId(e.target.value)}>
          <option value="">Evaluasi program (tanpa sesi)</option>
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              Sesi {s.session_no} · {formatDateTime(s.performed_at)}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Nyeri (NRS)" hint="0–10">
        <Input aria-label="Skor nyeri" type="number" min={0} max={10} value={pain} onChange={(e) => setPain(e.target.value)} />
      </Field>
      <Field label="Kemajuan">
        <Select aria-label="Kemajuan" value={progress} onChange={(e) => setProgress(e.target.value)}>
          {options(PROGRESS)}
        </Select>
      </Field>
      <Field label="Rekomendasi">
        <Select aria-label="Rekomendasi" value={rec} onChange={(e) => setRec(e.target.value)}>
          {options(RECOMMENDATION)}
        </Select>
      </Field>
      <Field label="Catatan evaluasi">
        <Input aria-label="Catatan evaluasi" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="flex items-end">
        <Button type="submit">Simpan evaluasi</Button>
      </div>
    </form>
  );
}

function CloseForm({ program, onDone }: { program: Program; onDone: Done }) {
  const [outcome, setOutcome] = useState("completed");
  const [note, setNote] = useState("");
  const stopped = outcome === "stopped";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/rehab/programs/{program_id}/close", {
          params: { path: { program_id: program.id } },
          body: { outcome: outcome as "completed", note: note || null },
        }),
      ),
    );
    onDone(err);
  }

  return (
    <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2">
      <Field label="Tutup program">
        <Select aria-label="Hasil program" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
          <option value="completed">Selesai (target tercapai)</option>
          <option value="stopped">Dihentikan</option>
        </Select>
      </Field>
      <Field label={stopped ? "Alasan penghentian" : "Catatan"}>
        <Input aria-label="Catatan penutupan" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} required={stopped} />
      </Field>
      <Button type="submit" variant="secondary" disabled={stopped && !note.trim()}>
        Tutup program
      </Button>
    </form>
  );
}
