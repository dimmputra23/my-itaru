import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import type { Item } from "../pharmacy/shared";
import { ItemPicker } from "../pharmacy/Stock";

type Ingredient = Schemas["IngredientView"];
type Severity = Schemas["IngredientInteractionCreate"]["severity"];
type Row = { ingredient_code: string; amount: string; unit: string };

const RULES = "safety.rules.manage";
const SEVERITY: Record<Severity, string> = { minor: "Minor", moderat: "Moderat", mayor: "Mayor", kontraindikasi: "Kontraindikasi" };
const num = (v: string) => (v.trim() ? Number(v) : null);
const limitText = (g: Ingredient) =>
  g.dose_unit ? [g.max_per_dose != null && `${g.max_per_dose} ${g.dose_unit}/kali`, g.max_per_day != null && `${g.max_per_day} ${g.dose_unit}/hari`].filter(Boolean).join(" · ") : "Belum ada data";

/** Master zat aktif (KFA), batas dosis maksimum dewasa, kandungan per item, interaksi per zat (ADR-0041). */
export function Ingredients() {
  const { can } = useAuth();
  const manage = can(RULES);
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => {
    const [ingredients, interactions] = await Promise.all([unwrap(api.GET("/api/v1/safety/ingredients")), unwrap(api.GET("/api/v1/safety/ingredient-interactions"))]);
    return { ingredients, interactions };
  }, []);
  const { data, error: loadError, reload } = useLoad(load);
  const done = (err: ApiFailure | null) => {
    setError(err);
    if (!err) void reload();
  };
  const ingredients = data?.ingredients ?? [];

  const [form, setForm] = useState({ code: "", name: "", max_per_dose: "", max_per_day: "", dose_unit: "" });
  const [editing, setEditing] = useState<string | null>(null);
  const save = async () => {
    const limits = { max_per_dose: num(form.max_per_dose), max_per_day: num(form.max_per_day), dose_unit: form.dose_unit.trim() || null };
    const err = await attempt(() =>
      editing
        ? unwrap(api.PATCH("/api/v1/safety/ingredients/{code}", { params: { path: { code: editing } }, body: { name: form.name, ...limits } }))
        : unwrap(api.POST("/api/v1/safety/ingredients", { body: { code: form.code.trim(), name: form.name, ...limits } })),
    );
    if (!err) {
      setEditing(null);
      setForm({ code: "", name: "", max_per_dose: "", max_per_day: "", dose_unit: "" });
    }
    done(err);
  };

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? loadError} />
      <Card title="Zat Aktif & Dosis Maksimum">
        <p className="mb-2 text-xs text-slate-500">Batas dosis dewasa umum. Zat tanpa batas tidak diperiksa dan ditandai “belum ada data” saat e-resep.</p>
        <Table head={["Kode KFA", "Zat aktif", "Batas dosis", "Item", ""]} empty={data?.ingredients.length === 0}>
          {ingredients.map((g) => (
            <tr key={g.code}>
              <td className="px-2 py-2 font-mono text-xs">{g.code}</td>
              <td className="px-2 py-2">{g.name}</td>
              <td className="px-2 py-2 text-xs">{limitText(g)}</td>
              <td className="px-2 py-2">{g.item_count}</td>
              <td className="px-2 py-2">
                {manage && (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setEditing(g.code);
                      setForm({ code: g.code, name: g.name, max_per_dose: g.max_per_dose?.toString() ?? "", max_per_day: g.max_per_day?.toString() ?? "", dose_unit: g.dose_unit ?? "" });
                    }}
                  >
                    Ubah
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
        {manage && (
          <form
            className="mt-3 grid gap-2 md:grid-cols-6 md:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            <Field label="Kode KFA zat">
              <Input aria-label="Kode KFA zat" maxLength={32} disabled={editing !== null} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
            </Field>
            <Field label="Nama zat">
              <Input aria-label="Nama zat" maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <Field label="Maks/kali">
              <Input aria-label="Maksimum per kali" type="number" min={0} step="any" value={form.max_per_dose} onChange={(e) => setForm({ ...form, max_per_dose: e.target.value })} />
            </Field>
            <Field label="Maks/hari">
              <Input aria-label="Maksimum per hari" type="number" min={0} step="any" value={form.max_per_day} onChange={(e) => setForm({ ...form, max_per_day: e.target.value })} />
            </Field>
            <Field label="Satuan">
              <Input aria-label="Satuan dosis" maxLength={16} placeholder="mis. mg" value={form.dose_unit} onChange={(e) => setForm({ ...form, dose_unit: e.target.value })} />
            </Field>
            <div className="flex gap-2">
              <Button type="submit" disabled={!/^[0-9A-Za-z]{1,32}$/.test(form.code.trim()) || !form.name.trim()}>
                {editing ? "Simpan" : "Tambah zat"}
              </Button>
              {editing && (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setEditing(null);
                    setForm({ code: "", name: "", max_per_dose: "", max_per_day: "", dose_unit: "" });
                  }}
                >
                  Batal
                </Button>
              )}
            </div>
          </form>
        )}
      </Card>
      <ItemMapping ingredients={ingredients} manage={manage} onDone={done} />
      <IngredientInteractions data={data?.interactions} ingredients={ingredients} manage={manage} onDone={done} />
    </div>
  );
}

function ItemMapping({ ingredients, manage, onDone }: { ingredients: Ingredient[]; manage: boolean; onDone: (e: ApiFailure | null) => void }) {
  const [item, setItem] = useState<Item | null>(null);
  const [rows, setRows] = useState<Row[] | null>(null);
  const pick = async (it: Item | null) => {
    setItem(it);
    setRows(null);
    if (!it) return;
    const err = await attempt(async () => {
      const list = await unwrap(api.GET("/api/v1/safety/items/{item_id}/ingredients", { params: { path: { item_id: it.id } } }));
      setRows(list.map((g) => ({ ingredient_code: g.ingredient_code, amount: g.amount?.toString() ?? "", unit: g.unit ?? "" })));
    });
    onDone(err);
  };
  const save = async () => {
    if (!item || !rows) return;
    const body = { ingredients: rows.map((r) => ({ ingredient_code: r.ingredient_code, amount: num(r.amount), unit: r.unit.trim() || null })) };
    onDone(await attempt(() => unwrap(api.PUT("/api/v1/safety/items/{item_id}/ingredients", { params: { path: { item_id: item.id } }, body }))));
  };
  const set = (idx: number, patch: Partial<Row>) => setRows(rows?.map((r, i) => (i === idx ? { ...r, ...patch } : r)) ?? null);
  const valid = rows?.every((r) => r.ingredient_code && (!r.amount.trim()) === (!r.unit.trim())) ?? false;

  return (
    <Card title="Kandungan Zat Aktif per Item">
      <Field label="Item obat">
        <ItemPicker value={item} onPick={(it) => void pick(it)} />
      </Field>
      {rows && (
        <div className="mt-3 flex flex-col gap-2">
          {rows.length === 0 && <p className="text-sm text-slate-500">Belum dipetakan: interaksi zat & dosis maksimum item ini tidak diperiksa.</p>}
          {rows.map((r, idx) => (
            <div key={idx} className="grid gap-2 md:grid-cols-[2fr_1fr_1fr_auto] md:items-end">
              <Field label="Zat aktif">
                <Select aria-label="Zat aktif" value={r.ingredient_code} disabled={!manage} onChange={(e) => set(idx, { ingredient_code: e.target.value })}>
                  <option value="">— pilih —</option>
                  {ingredients.map((g) => (
                    <option key={g.code} value={g.code}>
                      {g.name} ({g.code})
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={`Kekuatan per ${item?.uom ?? "satuan"}`}>
                <Input aria-label="Kekuatan" type="number" min={0} step="any" disabled={!manage} value={r.amount} onChange={(e) => set(idx, { amount: e.target.value })} />
              </Field>
              <Field label="Satuan">
                <Input aria-label="Satuan kekuatan" maxLength={16} placeholder="mis. mg" disabled={!manage} value={r.unit} onChange={(e) => set(idx, { unit: e.target.value })} />
              </Field>
              {manage && (
                <Button variant="secondary" onClick={() => setRows(rows.filter((_, i) => i !== idx))}>
                  Hapus
                </Button>
              )}
            </div>
          ))}
          {manage && (
            <div className="flex gap-2">
              <Button variant="secondary" disabled={rows.length >= 10} onClick={() => setRows([...rows, { ingredient_code: "", amount: "", unit: "" }])}>
                Tambah zat
              </Button>
              <Button disabled={!valid} onClick={() => void save()}>
                Simpan kandungan
              </Button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function IngredientInteractions({
  data,
  ingredients,
  manage,
  onDone,
}: {
  data: Schemas["IngredientInteractionView"][] | undefined;
  ingredients: Ingredient[];
  manage: boolean;
  onDone: (e: ApiFailure | null) => void;
}) {
  const empty = { ingredient_a: "", ingredient_b: "", severity: "moderat" as Severity, description: "", recommendation: "" };
  const [form, setForm] = useState(empty);
  return (
    <Card title="Interaksi per Zat Aktif">
      <p className="mb-2 text-xs text-slate-500">Berlaku untuk semua item yang mengandung zat tersebut.</p>
      <Table head={["Zat A", "Zat B", "Tingkat", "Keterangan", "Status", ""]} empty={data?.length === 0}>
        {data?.map((d) => (
          <tr key={d.id} className={d.is_active ? "" : "text-slate-400"}>
            <td className="px-2 py-2">{d.ingredient_a_name}</td>
            <td className="px-2 py-2">{d.ingredient_b_name}</td>
            <td className="px-2 py-2">
              <Badge tone={d.severity === "kontraindikasi" || d.severity === "mayor" ? "rose" : "amber"}>{SEVERITY[d.severity as Severity] ?? d.severity}</Badge>
            </td>
            <td className="px-2 py-2">
              {d.description}
              {d.recommendation && <div className="text-xs text-slate-500">Saran: {d.recommendation}</div>}
            </td>
            <td className="px-2 py-2">{d.is_active ? "Aktif" : "Nonaktif"}</td>
            <td className="px-2 py-2">
              {manage && (
                <Button
                  variant="secondary"
                  onClick={async () =>
                    onDone(await attempt(() => unwrap(api.PATCH("/api/v1/safety/ingredient-interactions/{interaction_id}", { params: { path: { interaction_id: d.id } }, body: { is_active: !d.is_active } }))))
                  }
                >
                  {d.is_active ? "Nonaktifkan" : "Aktifkan"}
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {manage && (
        <form
          className="mt-3 grid gap-2 md:grid-cols-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const err = await attempt(() =>
              unwrap(api.POST("/api/v1/safety/ingredient-interactions", { body: { ...form, recommendation: form.recommendation.trim() || null } })),
            );
            if (!err) setForm(empty);
            onDone(err);
          }}
        >
          {(["ingredient_a", "ingredient_b"] as const).map((k, i) => (
            <Field key={k} label={`Zat ${i ? "B" : "A"}`}>
              <Select aria-label={`Zat ${i ? "B" : "A"}`} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                <option value="">— pilih —</option>
                {ingredients.map((g) => (
                  <option key={g.code} value={g.code}>
                    {g.name} ({g.code})
                  </option>
                ))}
              </Select>
            </Field>
          ))}
          <Field label="Tingkat">
            <Select aria-label="Tingkat interaksi zat" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value as Severity })}>
              {Object.entries(SEVERITY).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Keterangan">
            <Input aria-label="Keterangan interaksi zat" maxLength={1000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </Field>
          <Field label="Saran">
            <Input aria-label="Saran klinis zat" maxLength={500} value={form.recommendation} onChange={(e) => setForm({ ...form, recommendation: e.target.value })} />
          </Field>
          <div>
            <Button type="submit" disabled={!form.ingredient_a || !form.ingredient_b || form.ingredient_a === form.ingredient_b || !form.description.trim()}>
              Tambah interaksi zat
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
