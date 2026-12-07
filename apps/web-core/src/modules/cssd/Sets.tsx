import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { CATEGORY, CYCLE, STATUS, STATUS_TONE, options } from "./shared";

type Category = "bedah_umum" | "obsgyn" | "ortopedi" | "mata" | "tht" | "gigi" | "linen" | "lainnya";

/** Master set instrumen bedah (satu kode = satu set fisik). */
export function Sets() {
  const { can } = useAuth();
  const [form, setForm] = useState({ code: "", name: "", category: "bedah_umum", count: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/cssd/sets", { params: { query: { include_inactive: true } } })), []);
  const { data, error: loadError, reload } = useLoad(load);

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    const err = await attempt(fn);
    setError(err);
    if (!err) {
      after?.();
      void reload();
    }
  }

  const create = () =>
    act(
      () =>
        unwrap(
          api.POST("/api/v1/cssd/sets", {
            body: { code: form.code.trim().toUpperCase(), name: form.name.trim(), category: form.category as Category, instrument_count: Number(form.count) },
          }),
        ),
      () => setForm({ code: "", name: "", category: form.category, count: "" }),
    );

  return (
    <div className="flex flex-col gap-4">
      {can(CYCLE) && (
        <Card title="Tambah Set Instrumen">
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Kode set" hint="Huruf besar/angka/-, mis. LAP-01">
              <Input aria-label="Kode set" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
            </Field>
            <Field label="Nama set">
              <Input aria-label="Nama set" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <Field label="Kategori">
              <Select aria-label="Kategori" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                {options(CATEGORY)}
              </Select>
            </Field>
            <Field label="Jumlah instrumen">
              <Input aria-label="Jumlah instrumen" type="number" min={1} max={500} value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} />
            </Field>
            <Button disabled={!form.code.trim() || !form.name.trim() || !form.count} onClick={() => void create()}>
              Simpan set
            </Button>
          </div>
        </Card>
      )}
      <Card title="Daftar Set">
        <ErrorBanner error={loadError ?? error} />
        <Table head={["Kode", "Nama", "Kategori", "Instrumen", "Posisi", "Status", ""]} empty={data?.length === 0}>
          {data?.map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-2 font-mono">{s.code}</td>
              <td className="px-2 py-2">{s.name}</td>
              <td className="px-2 py-2">{CATEGORY[s.category] ?? s.category}</td>
              <td className="px-2 py-2">{s.instrument_count}</td>
              <td className="px-2 py-2">{s.current_status ? <Badge tone={STATUS_TONE[s.current_status]}>{STATUS[s.current_status]}</Badge> : "Siap dikemas"}</td>
              <td className="px-2 py-2">{s.is_active ? <Badge tone="green">Aktif</Badge> : <Badge>Nonaktif</Badge>}</td>
              <td className="px-2 py-2">
                {can(CYCLE) && (
                  <Button
                    variant="secondary"
                    onClick={() => void act(() => unwrap(api.PATCH("/api/v1/cssd/sets/{set_id}", { params: { path: { set_id: s.id } }, body: { is_active: !s.is_active } })))}
                  >
                    {s.is_active ? "Nonaktifkan" : "Aktifkan"}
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
