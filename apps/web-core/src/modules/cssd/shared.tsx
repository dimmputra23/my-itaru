import type { Schemas } from "@myitaru/api-client";

export type InstrumentSet = Schemas["InstrumentSetView"];
export type Cycle = Schemas["SterilizationCycleView"];
export type Distribution = Schemas["CssdDistributionView"];

export const CYCLE = "cssd.cycle.write";
export const DISTRIBUTE = "cssd.distribution.write";
export const CSSD_PERMISSIONS = [CYCLE, DISTRIBUTE, "ok.schedule.manage"];

export const CATEGORY: Record<string, string> = {
  bedah_umum: "Bedah umum",
  obsgyn: "Obsgyn",
  ortopedi: "Ortopedi",
  mata: "Mata",
  tht: "THT",
  gigi: "Gigi",
  linen: "Linen",
  lainnya: "Lainnya",
};
export const METHOD: Record<string, string> = { uap: "Uap (autoklaf)", eto: "Etilen oksida (EtO)", plasma: "Plasma H₂O₂", panas_kering: "Panas kering" };
export const STATUS: Record<string, string> = {
  packed: "Dikemas",
  sterilizing: "Disterilkan",
  sterile: "Steril",
  failed: "Gagal",
  distributed: "Didistribusi",
  returned: "Kembali",
  expired: "Kedaluwarsa",
};
export const STATUS_TONE: Record<string, "slate" | "green" | "amber" | "rose" | "blue"> = {
  packed: "slate",
  sterilizing: "amber",
  sterile: "green",
  failed: "rose",
  distributed: "blue",
  returned: "slate",
  expired: "rose",
};

export const fmt = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" }) : "-");

export function options(map: Record<string, string>) {
  return Object.entries(map).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ));
}
