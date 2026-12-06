import { type FormEvent, useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { ItemPicker, PACKAGE } from "./shared";

type Line = { item_id: string; name: string; uom: string; quantity: string };

/** Paket tindakan operasi: estimasi durasi + BMHP bawaan (acuan isian, bukan tarif). */
export function Packages() {
  const { can } = useAuth();
  const manage = can(PACKAGE);
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/ok/packages", { params: { query: { include_inactive: manage } } }))).items ?? [],
    [manage],
  );
  const { data, error, reload } = useLoad(load);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);
  const toggle = async (id: string, active: boolean) => {
    const err = await attempt(() => unwrap(api.PATCH("/api/v1/ok/packages/{package_id}", { params: { path: { package_id: id } }, body: { is_active: active } })));
    setActionError(err);
    if (!err) await reload();
  };
  return (
    <div className="flex flex-col gap-4">
      {manage && <PackageForm onDone={() => void reload()} />}
      <Card title="Paket Operasi">
        <ErrorBanner error={error ?? actionError} />
        <Table head={["Kode", "Nama", "ICD-9-CM", "Durasi", "BMHP bawaan", "Status", ""]} empty={data?.length === 0}>
          {data?.map((p) => (
            <tr key={p.id}>
              <td className="px-2 py-2 font-semibold">{p.code}</td>
              <td className="px-2 py-2">{p.name}</td>
              <td className="px-2 py-2">{p.icd9_code ?? "-"}</td>
              <td className="px-2 py-2">{p.est_duration_min} mnt</td>
              <td className="px-2 py-2 text-xs">{p.default_items.map((i) => `${i.name} × ${i.quantity}`).join(", ") || "-"}</td>
              <td className="px-2 py-2">{p.is_active ? <Badge tone="green">Aktif</Badge> : <Badge tone="slate">Nonaktif</Badge>}</td>
              <td className="px-2 py-2">
                {manage && (
                  <Button variant="secondary" onClick={() => void toggle(p.id, !p.is_active)}>
                    {p.is_active ? "Nonaktifkan" : "Aktifkan"}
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

function PackageForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ code: "", name: "", icd9_code: "", est_duration_min: "60" });
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      code: f.code.trim(),
      name: f.name.trim(),
      icd9_code: f.icd9_code.trim() || null,
      est_duration_min: Number(f.est_duration_min),
      default_items: lines.map((l) => ({ item_id: l.item_id, quantity: Number(l.quantity) })),
    };
    const err = await attempt(() => unwrap(api.POST("/api/v1/ok/packages", { body })));
    setError(err);
    if (!err) {
      setF({ code: "", name: "", icd9_code: "", est_duration_min: "60" });
      setLines([]);
      onDone();
    }
  }

  return (
    <Card title="Paket Baru">
      <ErrorBanner error={error} />
      <form onSubmit={submit} className="flex flex-col gap-3">
        <div className="grid gap-3 md:grid-cols-4">
          <Field label="Kode">
            <Input aria-label="Kode paket" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} required />
          </Field>
          <Field label="Nama">
            <Input aria-label="Nama paket" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
          </Field>
          <Field label="ICD-9-CM (opsional)">
            <Input aria-label="ICD-9-CM paket" value={f.icd9_code} onChange={(e) => setF({ ...f, icd9_code: e.target.value })} />
          </Field>
          <Field label="Estimasi durasi (menit)">
            <Input aria-label="Estimasi durasi" inputMode="numeric" value={f.est_duration_min} onChange={(e) => setF({ ...f, est_duration_min: e.target.value })} required />
          </Field>
        </div>
        {lines.map((l, i) => (
          <div key={l.item_id} className="flex items-center gap-2 text-sm">
            <span className="w-64">{l.name}</span>
            <Input
              aria-label={`Jumlah ${l.name}`}
              className="w-24"
              inputMode="numeric"
              value={l.quantity}
              onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))}
            />
            <span className="text-slate-500">{l.uom}</span>
            <Button type="button" variant="secondary" onClick={() => setLines(lines.filter((_, j) => j !== i))}>
              Hapus
            </Button>
          </div>
        ))}
        <ItemPicker
          label="Tambah BMHP bawaan"
          onPick={(it) => !lines.some((l) => l.item_id === it.id) && setLines([...lines, { item_id: it.id, name: it.name, uom: it.uom, quantity: "1" }])}
        />
        <div>
          <Button type="submit" disabled={!f.code.trim() || !f.name.trim()}>
            Simpan paket
          </Button>
        </div>
      </form>
    </Card>
  );
}
