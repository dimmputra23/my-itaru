import { Boxes, RefreshCw, Truck } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { Cycles } from "./Cycles";
import { Distributions } from "./Distributions";
import { Sets } from "./Sets";

const TITLE = "CSSD (Sterilisasi)";

export function CssdModule() {
  const tabs = [
    { label: "Siklus Sterilisasi", icon: RefreshCw },
    { label: "Distribusi", icon: Truck },
    { label: "Master Set", icon: Boxes },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Unit Khusus" icon={RefreshCw} tabs={tabs}>
        {(tab) => (tab === "Distribusi" ? <Distributions /> : tab === "Master Set" ? <Sets /> : <Cycles />)}
      </ModuleLayout>
    </AppShell>
  );
}
