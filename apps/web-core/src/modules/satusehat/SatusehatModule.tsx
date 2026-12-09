import { useCallback, useState } from "react";
import { Activity, CloudUpload, ListRestart } from "lucide-react";
import { Badge, Button, Card, ErrorBanner, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { attempt, useLoad } from "../../lib/useLoad";
import { Table } from "../hr/shared";

export const SATUSEHAT_PERMISSIONS = ["integration.satusehat.manage"];
const TITLE = "SATUSEHAT & Integrasi";

type QueueStatus = "pending" | "sent" | "dead";
const QUEUE: Record<string, { label: string; tone: "green" | "amber" | "rose" }> = {
  pending: { label: "Menunggu", tone: "amber" },
  sent: { label: "Terkirim", tone: "green" },
  dead: { label: "Gagal permanen", tone: "rose" },
};
const INTEGRATION: Record<string, string> = { satusehat: "SATUSEHAT", bpjs_vclaim: "BPJS VClaim", ai: "AI (Ollama/Claude)" };
const Configured = ({ on }: { on: boolean }) => <Badge tone={on ? "green" : "slate"}>{on ? "Terkonfigurasi" : "Belum dikonfigurasi"}</Badge>;

function Status() {
  const load = useCallback(async () => Promise.all([unwrap(api.GET("/api/v1/satusehat/status")), unwrap(api.GET("/api/v1/integrations/status"))]), []);
  const { data, error } = useLoad(load);
  const [ss, integrations] = data ?? [];
  const queue = (ss?.queue ?? {}) as Record<string, number>;
  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error} />
      {ss && (
        <Card title="SATUSEHAT">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Configured on={ss.configured} />
            <span>
              Lingkungan: <b>{ss.env}</b>
            </span>
          </div>
          {ss.waiting_credentials && <p className="mt-2 text-sm text-amber-700">Ada antrean menunggu kredensial. Isi kredensial SATUSEHAT di env server; antrean dikirim otomatis setelahnya.</p>}
          <div className="mt-3 flex flex-wrap gap-4 text-sm">
            {Object.entries(QUEUE).map(([k, v]) => (
              <div key={k}>
                <Badge tone={v.tone}>{v.label}</Badge> <b>{queue[k] ?? 0}</b>
              </div>
            ))}
          </div>
        </Card>
      )}
      {integrations && (
        <Card title="Status Integrasi">
          <Table head={["Integrasi", "Status"]}>
            {Object.entries(integrations).map(([k, v]) => (
              <tr key={k} className="border-b border-slate-100">
                <td className="px-2 py-2">{INTEGRATION[k] ?? k}</td>
                <td className="px-2">
                  <Configured on={v.configured === true} />
                </td>
              </tr>
            ))}
          </Table>
          <p className="mt-2 text-xs text-slate-500">Hanya status konfigurasi; nilai kredensial tidak pernah ditampilkan.</p>
        </Card>
      )}
    </div>
  );
}

function Queue() {
  const [status, setStatus] = useState<QueueStatus | "">("dead");
  const [error, setError] = useState<ApiFailure | null>(null);
  const load = useCallback(async () => unwrap(api.GET("/api/v1/satusehat/queue", { params: { query: { status: status || undefined } } })), [status]);
  const { data, error: loadError, reload } = useLoad(load);
  const items = data?.items;
  const retry = async (id: string) => {
    const err = await attempt(() => unwrap(api.POST("/api/v1/satusehat/queue/{queue_id}/retry", { params: { path: { queue_id: id } } })));
    setError(err);
    if (!err) void reload();
  };
  return (
    <Card
      title="Antrean Kirim"
      actions={
        <Select aria-label="Filter status antrean" value={status} onChange={(e) => setStatus(e.target.value as QueueStatus | "")}>
          <option value="">Semua</option>
          {Object.entries(QUEUE).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </Select>
      }
    >
      <ErrorBanner error={error ?? loadError} />
      <Table head={["Resource", "Status", "Percobaan", "Berikutnya", "Terkirim", "Error terakhir", ""]} empty={items?.length === 0}>
        {items?.map((q) => (
          <tr key={q.id} className="border-b border-slate-100">
            <td className="px-2 py-2">{q.resource_type}</td>
            <td className="px-2">
              <Badge tone={QUEUE[q.status]?.tone}>{QUEUE[q.status]?.label ?? q.status}</Badge>
            </td>
            <td className="px-2">{q.attempts}</td>
            <td className="px-2">{q.status === "sent" ? "–" : formatDateTime(q.next_attempt_at)}</td>
            <td className="px-2">{q.sent_at ? formatDateTime(q.sent_at) : "–"}</td>
            <td className="px-2 font-mono text-xs">{q.last_error_code ?? "–"}</td>
            <td className="px-2">
              {q.status === "dead" && (
                <Button variant="secondary" onClick={() => void retry(q.id)}>
                  Kirim ulang
                </Button>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

export function SatusehatModule() {
  const tabs = [
    { label: "Status", icon: Activity },
    { label: "Antrean", icon: ListRestart },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={CloudUpload} tabs={tabs}>
        {(tab) => (tab === "Antrean" ? <Queue /> : <Status />)}
      </ModuleLayout>
    </AppShell>
  );
}
