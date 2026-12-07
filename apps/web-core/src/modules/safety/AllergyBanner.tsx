import type { Schemas } from "@myitaru/api-client";
import { ShieldAlert } from "lucide-react";
import { useCallback } from "react";
import { api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useLoad } from "../../lib/useLoad";

export const ALLERGY_WRITE = ["rx.write", "triage.write", "vitals.write", "nursing.care.write", "pharmacy.rx.review"];
export const ALLERGY_READ = [...ALLERGY_WRITE, "patient.read"];
export const SEVERITY: Record<string, string> = { ringan: "Ringan", sedang: "Sedang", berat: "Berat" };
export const KIND: Record<string, string> = { obat: "Obat", makanan: "Makanan", lingkungan: "Lingkungan", lainnya: "Lainnya" };

const RANK: Record<string, number> = { berat: 0, sedang: 1, ringan: 2 };

/** Pita alergi aktif pasien (RME & Patient 360). Gagal muat ditampilkan jelas — jangan pernah dibaca sebagai "tanpa alergi". */
export function AllergyBanner({ patientId }: { patientId: string }) {
  const { can } = useAuth();
  const allowed = can(...ALLERGY_READ);
  const load = useCallback(
    async (): Promise<Schemas["AllergyView"][]> =>
      allowed ? unwrap(api.GET("/api/v1/patients/{patient_id}/allergies", { params: { path: { patient_id: patientId } } })) : [],
    [allowed, patientId],
  );
  const { data, error } = useLoad(load);
  if (!allowed) return null;

  if (error)
    return (
      <div role="alert" className="flex items-center gap-2 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-900">
        <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden />
        Data alergi gagal dimuat — verifikasi alergi langsung ke pasien sebelum memberi obat.
      </div>
    );
  if (!data) return null;
  if (data.length === 0)
    return <div className="rounded-2xl border border-slate-200 bg-white px-4 py-2 text-sm text-slate-600">Alergi: belum ada yang tercatat.</div>;

  const rows = [...data].sort((a, b) => (RANK[a.severity] ?? 9) - (RANK[b.severity] ?? 9));
  return (
    <div role="alert" aria-label="Alergi pasien" className="flex flex-wrap items-center gap-2 rounded-2xl border border-rose-300 bg-rose-50 px-4 py-2 text-sm text-rose-900">
      <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden />
      <span className="font-bold">Alergi:</span>
      {rows.map((a) => (
        <span key={a.id} className={`rounded-full px-2.5 py-0.5 ${a.severity === "berat" ? "bg-rose-600 text-white" : "bg-white ring-1 ring-rose-200"}`}>
          {a.allergen}
          {a.item_name && a.item_name !== a.allergen ? ` (${a.item_name})` : ""} · {KIND[a.allergen_kind] ?? a.allergen_kind} · {SEVERITY[a.severity] ?? a.severity}
          {a.reaction ? ` — ${a.reaction}` : ""}
        </span>
      ))}
    </div>
  );
}
