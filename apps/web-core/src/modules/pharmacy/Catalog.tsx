import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { type Item, RiskFlags, WARNING, itemLabel } from "./shared";

type Kind = Schemas["ItemCreate"]["kind"];
type Controlled = Schemas["ItemCreate"]["controlled_class"];
type Form = {
  code: string;
  name: string;
  generic_name: string;
  dosage_form: string;
  strength: string;
  uom: string;
  kind: Kind;
  kfa_code: string;
  is_fornas: boolean;
  controlled_class: Controlled;
  is_lasa: boolean;
  is_high_alert: boolean;
  min_stock: string;
  max_stock: string;
  is_active: boolean;
};
const EMPTY: Form = {
  code: "",
  name: "",
  generic_name: "",
  dosage_form: "",
  strength: "",
  uom: "",
  kind: "obat",
  kfa_code: "",
  is_fornas: false,
  controlled_class: "none",
  is_lasa: false,
  is_high_alert: false,
  min_stock: "0",
  max_stock: "0",
  is_active: true,
};

/** Kolom opsional kosong dikirim null; kode hanya saat item baru. */
function toBody(f: Form) {
  return {
    name: f.name.trim(),
    generic_name: f.generic_name.trim() || null,
    dosage_form: f.dosage_form.trim() || null,
    strength: f.strength.trim() || null,
    uom: f.uom.trim(),
    kind: f.kind,
    kfa_code: f.kfa_code.trim() || null,
    is_fornas: f.is_fornas,
    controlled_class: f.controlled_class,
    is_lasa: f.is_lasa,
    is_high_alert: f.is_high_alert,
    min_stock: Number(f.min_stock),
    max_stock: Number(f.max_stock),
    is_active: f.is_active,
  };
}

/** Katalog obat/BMHP/alkes dengan penanda Fornas, KFA, golongan, LASA, high alert. */
export function Catalog() {
  const { can } = useAuth();
  const manage = can("pharmacy.stock.manage");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/pharmacy/items", { params: { query: { q: query || undefined, include_inactive: manage || undefined } } }))).items ?? [],
    [query, manage],
  );
  const { data, error, reload } = useLoad(load);
  const [editing, setEditing] = useState<Item | "new" | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);

  const open = (it: Item | "new") => {
    setForm(
      it === "new"
        ? EMPTY
        : {
            ...EMPTY,
            ...it,
            generic_name: it.generic_name ?? "",
            dosage_form: it.dosage_form ?? "",
            strength: it.strength ?? "",
            kfa_code: it.kfa_code ?? "",
            min_stock: String(it.min_stock),
            max_stock: String(it.max_stock),
          },
    );
    setEditing(it);
  };
  const save = async () => {
    const err = await attempt(() =>
      editing === "new"
        ? unwrap(api.POST("/api/v1/pharmacy/items", { body: { ...toBody(form), code: form.code.trim() } }))
        : unwrap(api.PATCH("/api/v1/pharmacy/items/{item_id}", { params: { path: { item_id: (editing as Item).id } }, body: toBody(form) })),
    );
    setActionError(err);
    if (!err) {
      setEditing(null);
      await reload();
    }
  };
  const text = (key: keyof Form, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      <Input value={form[key] as string} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </Field>
  );
  const check = (key: keyof Form, label: string) => (
    <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
      <input type="checkbox" checked={form[key] as boolean} onChange={(e) => setForm({ ...form, [key]: e.target.checked })} /> {label}
    </label>
  );

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {editing && (
        <Card title={editing === "new" ? "Item baru" : `Ubah ${editing.code}`}>
          <div className="grid gap-3 md:grid-cols-4">
            {editing === "new" && text("code", "Kode item")}
            {text("name", "Nama dagang/nama item")}
            {text("generic_name", "Nama generik")}
            {text("dosage_form", "Sediaan", "mis. tablet, sirup")}
            {text("strength", "Kekuatan", "mis. 500 mg")}
            {text("uom", "Satuan terkecil")}
            <Field label="Jenis">
              <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as Kind })}>
                <option value="obat">Obat</option>
                <option value="bmhp">BMHP</option>
                <option value="alkes">Alkes</option>
              </Select>
            </Field>
            {text("kfa_code", "Kode KFA (opsional)")}
            <Field label="Golongan">
              <Select value={form.controlled_class} onChange={(e) => setForm({ ...form, controlled_class: e.target.value as Controlled })}>
                <option value="none">Bukan obat terkendali</option>
                <option value="narkotika">{WARNING.narkotika}</option>
                <option value="psikotropika">{WARNING.psikotropika}</option>
              </Select>
            </Field>
            {text("min_stock", "Stok minimum", "dasar usulan defecta")}
            {text("max_stock", "Stok maksimum")}
          </div>
          <div className="mt-3 flex flex-wrap gap-4">
            {check("is_fornas", "Fornas")}
            {check("is_lasa", "LASA")}
            {check("is_high_alert", "High Alert")}
            {check("is_active", "Aktif")}
          </div>
          <div className="mt-3 flex gap-2">
            <Button onClick={() => void save()}>Simpan</Button>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Batal
            </Button>
          </div>
        </Card>
      )}
      <Card title="Katalog Obat & BMHP" actions={manage && <Button onClick={() => open("new")}>+ Item</Button>}>
        <form
          className="mb-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(q.trim());
          }}
        >
          <Input aria-label="Cari katalog" placeholder="Nama, generik, atau kode (min. 2 huruf)" value={q} onChange={(e) => setQ(e.target.value)} className="flex-1" />
          <Button type="submit" variant="secondary" disabled={q.trim().length === 1}>
            Cari
          </Button>
        </form>
        <Table head={["Item", "Satuan", "Referensi", "Stok min/maks", ""]} empty={data?.length === 0}>
          {data?.map((it) => (
            <tr key={it.id}>
              <td className="px-2 py-2">
                <span className="font-semibold">{itemLabel(it)}</span>
                <RiskFlags item={it} />
                <span className="block text-xs text-slate-500">
                  {it.code}
                  {it.generic_name ? ` · ${it.generic_name}` : ""}
                </span>
              </td>
              <td className="px-2 py-2">{it.uom}</td>
              <td className="px-2 py-2 text-xs">
                {it.is_fornas && <Badge tone="green">Fornas</Badge>} {it.kfa_code && `KFA ${it.kfa_code}`}
              </td>
              <td className="px-2 py-2">
                {it.min_stock} / {it.max_stock}
              </td>
              <td className="px-2 py-2 text-right">
                {!it.is_active && <Badge tone="slate">Nonaktif</Badge>}
                {manage && (
                  <Button variant="secondary" className="ml-2" onClick={() => open(it)}>
                    Ubah
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
