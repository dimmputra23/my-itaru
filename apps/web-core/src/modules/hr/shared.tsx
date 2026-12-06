import type { Schemas } from "@myitaru/api-client";
import { useCallback } from "react";
import { Badge } from "../../components/ui";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { useLoad } from "../../lib/useLoad";

export type Employee = Schemas["EmployeeView"];

export const PROFESSION: Record<string, string> = {
  medis: "Tenaga Medis",
  keperawatan: "Keperawatan",
  kebidanan: "Kebidanan",
  farmasi: "Farmasi",
  penunjang: "Penunjang",
  non_medis: "Non-Medis",
};
export const SHIFT: Record<string, string> = { pagi: "Pagi", siang: "Siang", malam: "Malam" };
export const LEAVE_TYPE: Record<string, string> = { tahunan: "Cuti tahunan", sakit: "Sakit", izin: "Izin" };
export const WEEKDAY = ["", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];

const LEAVE_STATUS: Record<string, [string, "amber" | "blue" | "green" | "rose" | "slate"]> = {
  pending: ["Menunggu Kepala Unit", "amber"],
  unit_approved: ["Menunggu SDM", "blue"],
  approved: ["Disetujui", "green"],
  rejected: ["Ditolak", "rose"],
  cancelled: ["Dibatalkan", "slate"],
};
const SWAP_STATUS: Record<string, [string, "amber" | "blue" | "green" | "rose" | "slate"]> = {
  pending_peer: ["Menunggu rekan", "amber"],
  pending_approval: ["Menunggu Kepala Unit", "blue"],
  approved: ["Disetujui", "green"],
  rejected: ["Ditolak", "rose"],
  cancelled: ["Dibatalkan", "slate"],
};

export function LeaveBadge({ status }: { status: string }) {
  const [label, tone] = LEAVE_STATUS[status] ?? [status, "slate"];
  return <Badge tone={tone}>{label}</Badge>;
}

export function SwapBadge({ status }: { status: string }) {
  const [label, tone] = SWAP_STATUS[status] ?? [status, "slate"];
  return <Badge tone={tone}>{label}</Badge>;
}

/** Data pegawai milik akun ini; `null` bila akun belum ditautkan (403 EMPLOYEE_NOT_LINKED). */
export function useMyEmployee() {
  const load = useCallback(async () => {
    try {
      return await unwrap(api.GET("/api/v1/hr/me"));
    } catch (e) {
      if (e instanceof ApiFailure && e.code === "EMPLOYEE_NOT_LINKED") return null;
      throw e;
    }
  }, []);
  return useLoad<Employee | null>(load);
}

export function NotLinked() {
  return (
    <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      Akun Anda belum tertaut ke data pegawai. Hubungi bagian SDM.
    </p>
  );
}

export function Table({ head, children, empty }: { head: string[]; children: React.ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
          <tr>
            {head.map((h) => (
              <th key={h} className="px-2 py-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
      {empty && <p className="px-2 py-3 text-sm text-slate-500">Tidak ada data.</p>}
    </div>
  );
}

/** YYYY-MM-DD ditambah `days` hari (tanpa geser zona). */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
