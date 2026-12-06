/** Bentuk katalog `GET /api/v1/dossier-forms` (asdict dari core_api.dossier_forms) + konversi isian. */

export type FieldType =
  | "text" | "longtext" | "bool" | "int" | "decimal" | "date" | "datetime" | "time" | "choice" | "multichoice" | "rows";
export type Opt = { code: string; label: string; points: number | null };
export type Fld = {
  code: string;
  label: string;
  type: FieldType;
  required: boolean;
  min: number | null;
  max: number | null;
  options: Opt[];
  columns: Fld[];
  max_rows: number;
};
export type FormDef = {
  code: string;
  title: string;
  version: number;
  write: string[];
  fields: Fld[];
  score: { unit: string; bands: { min: number; code: string; label: string }[] } | null;
};

/** Nilai mentah input: string untuk skalar, string[] untuk multichoice, baris untuk rows. */
export type Raw = string | string[] | RawRow[];
export type RawRow = Record<string, string | string[]>;
export type RawForm = Record<string, Raw>;

const pad = (n: number) => String(n).padStart(2, "0");

/** ISO berzona → nilai `datetime-local` di zona perangkat. */
export function isoToLocal(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function scalarFromData(f: Fld, v: unknown): string | string[] {
  if (v === undefined || v === null) return f.type === "multichoice" ? [] : "";
  if (f.type === "multichoice") return Array.isArray(v) ? v.map(String) : [];
  if (f.type === "bool") return v ? "true" : "false";
  if (f.type === "datetime") return isoToLocal(String(v));
  return String(v);
}

export function fromData(fields: Fld[], data: Record<string, unknown>): RawForm {
  const raw: RawForm = {};
  for (const f of fields) {
    const v = data[f.code];
    if (f.type === "rows") {
      raw[f.code] = Array.isArray(v)
        ? v.map((r) => Object.fromEntries(f.columns.map((c) => [c.code, scalarFromData(c, (r as Record<string, unknown>)[c.code])])))
        : [];
    } else {
      raw[f.code] = scalarFromData(f, v);
    }
  }
  return raw;
}

/** Kembalikan nilai untuk payload, atau undefined bila kosong. Angka tidak valid dikirim apa adanya agar server menolak dengan kode field. */
function scalarToData(f: Fld, v: string | string[] | undefined): unknown {
  if (f.type === "multichoice") return Array.isArray(v) && v.length ? v : undefined;
  const s = typeof v === "string" ? v.trim() : "";
  if (!s) return undefined;
  switch (f.type) {
    case "bool":
      return s === "true";
    case "int":
    case "decimal": {
      const n = Number(s);
      return Number.isFinite(n) ? n : s;
    }
    case "datetime": {
      const d = new Date(s);
      return Number.isNaN(d.getTime()) ? s : d.toISOString();
    }
    default:
      return s;
  }
}

export function toData(fields: Fld[], raw: RawForm): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    if (f.type === "rows") {
      const rows = (raw[f.code] as RawRow[] | undefined) ?? [];
      const clean = rows
        .map((r) => {
          const row: Record<string, unknown> = {};
          for (const c of f.columns) {
            const v = scalarToData(c, r[c.code]);
            if (v !== undefined) row[c.code] = v;
          }
          return row;
        })
        .filter((r) => Object.keys(r).length > 0);
      if (clean.length) out[f.code] = clean;
    } else {
      const v = scalarToData(f, raw[f.code] as string | string[] | undefined);
      if (v !== undefined) out[f.code] = v;
    }
  }
  return out;
}
