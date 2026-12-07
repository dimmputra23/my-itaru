import { useCallback, useState } from "react";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";
import { DISTRIBUTE, fmt } from "./shared";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Serahkan kemasan steril (belum kedaluwarsa) ke unit/kamar operasi, lalu catat pengembalian. */
export function Distributions() {
  const { can } = useAuth();
  const [form, setForm] = useState({ cycleId: "", unit: "", booking: "" });
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => {
    const [ready, open] = await Promise.all([
      unwrap(api.GET("/api/v1/cssd/cycles", { params: { query: { status: "sterile" } } })),
      unwrap(api.GET("/api/v1/cssd/distributions", { params: { query: { open_only: true } } })),
    ]);
    return { ready: ready.filter((c) => !c.is_expired), open };
  }, []);
  const { data, error: loadError, reload } = useLoad(load);

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    const err = await attempt(fn);
    setError(err);
    if (!err) {
      after?.();
      void reload();
    }
  }

  const booking = form.booking.trim();
  const valid = form.cycleId && (form.unit.trim() || UUID.test(booking)) && (!booking || UUID.test(booking));

  return (
    <div className="flex flex-col gap-4">
      {can(DISTRIBUTE) && (
        <Card title="Distribusi Kemasan Steril">
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Kemasan steril">
              <Select aria-label="Kemasan steril" value={form.cycleId} onChange={(e) => setForm({ ...form, cycleId: e.target.value })}>
                <option value="">Pilih kemasan…</option>
                {data?.ready.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.set_code} · {c.set_name} (s.d. {fmt(c.expires_at)})
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Unit tujuan" hint="kosong = kamar booking OK">
              <Input aria-label="Unit tujuan" value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} />
            </Field>
            <Field label="ID booking OK (opsional)">
              <Input aria-label="ID booking OK" value={form.booking} onChange={(e) => setForm({ ...form, booking: e.target.value })} />
            </Field>
            <Button
              disabled={!valid}
              onClick={() =>
                void act(
                  () =>
                    unwrap(
                      api.POST("/api/v1/cssd/distributions", {
                        body: { cycle_id: form.cycleId, destination_unit: form.unit.trim() || null, surgery_booking_id: booking || null },
                      }),
                    ),
                  () => setForm({ cycleId: "", unit: "", booking: "" }),
                )
              }
            >
              Distribusikan
            </Button>
          </div>
        </Card>
      )}
      <Card title="Set di Unit (belum kembali)">
        <ErrorBanner error={loadError ?? error} />
        <Table head={["Set", "Unit", "Jadwal operasi", "Diserahkan", "Aksi"]} empty={data?.open.length === 0}>
          {data?.open.map((d) => (
            <tr key={d.id}>
              <td className="px-2 py-2">
                <span className="font-mono">{d.set_code}</span>
                <span className="block text-xs text-slate-500">{d.set_name}</span>
              </td>
              <td className="px-2 py-2">{d.destination_unit}</td>
              <td className="px-2 py-2">{fmt(d.booking_scheduled_start)}</td>
              <td className="px-2 py-2">
                {fmt(d.distributed_at)}
                <span className="block text-xs text-slate-500">{d.distributed_by_name}</span>
              </td>
              <td className="px-2 py-2">
                {can(DISTRIBUTE) && (
                  <Button
                    variant="secondary"
                    onClick={() =>
                      void act(() => unwrap(api.POST("/api/v1/cssd/distributions/{distribution_id}/return", { params: { path: { distribution_id: d.id } }, body: {} })))
                    }
                  >
                    Terima kembali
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
