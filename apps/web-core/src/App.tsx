import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ErrorBanner } from "./components/ui";
import { AuthProvider, useAuth } from "./lib/auth";
import { HrModule } from "./modules/hr/HrModule";
import { CssdModule } from "./modules/cssd/CssdModule";
import { CSSD_PERMISSIONS } from "./modules/cssd/shared";
import { GiziModule } from "./modules/gizi/GiziModule";
import { RehabModule } from "./modules/rehab/RehabModule";
import { REHAB_PERMISSIONS } from "./modules/rehab/shared";
import { TELEMED_PERMISSIONS, TelemedicineModule } from "./modules/telemedicine/TelemedicineModule";
import { PORTAL_PERMISSIONS, PortalModule } from "./modules/portal/PortalModule";
import { BRANCH_PERMISSIONS, BranchesModule } from "./modules/branches/BranchesModule";
import { SafetyModule } from "./modules/safety/SafetyModule";
import { BACKUP_PERMISSIONS, BackupModule } from "./modules/backup/BackupModule";
import { INTEGRATIONS_PERMISSIONS, IntegrationsModule } from "./modules/integrations/IntegrationsModule";
import { SATUSEHAT_PERMISSIONS, SatusehatModule } from "./modules/satusehat/SatusehatModule";
import { ACCESS_PERMISSIONS, AccessModule } from "./modules/access/AccessModule";
import { PATHWAY_PERMISSIONS, PathwayModule } from "./modules/pathway/PathwayModule";
import { MONITORING_PERMISSIONS, MonitoringModule } from "./modules/monitoring/MonitoringModule";
import { COMMAND_CENTER_PERMISSIONS, CommandCenterModule } from "./modules/command-center/CommandCenterModule";
import { CRM_PERMISSIONS, CrmModule } from "./modules/crm/CrmModule";
import { GIZI_PERMISSIONS } from "./modules/gizi/shared";
import { IcuModule } from "./modules/icu/IcuModule";
import { OkModule } from "./modules/ok/OkModule";
import { OK_PERMISSIONS } from "./modules/ok/shared";
import { ICU_PERMISSIONS } from "./modules/icu/shared";
import { PHARMACY_PERMISSIONS, PharmacyModule } from "./modules/pharmacy/PharmacyModule";
import { RegistrationModule } from "./modules/registration/RegistrationModule";
import { PatientDetailPage } from "./modules/registration/PatientDetail";
import { RmeHome } from "./modules/rme/RmeHome";
import { RmePage } from "./modules/rme/RmeModule";
import { PatientPortalPage } from "./modules/patient-portal/PatientPortal";
import { DashboardPage } from "./pages/Dashboard";
import { LoginPage } from "./pages/Login";

function RequireAuth({ permissions, children }: { permissions?: string[]; children: ReactNode }) {
  const { state, can } = useAuth();
  if (state.status === "loading") return <p className="p-6 text-sm text-slate-500">Memuat sesi…</p>;
  if (state.status === "unavailable")
    return (
      <div className="p-6">
        <ErrorBanner error={state.error} />
      </div>
    );
  if (state.status === "anonymous") return <Navigate to="/login" replace />;
  if (permissions && !can(...permissions))
    return <p className="p-6 text-sm text-rose-700">Anda tidak memiliki izin untuk modul ini.</p>;
  return <>{children}</>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      {/* Portal pasien: sesi pasien sendiri (ADR-0036/0040), bukan RequireAuth staf. */}
      <Route path="/portal-pasien" element={<PatientPortalPage />} />
      <Route path="/dashboard" element={<RequireAuth><DashboardPage /></RequireAuth>} />
      <Route
        path="/pendaftaran"
        element={<RequireAuth permissions={["patient.register", "patient.read"]}><RegistrationModule /></RequireAuth>}
      />
      <Route
        path="/pasien/:id"
        element={<RequireAuth permissions={["patient.register", "patient.read"]}><PatientDetailPage /></RequireAuth>}
      />
      <Route path="/rme" element={<RequireAuth permissions={["patient.read"]}><RmeHome /></RequireAuth>} />
      <Route path="/rme/:encounterId" element={<RequireAuth permissions={["patient.read"]}><RmePage /></RequireAuth>} />
      <Route path="/sdm" element={<RequireAuth><HrModule /></RequireAuth>} />
      <Route path="/ok" element={<RequireAuth permissions={[...OK_PERMISSIONS, "patient.read"]}><OkModule /></RequireAuth>} />
      <Route path="/gizi" element={<RequireAuth permissions={GIZI_PERMISSIONS}><GiziModule /></RequireAuth>} />
      <Route path="/portal" element={<RequireAuth permissions={PORTAL_PERMISSIONS}><PortalModule /></RequireAuth>} />
      <Route path="/telemedicine" element={<RequireAuth permissions={TELEMED_PERMISSIONS}><TelemedicineModule /></RequireAuth>} />
      <Route path="/cabang" element={<RequireAuth permissions={BRANCH_PERMISSIONS}><BranchesModule /></RequireAuth>} />
      <Route path="/keselamatan" element={<RequireAuth><SafetyModule /></RequireAuth>} />
      <Route path="/monitoring" element={<RequireAuth permissions={MONITORING_PERMISSIONS}><MonitoringModule /></RequireAuth>} />
      <Route path="/command-center" element={<RequireAuth permissions={COMMAND_CENTER_PERMISSIONS}><CommandCenterModule /></RequireAuth>} />
      <Route path="/pathway" element={<RequireAuth permissions={PATHWAY_PERMISSIONS}><PathwayModule /></RequireAuth>} />
      <Route path="/pemulihan" element={<RequireAuth permissions={BACKUP_PERMISSIONS}><BackupModule /></RequireAuth>} />
      <Route path="/integrasi" element={<RequireAuth permissions={INTEGRATIONS_PERMISSIONS}><IntegrationsModule /></RequireAuth>} />
      <Route path="/satusehat" element={<RequireAuth permissions={SATUSEHAT_PERMISSIONS}><SatusehatModule /></RequireAuth>} />
      <Route path="/keamanan-akses" element={<RequireAuth permissions={ACCESS_PERMISSIONS}><AccessModule /></RequireAuth>} />
      <Route path="/crm" element={<RequireAuth permissions={CRM_PERMISSIONS}><CrmModule /></RequireAuth>} />
      <Route path="/rehab" element={<RequireAuth permissions={REHAB_PERMISSIONS}><RehabModule /></RequireAuth>} />
      <Route path="/cssd" element={<RequireAuth permissions={CSSD_PERMISSIONS}><CssdModule /></RequireAuth>} />
      <Route path="/icu" element={<RequireAuth permissions={ICU_PERMISSIONS}><IcuModule /></RequireAuth>} />
      <Route path="/farmasi" element={<RequireAuth permissions={PHARMACY_PERMISSIONS}><PharmacyModule /></RequireAuth>} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
