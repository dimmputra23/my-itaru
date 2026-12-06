import { AppShell } from "../../layout/AppShell";
import { SearchPatient } from "../registration/SearchPatient";

/** Pintu masuk RME: cari pasien, lalu pilih kunjungan di halaman pasien. */
export function RmeHome() {
  return (
    <AppShell crumbs={[{ label: "Rekam Medis Elektronik" }]}>
      <p className="text-sm text-slate-600">Cari pasien, lalu pilih kunjungan dan tekan “Buka RME”.</p>
      <SearchPatient />
    </AppShell>
  );
}
