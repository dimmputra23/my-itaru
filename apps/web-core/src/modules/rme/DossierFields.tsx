import { Plus, Trash2 } from "lucide-react";
import { Button, Field, Input, Select } from "../../components/ui";
import type { Fld, Raw, RawForm, RawRow } from "./dossierForm";
import { TEXTAREA } from "./shared";

function Scalar({ f, value, onChange, disabled }: { f: Fld; value: string | string[]; onChange: (v: string | string[]) => void; disabled: boolean }) {
  const s = typeof value === "string" ? value : "";
  switch (f.type) {
    case "longtext":
      return <textarea aria-label={f.label} className={TEXTAREA} value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
    case "bool":
      return (
        <Select aria-label={f.label} value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          <option value="true">Ya</option>
          <option value="false">Tidak</option>
        </Select>
      );
    case "int":
    case "decimal":
      return (
        <Input
          aria-label={f.label}
          type="number"
          step={f.type === "int" ? 1 : "any"}
          min={f.min ?? undefined}
          max={f.max ?? undefined}
          value={s}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      );
    case "date":
    case "time":
      return <Input aria-label={f.label} type={f.type} value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
    case "datetime":
      return <Input aria-label={f.label} type="datetime-local" value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
    case "choice":
      return (
        <Select aria-label={f.label} value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          {f.options.map((o) => (
            <option key={o.code} value={o.code}>
              {o.label}
              {o.points !== null ? ` (${o.points})` : ""}
            </option>
          ))}
        </Select>
      );
    case "multichoice": {
      const selected = Array.isArray(value) ? value : [];
      return (
        <div className="flex flex-wrap gap-3">
          {f.options.map((o) => (
            <label key={o.code} className="flex items-center gap-1 text-sm">
              <input
                type="checkbox"
                disabled={disabled}
                checked={selected.includes(o.code)}
                onChange={(e) => onChange(e.target.checked ? [...selected, o.code] : selected.filter((c) => c !== o.code))}
              />
              {o.label}
            </label>
          ))}
        </div>
      );
    }
    default:
      return <Input aria-label={f.label} value={s} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
  }
}

function Rows({ f, rows, onChange, disabled }: { f: Fld; rows: RawRow[]; onChange: (r: RawRow[]) => void; disabled: boolean }) {
  const blank = (): RawRow => Object.fromEntries(f.columns.map((c) => [c.code, c.type === "multichoice" ? [] : ""]));
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200">
      <table className="min-w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs">
          <tr>
            {f.columns.map((c) => (
              <th key={c.code} className="px-2 py-1.5 font-semibold">
                {c.label}
                {c.required && <span className="text-rose-600">*</span>}
              </th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={`${f.code}-${i}`} className="border-t border-slate-100">
              {f.columns.map((c) => (
                <td key={c.code} className="px-1 py-1">
                  <Scalar f={c} value={r[c.code] ?? ""} disabled={disabled} onChange={(v) => onChange(rows.map((x, j) => (j === i ? { ...x, [c.code]: v } : x)))} />
                </td>
              ))}
              <td className="px-1">
                {!disabled && (
                  <button type="button" title="Hapus baris" onClick={() => onChange(rows.filter((_, j) => j !== i))} className="p-1 text-rose-600">
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!disabled && rows.length < f.max_rows && (
        <div className="p-2">
          <Button variant="secondary" onClick={() => onChange([...rows, blank()])}>
            <Plus className="h-4 w-4" /> Tambah baris
          </Button>
        </div>
      )}
    </div>
  );
}

export function DossierFields({ fields, raw, onChange, disabled }: { fields: Fld[]; raw: RawForm; onChange: (r: RawForm) => void; disabled: boolean }) {
  const set = (code: string, v: Raw) => onChange({ ...raw, [code]: v });
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {fields.map((f) => (
        <div key={f.code} className={f.type === "longtext" || f.type === "rows" ? "md:col-span-2" : ""}>
          {f.type === "rows" ? (
            <div className="flex flex-col gap-1 text-sm">
              <span className="font-semibold text-slate-700">
                {f.label}
                {f.required && <span className="text-rose-600">*</span>}
              </span>
              <Rows f={f} rows={(raw[f.code] as RawRow[]) ?? []} disabled={disabled} onChange={(r) => set(f.code, r)} />
            </div>
          ) : (
            <Field label={`${f.label}${f.required ? " *" : ""}`}>
              <Scalar f={f} value={(raw[f.code] as string | string[]) ?? ""} disabled={disabled} onChange={(v) => set(f.code, v)} />
            </Field>
          )}
        </div>
      ))}
    </div>
  );
}
