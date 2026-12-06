import { ClipboardCheck, ClipboardList, type LucideIcon, Users } from "lucide-react";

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
    id: "sdm",
    label: "SDM & Shift",
    path: "/sdm",
    icon: Users,
    category: "Manajemen",
    permissions: [],
  },
];
