import type { Schemas } from "@myitaru/api-client";

export type Admission = Schemas["AdmissionView"];
export const ICU_PERMISSIONS = ["icu.admission.manage", "icu.ventilator.write", "vitals.write", "fluid_balance.write", "patient.read"];

export const SOURCE: Record<string, string> = { igd: "IGD", ok: "Kamar Operasi", ranap: "Rawat Inap", rujukan: "Rujukan", lainnya: "Lainnya" };
export const DISPOSITION: Record<string, string> = { ranap: "Pindah rawat inap", pulang: "Pulang", rujuk: "Dirujuk", meninggal: "Meninggal", aps: "Pulang atas permintaan sendiri (APS)" };
export const VENT_MODE: Record<string, string> = {
  vc_ac: "VC-AC",
  pc_ac: "PC-AC",
  simv: "SIMV",
  psv: "PSV",
  cpap: "CPAP",
  bipap: "BiPAP / NIV",
  hfnc: "HFNC",
  lainnya: "Lainnya",
};
export const INTAKE_ROUTE: Record<string, string> = { oral: "Oral", enteral: "Enteral/NGT", infus: "Infus", transfusi: "Transfusi", obat: "Obat", lainnya: "Lainnya" };
export const OUTPUT_ROUTE: Record<string, string> = {
  urin: "Urin",
  drain: "Drain",
  ngt: "NGT (keluar)",
  muntah: "Muntah",
  feses: "Feses",
  perdarahan: "Perdarahan",
  iwl: "IWL",
  lainnya: "Lainnya",
};
export const SHIFT: Record<string, string> = { pagi: "Pagi 07–14", siang: "Siang 14–21", malam: "Malam 21–07" };

/** Nilai awal `datetime-local` = sekarang (zona peramban). */
export function nowLocal(): string {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

/** `datetime-local` → ISO dengan zona (server menolak waktu tanpa zona). */
export function toIso(local: string): string {
  return new Date(local).toISOString();
}

/** Angka opsional dari input teks; kosong → null. */
export function num(v: string): number | null {
  return v.trim() === "" ? null : Number(v);
}
