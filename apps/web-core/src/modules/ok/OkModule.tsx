import { CalendarClock, Package, Scissors } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { Packages } from "./Packages";
import { Schedule } from "./Schedule";

const TITLE = "Kamar Operasi (OK)";

export function OkModule() {
  const tabs = [
    { label: "Jadwal OK", icon: CalendarClock },
    { label: "Paket Operasi", icon: Package },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Penunjang" icon={Scissors} tabs={tabs}>
        {(tab) => (tab === "Paket Operasi" ? <Packages /> : <Schedule />)}
      </ModuleLayout>
    </AppShell>
  );
}
