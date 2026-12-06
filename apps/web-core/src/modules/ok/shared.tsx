import type { Schemas } from "@myitaru/api-client";
import { useState } from "react";
import { Badge, Button, Input } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { attempt } from "../../lib/useLoad";

export type Booking = Schemas["BookingView"];
export type Package = Schemas["PackageView"];
export type Item = Schemas["ItemView"];

export const ORDER = "order.ok.create";
export const SCHEDULE = "ok.schedule.manage";
export const PACKAGE = "ok.package.manage";
export const OK_PERMISSIONS = [ORDER, SCHEDULE, PACKAGE];

export const STATUS: Record<string, string> = {
  scheduled: "Terjadwal",
  pre_op: "Pra-operasi",
  in_surgery: "Operasi berjalan",
  recovery: "Ruang pulih",
  completed: "Selesai",
  cancelled: "Dibatalkan",
};
const TONE: Record<string, "slate" | "green" | "amber" | "rose" | "blue"> = {
  scheduled: "slate",
  pre_op: "amber",
  in_surgery: "rose",
  recovery: "blue",
  completed: "green",
  cancelled: "slate",
};
/** Langkah berikut per status (ADR-0020); pembatalan ditangani terpisah. */
export const NEXT: Record<string, { status: "pre_op" | "in_surgery" | "recovery" | "completed"; label: string }> = {
  scheduled: { status: "pre_op", label: "Pasien tiba (pra-operasi)" },
  pre_op: { status: "in_surgery", label: "Mulai operasi (insisi)" },
  in_surgery: { status: "recovery", label: "Selesai operasi (ruang pulih)" },
  recovery: { status: "completed", label: "Selesai ruang pulih" },
};
export const ANESTHESIA: Record<string, string> = { umum: "Umum", regional: "Regional", lokal: "Lokal", sedasi: "Sedasi" };
export const URGENCY: Record<string, string> = { elektif: "Elektif", cito: "Cito" };
export const WOUND: Record<string, string> = {
  bersih: "Bersih",
  bersih_terkontaminasi: "Bersih terkontaminasi",
  terkontaminasi: "Terkontaminasi",
  kotor: "Kotor",
};
/** Kamar dan depo = kode teks; daftar ini hanya saran isian. */
export const ROOMS = ["ok_1", "ok_2", "ok_3"];
export const DEPOT = "depo_ok";

export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={TONE[status] ?? "slate"}>{STATUS[status] ?? status}</Badge>;
}

/** Cari item katalog aktif (non-narkotika diperiksa server). */
export function ItemPicker({ onPick, label = "Cari obat/BMHP" }: { onPick: (item: Item) => void; label?: string }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  async function search() {
    setError(await attempt(async () => setItems((await unwrap(api.GET("/api/v1/pharmacy/items", { params: { query: { q } } }))).items ?? [])));
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-2">
        <Input aria-label={label} placeholder={label} value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="button" variant="secondary" disabled={q.trim().length < 2} onClick={() => void search()}>
          Cari item
        </Button>
      </div>
      {error && <p className="text-sm text-rose-700">{error.code}: {error.message}</p>}
      {items?.length === 0 && <p className="text-sm text-slate-500">Item tidak ditemukan.</p>}
      {items?.map((i) => (
        <div key={i.id} className="flex items-center justify-between rounded border border-slate-200 px-2 py-1 text-sm">
          <span>
            {i.name} <span className="text-xs text-slate-500">{i.code} · {i.uom}</span>
          </span>
          <Button type="button" variant="secondary" onClick={() => (onPick(i), setItems(null), setQ(""))}>
            Pilih
          </Button>
        </div>
      ))}
    </div>
  );
}
