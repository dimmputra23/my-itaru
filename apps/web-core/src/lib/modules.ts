import { Activity, CloudUpload, LayoutDashboard, ClipboardCheck, MonitorCog, HeartHandshake, ClipboardList, DatabaseBackup, HeartPulse, type LucideIcon, Network, Pill, Plug, RefreshCw, Route, Scissors, ShieldAlert, ShieldCheck, Smartphone, Users, Utensils, Video } from "lucide-react";

export type ModuleDef = {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  category: string;
  /** Salah satu izin ini membuka modul; kosong = semua staf (server tetap memeriksa tiap aksi). */
  permissions: string[];
};

/** Hanya modul yang backend-nya sudah ada; modul lain ditambahkan bersama endpoint-nya. */
export const MODULES: ModuleDef[] = [
  {
    id: "pendaftaran",
    label: "Pendaftaran & Front-Office",
    path: "/pendaftaran",
    icon: ClipboardList,
    category: "Pelayanan",
    permissions: ["patient.register", "patient.read"],
  },
  {
    id: "rme",
    label: "Rekam Medis Elektronik",
    path: "/rme",
    icon: ClipboardCheck,
    category: "Pelayanan",
    permissions: ["patient.read"],
  },
  {
    id: "telemedicine",
    label: "Telemedicine",
    path: "/telemedicine",
    icon: Video,
    category: "Pelayanan",
    permissions: ["rme.soap.write"],
  },
  {
    id: "portal",
    label: "Portal Pasien",
    path: "/portal",
    icon: Smartphone,
    category: "Pelayanan",
    permissions: ["patient.register", "queue.poli.manage", "patient.read", "triage.write", "nursing.care.write", "crm.manage"],
  },
  {
    id: "farmasi",
    label: "Farmasi & Inventori",
    path: "/farmasi",
    icon: Pill,
    category: "Penunjang",
    permissions: ["pharmacy.rx.review", "pharmacy.label.print", "pharmacy.stock.manage", "pharmacy.narcotic.dispense", "pharmacy.defecta.manage"],
  },
  {
    id: "ok",
    label: "Kamar Operasi (OK)",
    path: "/ok",
    icon: Scissors,
    category: "Penunjang",
    permissions: ["order.ok.create", "ok.schedule.manage", "ok.package.manage"],
  },
  {
    id: "icu",
    label: "Intensive Care (ICU)",
    path: "/icu",
    icon: HeartPulse,
    category: "Unit Khusus",
    permissions: ["icu.admission.manage", "icu.ventilator.write", "vitals.write", "fluid_balance.write"],
  },
  {
    id: "gizi",
    label: "Gizi Klinik",
    path: "/gizi",
    icon: Utensils,
    category: "Unit Khusus",
    permissions: ["nutrition.screening.write", "nutrition.diet_order.write", "nutrition.meal.distribute"],
  },
  {
    id: "rehab",
    label: "Rehabilitasi Medik",
    path: "/rehab",
    icon: Activity,
    category: "Unit Khusus",
    permissions: ["rehab.program.write", "rehab.session.write"],
  },
  {
    id: "cssd",
    label: "CSSD (Sterilisasi)",
    path: "/cssd",
    icon: RefreshCw,
    category: "Unit Khusus",
    permissions: ["cssd.cycle.write", "cssd.distribution.write", "ok.schedule.manage"],
  },
  {
    id: "sdm",
    label: "SDM & Shift",
    path: "/sdm",
    icon: Users,
    category: "Manajemen",
    permissions: [],
  },
  {
    id: "crm",
    label: "CRM & Keluhan",
    path: "/crm",
    icon: HeartHandshake,
    category: "Manajemen",
    permissions: ["crm.manage", "dashboard.executive.read"],
  },
  {
    id: "cabang",
    label: "Multi-Cabang",
    path: "/cabang",
    icon: Network,
    category: "Manajemen",
    permissions: ["admin.branches.manage", "patient.register", "patient.read"],
  },
  {
    id: "keselamatan",
    label: "Keselamatan Pasien",
    path: "/keselamatan",
    icon: ShieldAlert,
    category: "Pelayanan",
    permissions: [],
  },
  {
    id: "pathway",
    label: "Clinical Pathway",
    path: "/pathway",
    icon: Route,
    category: "Pelayanan",
    permissions: ["pathway.template.manage", "rme.cppt.write", "patient.read"],
  },
  {
    id: "command-center",
    label: "Command Center",
    path: "/command-center",
    icon: LayoutDashboard,
    category: "Manajemen",
    permissions: ["command_center.read", "dashboard.executive.read", "admin.branches.manage"],
  },
  {
    id: "monitoring",
    label: "Monitoring Sistem",
    path: "/monitoring",
    icon: MonitorCog,
    category: "Manajemen",
    permissions: ["command_center.read", "admin.settings.manage"],
  },
  {
    id: "backup",
    label: "Pemulihan Bencana",
    path: "/pemulihan",
    icon: DatabaseBackup,
    category: "Manajemen",
    permissions: ["admin.backup.manage"],
  },
  {
    id: "integrasi",
    label: "Integrasi & API",
    path: "/integrasi",
    icon: Plug,
    category: "Manajemen",
    permissions: ["admin.api_keys.manage", "admin.wa.pair"],
  },
  {
    id: "satusehat",
    label: "SATUSEHAT & Integrasi",
    path: "/satusehat",
    icon: CloudUpload,
    category: "Manajemen",
    permissions: ["integration.satusehat.manage"],
  },
  {
    id: "keamanan-akses",
    label: "Keamanan Akses",
    path: "/keamanan-akses",
    icon: ShieldCheck,
    category: "Manajemen",
    permissions: ["admin.users.manage", "audit.read", "rbac.override.manage"],
  },
];
