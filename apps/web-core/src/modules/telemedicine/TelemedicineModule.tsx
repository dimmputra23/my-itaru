import { CalendarPlus, Video } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { NewSession } from "./NewSession";
import { Sessions } from "./Sessions";

export const SOAP = "rme.soap.write";
export const RX = "rx.write";
export const TELEMED_PERMISSIONS = [SOAP, RX, "patient.read"];
export const STATUS: Record<string, string> = { scheduled: "Terjadwal", in_progress: "Berlangsung", completed: "Selesai", cancelled: "Dibatalkan" };
export const STATUS_TONE: Record<string, "amber" | "green" | "blue" | "slate"> = { scheduled: "amber", in_progress: "green", completed: "blue", cancelled: "slate" };

const TITLE = "Telemedicine";

export function TelemedicineModule() {
  const tabs = [
    { label: "Sesi Telekonsultasi", icon: Video },
    { label: "Jadwalkan Sesi", icon: CalendarPlus },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Pelayanan" icon={Video} tabs={tabs}>
        {(tab) => (tab === "Jadwalkan Sesi" ? <NewSession /> : <Sessions />)}
      </ModuleLayout>
    </AppShell>
  );
}
