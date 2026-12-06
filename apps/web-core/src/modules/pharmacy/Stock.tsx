import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDate, formatDateTime, todayWib } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { type Item, LOCATIONS, MOVEMENT, itemLabel } from "./shared";

type Batch = Schemas["BatchView"];

function LocationInput({ value, onChange, label = "Lokasi" }: { value: string; onChange: (v: string) => void; label?: string }) {
  return (
    <Field label={label} hint="kode, mis. gudang_utama">
      <Input list="stock-locations" value={value} onChange={(e) => onChange(e.target.value)} />
      <datalist id="stock-locations">
        {LOCATIONS.map((l) => (
          <option key={l} value={l} />
        ))}
      </datalist>
    </Field>
  );
}

/** Pencarian item katalog untuk form stok/defecta. */
export function ItemPicker({ value, onPick }: { value: Item | null; onPick: (i: Item | null) => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Item[]>([]);
  const [error, setError] = useState<ApiFailure | null>(null);
  if (value)
    return (
      <p className="text-sm">
        <span className="font-semibold">{itemLabel(value)}</span> ({value.uom}){" "}
        <button type="button" className="text-xs text-sky-700 underline" onClick={() => onPick(null)}>
          ganti
        </button>
      </p>
    );
  return (
    <div>
      <ErrorBanner error={error} />
      <div className="flex gap-2">
        <Input aria-label="Cari item" placeholder="Cari item (min. 2 huruf)" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button
          variant="secondary"
          disabled={q.trim().length < 2}
          onClick={() =>
            void attempt(async () => setResults((await unwrap(api.GET("/api/v1/pharmacy/items", { params: { query: { q: q.trim() } } }))).items ?? [])).then(setError)
          }
        >
          Cari
        </Button>
      </div>
      {results.map((i) => (
        <button key={i.id} type="button" className="block w-full rounded px-2 py-1 text-left text-sm hover:bg-slate-100" onClick={() => onPick(i)}>
          {itemLabel(i)} <span className="text-xs text-slate-500">{i.code}</span>
        </button>
      ))}
    </div>
  );
}

/** Stok per batch per lokasi + penerimaan, mutasi, penyesuaian (ADR-0018). */
export function Stock() {
  const { can } = useAuth();
  const manage = can("pharmacy.stock.manage");
  const [location, setLocation] = useState("");
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState({ location: "", q: "" });
  const load = useCallback(
    async () =>
      (await unwrap(api.GET("/api/v1/pharmacy/stock", { params: { query: { location: filter.location || undefined, q: filter.q || undefined } } }))).items ?? [],
    [filter],
  );
  const { data, error, reload } = useLoad(load);
  const [selected, setSelected] = useState<Batch | null>(null);

  return (
    <div className="flex flex-col gap-4">
      {manage && <Receive onDone={reload} />}
      <Card title="Stok per batch">
        <form
          className="mb-3 flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setFilter({ location: location.trim(), q: q.trim() });
          }}
        >
          <LocationInput value={location} onChange={setLocation} />
          <Field label="Item">
            <Input value={q} placeholder="nama/kode (min. 2 huruf)" onChange={(e) => setQ(e.target.value)} />
          </Field>
          <Button type="submit" variant="secondary" disabled={q.trim().length === 1}>
            Tampilkan
          </Button>
        </form>
        <ErrorBanner error={error} />
        <Table head={["Item", "Lokasi", "Batch", "Kedaluwarsa", "Stok", ""]} empty={data?.length === 0}>
          {data?.map((b) => (
            <tr key={b.id}>
              <td className="px-2 py-2 font-semibold">
                {b.item_name}
                <span className="block text-xs font-normal text-slate-500">{b.item_code}</span>
              </td>
              <td className="px-2 py-2">{b.location}</td>
              <td className="px-2 py-2 font-mono text-xs">{b.batch_no}</td>
              <td className="px-2 py-2">
                {formatDate(b.expires_on)} {b.expired && <Badge tone="rose">Kedaluwarsa</Badge>}
              </td>
              <td className="px-2 py-2">
                {b.qty_on_hand} {b.uom}
              </td>
              <td className="px-2 py-2 text-right">
                {manage && (
                  <Button variant="secondary" onClick={() => setSelected(b)}>
                    Mutasi
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {selected && (
        <Move
          key={selected.id}
          batch={selected}
          onDone={async () => {
            setSelected(null);
            await reload();
          }}
        />
      )}
    </div>
  );
}

function Receive({ onDone }: { onDone: () => Promise<void> }) {
  const [item, setItem] = useState<Item | null>(null);
  const empty = { location: "gudang_utama", batch_no: "", expires_on: "", quantity: "" };
  const [form, setForm] = useState(empty);
  const [defecta, setDefecta] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const loadOrdered = useCallback(async () => (await unwrap(api.GET("/api/v1/pharmacy/defecta", { params: { query: { status: "ordered" } } }))).items ?? [], []);
  const ordered = useLoad(loadOrdered);
  const matching = (ordered.data ?? []).filter((d) => d.item_id === item?.id && d.location === form.location.trim());
  const save = async () => {
    const err = await attempt(() =>
      unwrap(
        api.POST("/api/v1/pharmacy/stock/receive", {
          body: { item_id: item?.id ?? "", location: form.location.trim(), batch_no: form.batch_no.trim(), expires_on: form.expires_on, quantity: Number(form.quantity), defecta_order_id: defecta || null },
        }),
      ),
    );
    setError(err);
    if (!err) {
      setForm(empty);
      setItem(null);
      setDefecta("");
      await Promise.all([onDone(), ordered.reload()]);
    }
  };
  return (
    <Card title="Penerimaan barang">
      <ErrorBanner error={error} />
      <ItemPicker value={item} onPick={setItem} />
      <div className="mt-3 grid gap-3 md:grid-cols-4">
        <LocationInput value={form.location} onChange={(v) => setForm({ ...form, location: v })} />
        <Field label="No. batch">
          <Input value={form.batch_no} onChange={(e) => setForm({ ...form, batch_no: e.target.value })} />
        </Field>
        <Field label="Kedaluwarsa">
          <Input type="date" min={todayWib()} value={form.expires_on} onChange={(e) => setForm({ ...form, expires_on: e.target.value })} />
        </Field>
        <Field label="Jumlah (satuan terkecil)">
          <Input type="number" min={1} value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
        </Field>
        {matching.length > 0 && (
          <Field label="Untuk defecta">
            <Select value={defecta} onChange={(e) => setDefecta(e.target.value)}>
              <option value="">— tanpa defecta —</option>
              {matching.map((d) => (
                <option key={d.id} value={d.id}>
                  Dipesan {d.qty_ordered} · {formatDate(d.ordered_at ?? d.created_at)}
                </option>
              ))}
            </Select>
          </Field>
        )}
      </div>
      <Button className="mt-3" disabled={!item || !form.batch_no.trim() || !form.expires_on || !(Number(form.quantity) > 0)} onClick={() => void save()}>
        Terima
      </Button>
    </Card>
  );
}

function Move({ batch, onDone }: { batch: Batch; onDone: () => Promise<void> }) {
  const [to, setTo] = useState("depo_ralan");
  const [qty, setQty] = useState("");
  const [delta, setDelta] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<ApiFailure | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    const err = await attempt(action);
    setError(err);
    if (!err) await onDone();
  };
  return (
    <Card title={`Mutasi · ${batch.item_name} · batch ${batch.batch_no} · ${batch.location} (${batch.qty_on_hand} ${batch.uom})`}>
      <ErrorBanner error={error} />
      <div className="grid gap-4 md:grid-cols-2">
        <div className="flex flex-wrap items-end gap-2">
          <LocationInput label="Pindah ke" value={to} onChange={setTo} />
          <Field label="Jumlah">
            <Input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} />
          </Field>
          <Button
            disabled={!(Number(qty) > 0)}
            onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/stock/transfer", { body: { batch_id: batch.id, to_location: to.trim(), quantity: Number(qty) } })))}
          >
            Mutasi
          </Button>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Selisih (+/−)">
            <Input type="number" value={delta} onChange={(e) => setDelta(e.target.value)} />
          </Field>
          <Field label="Alasan">
            <Input value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <Button
            variant="secondary"
            disabled={!Number(delta) || reason.trim().length < 3}
            onClick={() => void run(() => unwrap(api.POST("/api/v1/pharmacy/stock/adjust", { body: { batch_id: batch.id, quantity_delta: Number(delta), reason: reason.trim() } })))}
          >
            Sesuaikan
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function Expiring() {
  const [days, setDays] = useState(90);
  const load = useCallback(async () => (await unwrap(api.GET("/api/v1/pharmacy/stock/expiring", { params: { query: { days } } }))).items ?? [], [days]);
  const { data, error } = useLoad(load);
  return (
    <Card
      title="Batch kedaluwarsa / segera kedaluwarsa"
      actions={
        <Select aria-label="Rentang" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 90, 180, 365].map((d) => (
            <option key={d} value={d}>
              ≤ {d} hari
            </option>
          ))}
        </Select>
      }
    >
      <ErrorBanner error={error} />
      <Table head={["Item", "Lokasi", "Batch", "Kedaluwarsa", "Stok"]} empty={data?.length === 0}>
        {data?.map((b) => (
          <tr key={b.id}>
            <td className="px-2 py-2 font-semibold">{b.item_name}</td>
            <td className="px-2 py-2">{b.location}</td>
            <td className="px-2 py-2 font-mono text-xs">{b.batch_no}</td>
            <td className="px-2 py-2">
              {formatDate(b.expires_on)} {b.expired ? <Badge tone="rose">Kedaluwarsa</Badge> : <Badge tone="amber">Segera</Badge>}
            </td>
            <td className="px-2 py-2">
              {b.qty_on_hand} {b.uom}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

export function StockCards() {
  const [item, setItem] = useState<Item | null>(null);
  const [month, setMonth] = useState(todayWib().slice(0, 7));
  const load = useCallback(
    async () => (item ? ((await unwrap(api.GET("/api/v1/pharmacy/stock-cards", { params: { query: { item_id: item.id, month: month || undefined } } }))).items ?? []) : []),
    [item, month],
  );
  const { data, error } = useLoad(load);
  return (
    <Card title="Kartu stok">
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <ItemPicker value={item} onPick={setItem} />
        <Field label="Bulan">
          <Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
        </Field>
      </div>
      <ErrorBanner error={error} />
      <Table head={["Waktu", "Lokasi", "Batch", "Mutasi", "Jumlah", "Saldo batch", "Petugas"]} empty={!!item && data?.length === 0}>
        {data?.map((c) => (
          <tr key={c.id}>
            <td className="px-2 py-2 text-xs">{formatDateTime(c.created_at)}</td>
            <td className="px-2 py-2">{c.location}</td>
            <td className="px-2 py-2 font-mono text-xs">{c.batch_no}</td>
            <td className="px-2 py-2">
              {MOVEMENT[c.movement] ?? c.movement}
              {c.verified_by && <Badge tone="blue">Diverifikasi ganda</Badge>}
            </td>
            <td className={`px-2 py-2 font-semibold ${c.qty_delta < 0 ? "text-rose-700" : "text-emerald-700"}`}>{c.qty_delta > 0 ? `+${c.qty_delta}` : c.qty_delta}</td>
            <td className="px-2 py-2">{c.balance_after}</td>
            <td className="px-2 py-2 text-xs">{c.performer_name}</td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}
