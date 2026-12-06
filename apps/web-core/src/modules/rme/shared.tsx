import { Badge, Field } from "../../components/ui";

export const TEXTAREA =
  "min-h-20 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm focus:border-navy focus:outline-none focus:ring-2 focus:ring-gold/40";

export function TextArea({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Field label={label}>
      <textarea className={TEXTAREA} value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

/** Satu baris S/O/A/P (+ instruksi) hanya bila terisi. */
export function NoteBody({ parts }: { parts: [string, string | null | undefined][] }) {
  return (
    <dl className="grid gap-1 text-sm">
      {parts
        .filter(([, v]) => v)
        .map(([k, v]) => (
          <div key={k} className="grid grid-cols-[2rem_1fr] gap-2">
            <dt className="font-bold text-navy">{k}</dt>
            <dd className="whitespace-pre-wrap">{v}</dd>
          </div>
        ))}
    </dl>
  );
}

export function LockBadge({ locked, addendum }: { locked: boolean; addendum?: boolean }) {
  if (addendum) return <Badge tone="blue">Addendum</Badge>;
  return locked ? <Badge tone="green">Terkunci</Badge> : <Badge tone="amber">Draf</Badge>;
}

export const notInProgress = (status: string) =>
  status !== "in-progress" ? "Catatan baru hanya bisa ditulis saat kunjungan berstatus Sedang diperiksa." : null;
