import type { Schemas } from "@myitaru/api-client";
import { Search } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, ErrorBanner, Input, Select } from "../../components/ui";
import { ApiFailure, api, unwrap } from "../../lib/api";
import { SEX, formatDate } from "../../lib/format";

type Patient = Schemas["PatientView"];

export function SearchPatient() {
  const [by, setBy] = useState<"mrn" | "nik">("mrn");
  const [value, setValue] = useState("");
  const [results, setResults] = useState<Patient[] | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const [busy, setBusy] = useState(false);
  const digits = value.replace(/\D/g, "");
  const valid = by === "mrn" ? digits.length === 8 : digits.length === 16;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = by === "mrn" ? { mrn: digits } : { nik: digits };
      const res = await unwrap(api.POST("/api/v1/patients/search", { body }));
      setResults(res.patients ?? []);
    } catch (err) {
      setResults(null);
      setError(err as ApiFailure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Cari Pasien">
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <Select aria-label="Cari berdasarkan" value={by} onChange={(e) => setBy(e.target.value as "mrn" | "nik")}>
          <option value="mrn">No. RM (8 digit)</option>
          <option value="nik">NIK (16 digit)</option>
        </Select>
        <Input
          aria-label={by === "mrn" ? "No. RM" : "NIK"}
          inputMode="numeric"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="min-w-56 flex-1"
        />
        <Button type="submit" disabled={!valid || busy}>
          <Search className="h-4 w-4" /> Cari
        </Button>
      </form>
      <div className="mt-3">
        <ErrorBanner error={error} />
      </div>
      {results && results.length === 0 && <p className="mt-3 text-sm text-slate-600">Pasien tidak ditemukan.</p>}
      {results && results.length > 0 && (
        <ul className="mt-3 divide-y divide-slate-100">
          {results.map((p) => (
            <li key={p.id}>
              <Link to={`/pasien/${p.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-2 py-2.5 hover:bg-slate-50">
                <span>
                  <span className="font-mono text-sm font-bold">{p.mrn}</span> · <span className="font-semibold">{p.full_name}</span>
                  <span className="block text-xs text-slate-500">
                    {SEX[p.sex] ?? p.sex} · Lahir {formatDate(p.birth_date)} · NIK {p.nik_masked ?? "—"}
                  </span>
                </span>
                {!p.is_active && <Badge tone="rose">Nonaktif</Badge>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
