import { useCallback } from "react";
import { LayoutDashboard } from "lucide-react";
import { Badge, Button, Card, ErrorBanner } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { api, unwrap } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

export const COMMAND_CENTER_PERMISSIONS = ["command_center.read", "dashboard.executive.read", "admin.branches.manage"];
const TITLE = "Command Center";

function Overview() {
  const load = useCallback(async () => unwrap(api.GET("/api/v1/command-center/overview")), []);
  const { data, error, reload } = useLoad(load);
  const t = data?.totals ?? {};
  const tiles: [string, number | undefined][] = [
    ["Kunjungan hari ini", t.visits_today],
    ["Pasien aktif", t.active_encounters],
    ["Rawat inap", t.inpatients],
    ["Transfer menunggu", t.transfers_in_pending],
    [`Batch ED ≤ ${data?.expiry_days ?? 30} hari`, t.expiring_batches],
  ];

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {tiles.map(([label, value]) => (
          <Card key={label} title={label}>
            <p className="text-2xl font-semibold tabular-nums">{value ?? "–"}</p>
          </Card>
        ))}
      </div>
      <Card
        title="Per Cabang"
        actions={
          <Button variant="secondary" onClick={() => void reload()}>
            Muat ulang
          </Button>
        }
      >
        <p className="mb-2 text-xs text-slate-500">
          Hanya hitungan, tanpa data pasien. &quot;Hari ini&quot; mengikuti zona waktu cabang.{data && ` Diperbarui ${formatDateTime(data.generated_at)}.`}
        </p>
        <Table
          head={["Cabang", "Hari ini", "Rajal", "IGD", "Ranap baru", "Aktif", "Rawat inap", "Transfer masuk", "Transfer keluar", "Batch hampir ED"]}
          empty={data?.branches.length === 0}
        >
          {data?.branches.map((b) => (
            <tr key={b.branch_id ?? "none"} className="border-b border-slate-100">
              <td className="py-2 font-medium">
                {b.code && <span className="mr-1 font-mono text-xs">{b.code}</span>}
                {b.name} {b.is_main && <Badge tone="green">Induk</Badge>}
              </td>
              <td>{b.visits_today}</td>
              <td>{b.amb_today}</td>
              <td>{b.emer_today}</td>
              <td>{b.imp_today}</td>
              <td>{b.active_encounters}</td>
              <td>{b.inpatients}</td>
              <td>{b.transfers_in_pending}</td>
              <td>{b.transfers_out_pending}</td>
              <td>{b.expiring_batches > 0 ? <Badge tone="amber">{b.expiring_batches}</Badge> : 0}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

export function CommandCenterModule() {
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={LayoutDashboard} tabs={[{ label: "Ringkasan", icon: LayoutDashboard }]}>
        {() => <Overview />}
      </ModuleLayout>
    </AppShell>
  );
}
