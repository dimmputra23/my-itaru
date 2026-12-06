import type { Schemas } from "@myitaru/api-client";
import { useEffect, useState } from "react";
import { ErrorBanner, Input } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";

type Code = Schemas["CodeView"];

/** Cari kode di master resmi (ICD-10 / ICD-9-CM). Master kosong = hasil kosong, bukan daftar contoh. */
export function CodeSearch({ kind, onPick }: { kind: "icd10" | "icd9cm"; onPick: (c: Code) => void }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Code[]>([]);
  const [error, setError] = useState<ApiFailure | null>(null);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) {
      setResults([]);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      const path = kind === "icd10" ? "/api/v1/icd10" : "/api/v1/icd9cm";
      unwrap(api.GET(path, { params: { query: { q: term } } }))
        .then((r) => !cancelled && (setResults(r.codes ?? []), setError(null)))
        .catch((e: ApiFailure) => !cancelled && setError(e));
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [q, kind]);

  return (
    <div className="flex flex-col gap-2">
      <Input
        aria-label={kind === "icd10" ? "Cari ICD-10" : "Cari ICD-9-CM"}
        placeholder="Ketik kode atau nama (min. 2 huruf)"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <ErrorBanner error={error} />
      {q.trim().length >= 2 && results.length === 0 && !error && (
        <p className="text-xs text-slate-500">Tidak ada kode cocok di master (pastikan master sudah diimpor).</p>
      )}
      <ul className="max-h-56 overflow-y-auto rounded-xl border border-slate-100">
        {results.map((c) => (
          <li key={c.code}>
            <button
              type="button"
              onClick={() => {
                onPick(c);
                setQ("");
              }}
              className="w-full px-3 py-1.5 text-left text-sm hover:bg-slate-50"
            >
              <span className="font-mono font-bold">{c.code}</span> — {c.display}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
