import { HeartPulse, History } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { Census } from "./Census";

const TITLE = "Intensive Care (ICU)";

export function IcuModule() {
  const tabs = [
    { label: "Sensus ICU", icon: HeartPulse },
    { label: "Riwayat", icon: History },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Unit Khusus" icon={HeartPulse} tabs={tabs}>
        {(tab) => (tab === "Riwayat" ? <Census key="d" status="discharged" /> : <Census key="a" status="active" />)}
      </ModuleLayout>
    </AppShell>
  );
}
