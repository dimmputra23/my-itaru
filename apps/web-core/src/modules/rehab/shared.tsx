import type { Schemas } from "@myitaru/api-client";

export type Program = Schemas["RehabProgramView"];
export type ProgramDetail = Schemas["RehabProgramDetail"];

export const PROGRAM = "rehab.program.write";
export const SESSION = "rehab.session.write";
export const REHAB_PERMISSIONS = [PROGRAM, SESSION, "patient.read"];

export const THERAPY: Record<string, string> = { fisioterapi: "Fisioterapi", terapi_okupasi: "Terapi okupasi", terapi_wicara: "Terapi wicara" };
export const STATUS: Record<string, string> = { active: "Aktif", completed: "Selesai", stopped: "Dihentikan" };
export const STATUS_TONE: Record<string, "green" | "blue" | "slate"> = { active: "green", completed: "blue", stopped: "slate" };
export const MISSED: Record<string, string> = { sakit: "Pasien sakit", pemeriksaan: "Pemeriksaan/tindakan lain", menolak: "Pasien menolak", tidak_datang: "Tidak datang", lainnya: "Lainnya" };
export const PROGRESS: Record<string, string> = { membaik: "Membaik", tetap: "Tetap", memburuk: "Memburuk" };
export const PROGRESS_TONE: Record<string, "green" | "amber" | "rose"> = { membaik: "green", tetap: "amber", memburuk: "rose" };
export const RECOMMENDATION: Record<string, string> = { lanjut: "Lanjutkan program", ubah_program: "Ubah program", selesai: "Program selesai", rujuk: "Rujuk" };

export function options(map: Record<string, string>) {
  return Object.entries(map).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ));
}
