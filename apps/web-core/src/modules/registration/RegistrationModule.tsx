import { ClipboardList, Search, UserPlus } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { useAuth } from "../../lib/auth";
import { NewPatient } from "./NewPatient";
import { SearchPatient } from "./SearchPatient";

export function RegistrationModule() {
  const { can } = useAuth();
  const tabs = [{ label: "Cari Pasien", icon: Search }, ...(can("patient.register") ? [{ label: "Pasien Baru", icon: UserPlus }] : [])];
  return (
    <AppShell crumbs={[{ label: "Pendaftaran & Front-Office" }]}>
      <ModuleLayout title="Pendaftaran & Front-Office" category="Pelayanan" icon={ClipboardList} tabs={tabs}>
        {(tab) => (tab === "Pasien Baru" ? <NewPatient /> : <SearchPatient />)}
      </ModuleLayout>
    </AppShell>
  );
}
