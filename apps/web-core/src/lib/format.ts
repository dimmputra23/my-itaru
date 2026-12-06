const TZ = "Asia/Jakarta";

export function formatDate(iso: string): string {
  // Tanggal murni (YYYY-MM-DD) tidak digeser zona waktu.
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T00:00:00+07:00`) : new Date(iso);
  return d.toLocaleDateString("id-ID", { timeZone: TZ, day: "2-digit", month: "short", year: "numeric" });
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("id-ID", {
    timeZone: TZ,
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const SEX: Record<string, string> = {
  male: "Laki-laki",
  female: "Perempuan",
  other: "Lainnya",
  unknown: "Tidak diketahui",
};

export const ENCOUNTER_CLASS: Record<string, string> = {
  AMB: "Rawat Jalan",
  EMER: "IGD",
  IMP: "Rawat Inap",
};

export const PAYER: Record<string, string> = { umum: "Umum", bpjs: "BPJS Kesehatan", asuransi: "Asuransi" };

export const ENCOUNTER_STATUS: Record<string, string> = {
  planned: "Terjadwal",
  arrived: "Sudah datang",
  "in-progress": "Sedang diperiksa",
  finished: "Selesai",
  cancelled: "Batal",
};

/** Tanggal hari ini (YYYY-MM-DD) di WIB, untuk nilai awal filter. Server tetap memakai zona faskes. */
export function todayWib(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: TZ });
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("id-ID", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
}
