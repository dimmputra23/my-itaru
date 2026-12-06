import { ClipboardList, Utensils } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { MealPlanView } from "./MealPlan";
import { PatientNutrition } from "./PatientNutrition";

const TITLE = "Gizi Klinik";

export function GiziModule() {
  const tabs = [
    { label: "Menu Diet Harian", icon: Utensils },
    { label: "Skrining & Order Diet", icon: ClipboardList },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Unit Khusus" icon={Utensils} tabs={tabs}>
        {(tab) => (tab === "Skrining & Order Diet" ? <PatientNutrition /> : <MealPlanView />)}
      </ModuleLayout>
    </AppShell>
  );
}
