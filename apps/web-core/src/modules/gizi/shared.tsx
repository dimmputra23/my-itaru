import type { Schemas } from "@myitaru/api-client";

export type Screening = Schemas["NutritionScreeningView"];
export type DietOrder = Schemas["DietOrderView"];
export type PlanRow = Schemas["MealPlanRow"];

export const SCREEN = "nutrition.screening.write";
export const DIET = "nutrition.diet_order.write";
export const MEAL = "nutrition.meal.distribute";
export const GIZI_PERMISSIONS = [SCREEN, DIET, MEAL, "patient.read"];

export const METHOD: Record<string, string> = { mst: "MST (dewasa)", nrs_2002: "NRS-2002 (dewasa)", strong_kids: "STRONGkids (anak)" };
export const MAX_SCORE: Record<string, number> = { mst: 5, nrs_2002: 7, strong_kids: 5 };
export const RISK: Record<string, string> = { rendah: "Risiko rendah", sedang: "Risiko sedang", tinggi: "Risiko tinggi" };
export const RISK_TONE: Record<string, "green" | "amber" | "rose"> = { rendah: "green", sedang: "amber", tinggi: "rose" };
export const DIET_CODE: Record<string, string> = {
  biasa: "Diet biasa",
  dm: "Diet DM",
  rendah_garam: "Rendah garam",
  rendah_lemak: "Rendah lemak",
  rendah_protein: "Rendah protein",
  tktp: "TKTP",
  rendah_purin: "Rendah purin",
  lambung: "Diet lambung",
  hati: "Diet hati",
  cair_jernih: "Cair jernih",
  puasa: "Puasa",
  lainnya: "Lainnya",
};
export const TEXTURE: Record<string, string> = { biasa: "Nasi biasa", lunak: "Lunak/tim", saring: "Saring", cair: "Cair" };
export const MEAL_TIME: Record<string, string> = { pagi: "Makan pagi", selingan_pagi: "Selingan pagi", siang: "Makan siang", selingan_sore: "Selingan sore", malam: "Makan malam" };
export const SKIP_REASON: Record<string, string> = { puasa: "Puasa", pemeriksaan: "Pemeriksaan/tindakan", pasien_tidak_ada: "Pasien tidak di tempat", menolak: "Pasien menolak", lainnya: "Lainnya" };
export const INTAKE: Record<string, string> = { habis: "Habis", sebagian: "Sebagian (≥½)", sedikit: "Sedikit (<½)", tidak_dimakan: "Tidak dimakan" };

/** Tanggal lokal peramban `YYYY-MM-DD` (server memakai zona faskes bila kosong). */
export function todayLocal(): string {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 10);
}

export function options(map: Record<string, string>) {
  return Object.entries(map).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ));
}
