import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { num } from "../icu/shared";
import { DIET, DIET_CODE, MAX_SCORE, METHOD, RISK, RISK_TONE, SCREEN, TEXTURE, options } from "./shared";

type Encounter = Schemas["EncounterView"];

/** Cari No. RM → pilih kunjungan aktif → skrining gizi & order diet (rawat inap). */
export function PatientNutrition() {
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
      {encounter && <EncounterNutrition key={encounter.id} encounter={encounter} />}
    </div>
  );
}

function EncounterNutrition({ encounter }: { encounter: Encounter }) {
  const { can } = useAuth();
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/encounters/{encounter_id}/nutrition", { params: { path: { encounter_id: encounter.id } } })), [encounter.id]);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => (setError(err), err ? undefined : void reload());
  const inpatient = encounter.encounter_class === "IMP";

  return (
    <>
      <Card title="Skrining Gizi">
        <ErrorBanner error={loadError ?? error} />
        {can(SCREEN) && <ScreeningForm encounterId={encounter.id} onDone={done} />}
        {data?.screenings[0]?.needs_full_assessment && (
          <p className="my-2 text-sm text-amber-700">Pasien berisiko malnutrisi: lengkapi form dossier Asesmen Gizi di RME.</p>
        )}
        <Table head={["Waktu", "Metode", "Skor", "Risiko", "BB/TB/IMT", "Petugas"]} empty={data?.screenings.length === 0}>
          {data?.screenings.map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-2">{formatDateTime(s.assessed_at)}</td>
              <td className="px-2 py-2">
                {METHOD[s.method] ?? s.method}
                {s.supersedes_id && <span className="block text-xs text-slate-500">koreksi</span>}
              </td>
              <td className="px-2 py-2">{s.score}</td>
              <td className="px-2 py-2">
                <Badge tone={RISK_TONE[s.risk] ?? "amber"}>{RISK[s.risk] ?? s.risk}</Badge>
              </td>
              <td className="px-2 py-2">
                {s.weight_kg ?? "-"} kg / {s.height_cm ?? "-"} cm / IMT {s.bmi ?? "-"}
              </td>
              <td className="px-2 py-2">{s.assessed_by_name}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Order Diet">
        {!inpatient && <p className="text-sm text-slate-500">Order diet hanya untuk kunjungan rawat inap.</p>}
        {inpatient && can(DIET) && <DietForm encounterId={encounter.id} onDone={done} />}
        <Table head={["Dipesan", "Diet", "Energi/Protein", "Catatan", "Status", ""]} empty={data?.diet_orders.length === 0}>
          {data?.diet_orders.map((o) => (
            <tr key={o.id}>
              <td className="px-2 py-2">
                {formatDateTime(o.ordered_at)}
                <span className="block text-xs text-slate-500">{o.ordered_by_name}</span>
              </td>
              <td className="px-2 py-2">
                {DIET_CODE[o.diet_code] ?? o.diet_code} · {TEXTURE[o.texture] ?? o.texture}
              </td>
              <td className="px-2 py-2">
                {o.energy_kcal ?? "-"} kkal / {o.protein_g ?? "-"} g
              </td>
              <td className="px-2 py-2 text-xs">{o.notes ?? "-"}</td>
              <td className="px-2 py-2">{o.status === "active" ? <Badge tone="green">Aktif</Badge> : `Berhenti ${o.stopped_at ? formatDateTime(o.stopped_at) : ""}`}</td>
              <td className="px-2 py-2">
                {o.status === "active" && can(DIET) && (
                  <Button
                    variant="secondary"
                    onClick={() => void attempt(() => unwrap(api.POST("/api/v1/nutrition/diet-orders/{order_id}/stop", { params: { path: { order_id: o.id } } }))).then(done)}
                  >
                    Hentikan
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}

function ScreeningForm({ encounterId, onDone }: { encounterId: string; onDone: (err: ApiFailure | null) => void }) {
  const [method, setMethod] = useState("mst");
  const [score, setScore] = useState("");
  const [weight, setWeight] = useState("");
  const [height, setHeight] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/nutrition/screenings", {
          body: { encounter_id: encounterId, method: method as "mst", score: Number(score), weight_kg: num(weight), height_cm: num(height) },
        }),
      ),
    );
    onDone(err);
    if (!err) setScore("");
  }

  return (
    <form onSubmit={submit} className="mb-3 grid gap-3 md:grid-cols-5">
      <Field label="Metode">
        <Select aria-label="Metode skrining" value={method} onChange={(e) => setMethod(e.target.value)}>
          {options(METHOD)}
        </Select>
      </Field>
      <Field label="Skor" hint={`0–${MAX_SCORE[method]}`}>
        <Input aria-label="Skor skrining" type="number" min={0} max={MAX_SCORE[method]} value={score} onChange={(e) => setScore(e.target.value)} required />
      </Field>
      <Field label="Berat badan (kg)">
        <Input aria-label="Berat badan (kg)" type="number" step="0.01" min={0.3} max={400} value={weight} onChange={(e) => setWeight(e.target.value)} />
      </Field>
      <Field label="Tinggi badan (cm)">
        <Input aria-label="Tinggi badan (cm)" type="number" step="0.1" min={20} max={250} value={height} onChange={(e) => setHeight(e.target.value)} />
      </Field>
      <div className="flex items-end">
        <Button type="submit" disabled={score === ""}>
          Simpan skrining
        </Button>
      </div>
    </form>
  );
}

function DietForm({ encounterId, onDone }: { encounterId: string; onDone: (err: ApiFailure | null) => void }) {
  const [diet, setDiet] = useState("biasa");
  const [texture, setTexture] = useState("biasa");
  const [kcal, setKcal] = useState("");
  const [protein, setProtein] = useState("");
  const [notes, setNotes] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/nutrition/diet-orders", {
          body: { encounter_id: encounterId, diet_code: diet as "biasa", texture: texture as "biasa", energy_kcal: num(kcal), protein_g: num(protein), notes: notes.trim() || null },
        }),
      ),
    );
    onDone(err);
    if (!err) setNotes("");
  }

  return (
    <form onSubmit={submit} className="mb-3 grid gap-3 md:grid-cols-6">
      <Field label="Jenis diet">
        <Select aria-label="Jenis diet" value={diet} onChange={(e) => setDiet(e.target.value)}>
          {options(DIET_CODE)}
        </Select>
      </Field>
      <Field label="Bentuk makanan">
        <Select aria-label="Bentuk makanan" value={texture} onChange={(e) => setTexture(e.target.value)}>
          {options(TEXTURE)}
        </Select>
      </Field>
      <Field label="Energi (kkal)">
        <Input aria-label="Energi (kkal)" type="number" min={0} max={6000} value={kcal} onChange={(e) => setKcal(e.target.value)} />
      </Field>
      <Field label="Protein (g)">
        <Input aria-label="Protein (g)" type="number" min={0} max={400} value={protein} onChange={(e) => setProtein(e.target.value)} />
      </Field>
      <Field label="Catatan" hint="Alergi, pantangan">
        <Input aria-label="Catatan diet" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="flex items-end">
        <Button type="submit">Simpan order</Button>
      </div>
    </form>
  );
}
