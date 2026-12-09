import type { Schemas } from "@myitaru/api-client";
import { Badge } from "../../components/ui";

export type Item = Schemas["ItemView"];
export type Rx = Schemas["RxView"];

export const RX_STATUS: Record<string, string> = {
  submitted: "Menunggu telaah",
  reviewed: "Siap diserahkan",
  rejected: "Ditolak",
  dispensed: "Diserahkan",
  cancelled: "Dibatalkan",
};
const RX_TONE: Record<string, "slate" | "green" | "amber" | "rose" | "blue"> = {
  submitted: "amber",
  reviewed: "blue",
  rejected: "rose",
  dispensed: "green",
  cancelled: "slate",
};
export const SETTING: Record<string, string> = { ralan: "Rawat Jalan", ranap: "Rawat Inap" };
export const MOVEMENT: Record<string, string> = {
  receive: "Penerimaan",
  dispense: "Penyerahan resep",
  transfer_out: "Mutasi keluar",
  transfer_in: "Mutasi masuk",
  adjust: "Penyesuaian",
  surgery_use: "Pemakaian OK",
  surgery_return: "Pengembalian OK",
};
export const WARNING: Record<string, string> = {
  inactive: "Nonaktif",
  narkotika: "Narkotika",
  psikotropika: "Psikotropika",
  lasa: "LASA",
  high_alert: "High Alert",
  allergy: "Alergi pasien",
  interaction: "Interaksi obat",
  max_dose: "Melebihi dosis maksimum",
};
export const DEFECTA_STATUS: Record<string, string> = { draft: "Draf", ordered: "Dipesan", received: "Diterima", cancelled: "Dibatalkan" };
/** Lokasi stok = kode teks (ADR-0018); daftar ini hanya saran isian, server menerima kode lain. */
export const LOCATIONS = ["gudang_utama", "depo_ralan", "depo_ranap"];

export function RxBadge({ status }: { status: string }) {
  return <Badge tone={RX_TONE[status] ?? "slate"}>{RX_STATUS[status] ?? status}</Badge>;
}

/** Penanda risiko item: golongan, LASA, high alert. */
export function RiskFlags({ item }: { item: { controlled_class: string; is_lasa: boolean; is_high_alert: boolean } }) {
  return (
    <span className="ml-1 inline-flex gap-1 align-middle">
      {item.controlled_class !== "none" && <Badge tone="rose">{WARNING[item.controlled_class]}</Badge>}
      {item.is_lasa && <Badge tone="amber">LASA</Badge>}
      {item.is_high_alert && <Badge tone="rose">High Alert</Badge>}
    </span>
  );
}

export function itemLabel(i: { name: string; strength?: string | null; dosage_form?: string | null }) {
  return [i.name, i.strength, i.dosage_form].filter(Boolean).join(" · ");
}
