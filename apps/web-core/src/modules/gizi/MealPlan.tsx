import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { DIET_CODE, INTAKE, MEAL, MEAL_TIME, type PlanRow, RISK, RISK_TONE, SKIP_REASON, TEXTURE, options, todayLocal } from "./shared";

type MealTime = "pagi" | "selingan_pagi" | "siang" | "selingan_sore" | "malam";

/** Menu diet harian rawat inap per waktu makan: rekap porsi dapur + distribusi & asupan. */
export function MealPlanView() {
  const [day, setDay] = useState(todayLocal());
  const [mealTime, setMealTime] = useState<MealTime>("pagi");
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(
    async () => unwrap(api.GET("/api/v1/nutrition/meal-plan", { params: { query: { meal_time: mealTime, service_date: day } } })),
    [day, mealTime],
  );
  const { data, error: loadError, reload } = useLoad(load);

  async function act(fn: () => Promise<unknown>) {
    const err = await attempt(fn);
    setError(err);
    if (!err) void reload();
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Menu Diet Harian">
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <Field label="Tanggal">
            <Input aria-label="Tanggal" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
          </Field>
          <Field label="Waktu makan">
            <Select aria-label="Waktu makan" value={mealTime} onChange={(e) => setMealTime(e.target.value as MealTime)}>
              {options(MEAL_TIME)}
            </Select>
          </Field>
        </div>
        <ErrorBanner error={loadError ?? error} />
        <h3 className="mb-1 text-sm font-semibold">Rekap porsi dapur</h3>
        {data?.portions.length === 0 ? (
          <p className="mb-3 text-sm text-slate-500">Belum ada order diet berlaku.</p>
        ) : (
          <ul className="mb-3 flex flex-wrap gap-2 text-sm">
            {data?.portions.map((p) => (
              <li key={`${p.diet_code}-${p.texture}`}>
                <Badge tone="blue">
                  {DIET_CODE[p.diet_code] ?? p.diet_code} · {TEXTURE[p.texture] ?? p.texture}: {p.portions} porsi
                </Badge>
              </li>
            ))}
          </ul>
        )}
        <Table head={["Pasien", "Diet", "Energi/Protein", "Catatan", "Skrining", "Distribusi", "Asupan"]} empty={data?.rows.length === 0}>
          {data?.rows.map((r) => <PlanLine key={r.encounter_id} row={r} day={day} mealTime={mealTime} act={act} />)}
        </Table>
      </Card>
    </div>
  );
}

function PlanLine({ row: r, day, mealTime, act }: { row: PlanRow; day: string; mealTime: MealTime; act: (fn: () => Promise<unknown>) => Promise<void> }) {
  const { can } = useAuth();
  const [reason, setReason] = useState("");
  const [intake, setIntake] = useState("");
  const distribute = (outcome: "diantar" | "tidak_diantar") =>
    act(() =>
      unwrap(
        api.POST("/api/v1/nutrition/meal-distributions", {
          body: { diet_order_id: r.diet_order_id, service_date: day, meal_time: mealTime, outcome, skip_reason: outcome === "diantar" ? null : (reason as "puasa") },
        }),
      ),
    );
  return (
    <tr>
      <td className="px-2 py-2">
        {r.patient_name}
        <span className="block text-xs text-slate-500">No. RM {r.mrn}</span>
      </td>
      <td className="px-2 py-2">
        {DIET_CODE[r.diet_code] ?? r.diet_code}
        <span className="block text-xs text-slate-500">{TEXTURE[r.texture] ?? r.texture}</span>
      </td>
      <td className="px-2 py-2">
        {r.energy_kcal ?? "-"} kkal / {r.protein_g ?? "-"} g
      </td>
      <td className="px-2 py-2 text-xs">{r.notes ?? "-"}</td>
      <td className="px-2 py-2">{r.risk ? <Badge tone={RISK_TONE[r.risk] ?? "amber"}>{RISK[r.risk] ?? r.risk}</Badge> : <Badge tone="amber">Belum skrining</Badge>}</td>
      <td className="px-2 py-2">
        {r.outcome ? (
          r.outcome === "diantar" ? (
            <Badge tone="green">Diantar</Badge>
          ) : (
            <Badge tone="amber">Tidak diantar · {SKIP_REASON[r.skip_reason ?? ""] ?? r.skip_reason}</Badge>
          )
        ) : can(MEAL) ? (
          <div className="flex flex-wrap items-center gap-1">
            {r.diet_code !== "puasa" && (
              <Button variant="secondary" onClick={() => void distribute("diantar")}>
                Antar
              </Button>
            )}
            <Select aria-label={`Alasan tidak diantar ${r.mrn}`} value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="">Alasan…</option>
              {options(SKIP_REASON)}
            </Select>
            <Button variant="secondary" disabled={!reason} onClick={() => void distribute("tidak_diantar")}>
              Tidak diantar
            </Button>
          </div>
        ) : (
          "-"
        )}
      </td>
      <td className="px-2 py-2">
        {r.intake ? (
          INTAKE[r.intake] ?? r.intake
        ) : r.outcome === "diantar" && r.distribution_id && can(MEAL) ? (
          <div className="flex items-center gap-1">
            <Select aria-label={`Asupan ${r.mrn}`} value={intake} onChange={(e) => setIntake(e.target.value)}>
              <option value="">Pilih…</option>
              {options(INTAKE)}
            </Select>
            <Button
              variant="secondary"
              disabled={!intake}
              onClick={() =>
                void act(() =>
                  unwrap(api.POST("/api/v1/nutrition/meal-distributions/{meal_id}/intake", { params: { path: { meal_id: r.distribution_id as string } }, body: { intake: intake as "habis" } })),
                )
              }
            >
              Catat
            </Button>
          </div>
        ) : (
          "-"
        )}
      </td>
    </tr>
  );
}
