import { Activity, ClipboardList } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { NewProgram } from "./NewProgram";
import { Programs } from "./Programs";

const TITLE = "Rehabilitasi Medik";

export function RehabModule() {
  const tabs = [
    { label: "Program & Sesi Terapi", icon: Activity },
    { label: "Program Baru", icon: ClipboardList },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Unit Khusus" icon={Activity} tabs={tabs}>
        {(tab) => (tab === "Program Baru" ? <NewProgram /> : <Programs />)}
      </ModuleLayout>
    </AppShell>
  );
}
