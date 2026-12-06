import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { DEFECTA_STATUS, LOCATIONS, WARNING } from "./shared";

/** Rekap bulanan Narkotika/Psikotropika dari kartu stok. */
export function ControlledReport() {
  const [month, setMonth] = useState(todayWib().slice(0, 7));
  const [location, setLocation] = useState("");
  const load = useCallback(
    async () => (month ? ((await unwrap(api.GET("/api/v1/pharmacy/reports/controlled", { params: { query: { month, location: location || undefined } } }))).items ?? []) : []),
    [month, location],
  );
  const { data, error } = useLoad(load);
  return (
    <Card title="Laporan Narkotika & Psikotropika">
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Field label="Bulan">
          <Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
        </Field>
        <Field label="Lokasi">
          <Select value={location} onChange={(e) => setLocation(e.target.value)}>
            <option value="">Semua lokasi</option>
            {LOCATIONS.map((l) => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <ErrorBanner error={error} />
      <Table head={["Item", "Golongan", "Saldo awal", "Masuk", "Keluar", "Saldo akhir"]} empty={data?.length === 0}>
        {data?.map((r) => (
          <tr key={r.item_id}>
            <td className="px-2 py-2 font-semibold">
              {r.name}
              <span className="block text-xs font-normal text-slate-500">{r.code}</span>
            </td>
            <td className="px-2 py-2">{WARNING[r.controlled_class] ?? r.controlled_class}</td>
            <td className="px-2 py-2">{r.opening}</td>
            <td className="px-2 py-2 text-emerald-700">{r.received}</td>
            <td className="px-2 py-2 text-rose-700">{r.issued}</td>
            <td className="px-2 py-2 font-semibold">
              {r.closing} {r.uom}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

/** Usulan pengadaan otomatis (stok < minimum) dan daftar defecta. */
export function Defecta() {
  const { can } = useAuth();
  const manage = can("pharmacy.defecta.manage");
  const [location, setLocation] = useState("depo_ralan");
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const loadSuggestions = useCallback(
    async () => (manage && location ? ((await unwrap(api.GET("/api/v1/pharmacy/defecta/suggestions", { params: { query: { location } } }))).items ?? []) : []),
    [manage, location],
  );
  const suggestions = useLoad(loadSuggestions);
  const loadOrders = useCallback(async () => (await unwrap(api.GET("/api/v1/pharmacy/defecta"))).items ?? [], []);
  const orders = useLoad(loadOrders);
  const [qty, setQty] = useState<Record<string, string>>({});

  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setActionError(err);
    if (!err) await Promise.all([suggestions.reload(), orders.reload()]);
  };

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={actionError} />
      {manage && (
        <Card
          title="Usulan Defecta"
          actions={
            <Select aria-label="Lokasi" value={location} onChange={(e) => setLocation(e.target.value)}>
              {LOCATIONS.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </Select>
          }
        >
          <ErrorBanner error={suggestions.error} />
          <Table head={["Item", "Stok", "Min / Maks", "Usulan", ""]} empty={suggestions.data?.length === 0}>
            {suggestions.data?.map((s) => (
              <tr key={s.item_id}>
                <td className="px-2 py-2 font-semibold">
                  {s.name}
                  <span className="block text-xs font-normal text-slate-500">{s.code}</span>
                </td>
                <td className="px-2 py-2 text-rose-700">
                  {s.on_hand} {s.uom}
                </td>
                <td className="px-2 py-2">
                  {s.min_stock} / {s.max_stock}
                </td>
                <td className="px-2 py-2 font-semibold">{s.suggested}</td>
                <td className="px-2 py-2 text-right">
                  {s.open_order_id ? (
                    <Badge tone="blue">Sudah ada defecta</Badge>
                  ) : (
                    <Button onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/defecta", { body: { item_id: s.item_id, location } })))}>Buat defecta</Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      <Card title="Daftar Defecta">
        <ErrorBanner error={orders.error} />
        <Table head={["Dibuat", "Item", "Lokasi", "Usulan", "Dipesan", "Status", ""]} empty={orders.data?.length === 0}>
          {orders.data?.map((d) => (
            <tr key={d.id}>
              <td className="px-2 py-2 text-xs">{formatDateTime(d.created_at)}</td>
              <td className="px-2 py-2 font-semibold">{d.name}</td>
              <td className="px-2 py-2">{d.location}</td>
              <td className="px-2 py-2">{d.qty_suggested}</td>
              <td className="px-2 py-2">{d.qty_ordered ?? "—"}</td>
              <td className="px-2 py-2">{DEFECTA_STATUS[d.status] ?? d.status}</td>
              <td className="px-2 py-2">
                {manage && d.status === "draft" && (
                  <div className="flex justify-end gap-2">
                    <Input
                      aria-label={`Jumlah pesan ${d.name}`}
                      type="number"
                      min={1}
                      className="w-24"
                      value={qty[d.id] ?? String(d.qty_suggested || "")}
                      onChange={(e) => setQty({ ...qty, [d.id]: e.target.value })}
                    />
                    <Button
                      onClick={() =>
                        void run(() =>
                          unwrap(
                            api.POST("/api/v1/pharmacy/defecta/{order_id}/order", {
                              params: { path: { order_id: d.id } },
                              body: { qty_ordered: Number(qty[d.id] ?? d.qty_suggested) },
                            }),
                          ),
                        )
                      }
                    >
                      Pesan
                    </Button>
                  </div>
                )}
                {manage && (d.status === "draft" || d.status === "ordered") && (
                  <Button variant="danger" className="ml-2" onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/defecta/{order_id}/cancel", { params: { path: { order_id: d.id } } })))}>
                    Batal
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
        <p className="mt-2 text-xs text-slate-500">Defecta berstatus Dipesan selesai saat barangnya diterima di tab Stok (pilih defecta pada form penerimaan).</p>
      </Card>
    </div>
  );
}
