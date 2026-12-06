import { BadgeCheck, CalendarClock, CalendarDays, ClipboardCheck, IdCard, UserRound, Users } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { useAuth } from "../../lib/auth";
import { Approvals, AttendanceRecap, Credentials } from "./Approvals";
import { Directory } from "./Directory";
import { MyPortal } from "./MyPortal";
import { Rosters } from "./Rosters";
import { DoctorSchedules } from "./Schedules";

const TITLE = "SDM & Shift";

export function HrModule() {
  const { can } = useAuth();
  const tabs = [
    { label: "Portal Saya", icon: UserRound },
    { label: "Data Pegawai", icon: Users },
    { label: "Jadwal Dokter", icon: CalendarClock },
    { label: "Jadwal Shift", icon: CalendarDays },
    ...(can("hr.leave.approve", "hr.shift_swap.approve", "hr.employee.manage") ? [{ label: "Persetujuan", icon: ClipboardCheck }] : []),
    ...(can("hr.leave.approve", "hr.employee.manage") ? [{ label: "Kehadiran", icon: BadgeCheck }] : []),
    ...(can("hr.employee.manage") ? [{ label: "Kredensial", icon: IdCard }] : []),
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={Users} tabs={tabs}>
        {(tab) => {
          switch (tab) {
            case "Data Pegawai":
              return <Directory />;
            case "Jadwal Dokter":
              return <DoctorSchedules />;
            case "Jadwal Shift":
              return <Rosters />;
            case "Persetujuan":
              return <Approvals />;
            case "Kehadiran":
              return <AttendanceRecap />;
            case "Kredensial":
              return <Credentials />;
            default:
              return <MyPortal />;
          }
        }}
      </ModuleLayout>
    </AppShell>
  );
}
