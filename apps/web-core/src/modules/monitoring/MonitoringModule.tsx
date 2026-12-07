import { useCallback, useState } from "react";
import { Activity, MonitorCog } from "lucide-react";
import { Badge, Button, Card, ErrorBanner } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

export const MANAGE = "admin.settings.manage";
export const MONITORING_PERMISSIONS = ["command_center.read", MANAGE];
const TITLE = "Monitoring Sistem";

const HEALTH: Record<string, { label: string; tone: "green" | "amber" | "rose" }> = {
  up: { label: "Normal", tone: "green" },
  degraded: { label: "Menurun", tone: "amber" },
  down: { label: "Mati", tone: "rose" },
};
const BRIDGE: Record<string, { label: string; tone: "green" | "amber" | "rose" }> = {
  online: { label: "Online", tone: "green" },
  error: { label: "Error", tone: "rose" },
  offline: { label: "Offline", tone: "amber" },
};
const KIND: Record<string, string> = {
  printer_thermal: "Printer thermal",
  printer_label: "Printer label",
  barcode_scanner: "Pemindai barcode",
  card_reader: "Pembaca kartu",
  lainnya: "Lainnya",
};
const pct = (r: number) => `${(r * 100).toFixed(1)}%`;

function Overview() {
  const { can } = useAuth();
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/monitoring/overview")), []);
  const { data, error: loadError, reload } = useLoad(load);

  async function probe() {
    const err = await attempt(() => unwrap(api.POST("/api/v1/monitoring/health-metrics/probe")));
    setError(err);
    if (!err) void reload();
  }

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? loadError} />
      <Card
        title="Kesehatan Layanan"
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => void reload()}>
              Muat ulang
            </Button>
            {can(MANAGE) && <Button onClick={() => void probe()}>Cek core-api & database</Button>}
          </div>
        }
      >
        <Table head={["Layanan", "Status", "Latensi", "Keterangan", "Dicek"]} empty={data?.services.length === 0}>
          {data?.services.map((s) => (
            <tr key={s.id} className="border-b border-slate-100">
              <td className="py-2 font-medium">{s.service}</td>
              <td>
                <Badge tone={HEALTH[s.status]?.tone}>{HEALTH[s.status]?.label ?? s.status}</Badge>
              </td>
              <td>{s.latency_ms == null ? "–" : `${s.latency_ms} ms`}</td>
              <td className="font-mono text-xs">{s.detail_code ?? "–"}</td>
              <td>{formatDateTime(s.checked_at)}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Hardware Bridge">
        <p className="mb-2 text-xs text-slate-500">Perangkat tanpa heartbeat lebih dari {data?.stale_after_minutes ?? 5} menit ditandai tidak terpantau.</p>
        <Table head={["Perangkat", "Jenis", "Lokasi", "Status", "Kode error", "Terakhir terlihat"]} empty={data?.bridges.length === 0}>
          {data?.bridges.map((b) => (
            <tr key={b.device_code} className="border-b border-slate-100">
              <td className="py-2 font-mono text-xs">{b.device_code}</td>
              <td>{KIND[b.kind] ?? b.kind}</td>
              <td>{b.location}</td>
              <td className="flex gap-1 py-2">
                <Badge tone={BRIDGE[b.status]?.tone}>{BRIDGE[b.status]?.label ?? b.status}</Badge>
                {b.is_stale && <Badge tone="amber">Tidak terpantau</Badge>}
              </td>
              <td className="font-mono text-xs">{b.error_code ?? "–"}</td>
              <td>{formatDateTime(b.last_seen_at)}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Laju Error 24 Jam">
        <Table head={["Layanan", "Jendela", "Request", "Error", "Laju", "Error terbanyak"]} empty={data?.error_rates.length === 0}>
          {data?.error_rates.map((e) => (
            <tr key={`${e.service}-${e.window_start}`} className="border-b border-slate-100">
              <td className="py-2 font-medium">{e.service}</td>
              <td>
                {formatDateTime(e.window_start)} · {e.window_minutes} mnt
              </td>
              <td>{e.request_count}</td>
              <td>{e.error_count}</td>
              <td>
                <Badge tone={e.error_rate >= 0.05 ? "rose" : e.error_rate >= 0.01 ? "amber" : "green"}>{pct(e.error_rate)}</Badge>
              </td>
              <td className="font-mono text-xs">{e.top_error_code ?? "–"}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

export function MonitoringModule() {
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={MonitorCog} tabs={[{ label: "Ringkasan", icon: Activity }]}>
        {() => <Overview />}
      </ModuleLayout>
    </AppShell>
  );
}
