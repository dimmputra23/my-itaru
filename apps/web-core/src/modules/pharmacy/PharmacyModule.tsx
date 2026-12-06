import { AlarmClock, BookOpen, ClipboardList, FileWarning, History, Pill, ShoppingCart, Warehouse } from "lucide-react";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { useAuth } from "../../lib/auth";
import { Catalog } from "./Catalog";
import { Queue } from "./Queue";
import { ControlledReport, Defecta } from "./Reports";
import { Expiring, Stock, StockCards } from "./Stock";

const TITLE = "Farmasi & Inventori";
export const PHARMACY_PERMISSIONS = ["pharmacy.rx.review", "pharmacy.label.print", "pharmacy.stock.manage", "pharmacy.narcotic.dispense", "pharmacy.defecta.manage"];

export function PharmacyModule() {
  const { can } = useAuth();
  const tabs = [
    ...(can("pharmacy.rx.review", "pharmacy.label.print", "pharmacy.narcotic.dispense") ? [{ label: "Antrean Resep", icon: ClipboardList }] : []),
    ...(can(...PHARMACY_PERMISSIONS) ? [{ label: "Stok", icon: Warehouse }, { label: "Kedaluwarsa", icon: AlarmClock }, { label: "Kartu Stok", icon: History }] : []),
    { label: "Katalog", icon: BookOpen },
    ...(can("pharmacy.narcotic.dispense", "pharmacy.stock.manage") ? [{ label: "Narkotika & Psikotropika", icon: FileWarning }] : []),
    ...(can("pharmacy.defecta.manage", "pharmacy.stock.manage") ? [{ label: "Defecta", icon: ShoppingCart }] : []),
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Penunjang" icon={Pill} tabs={tabs}>
        {(tab) => {
          switch (tab) {
            case "Antrean Resep":
              return <Queue />;
            case "Stok":
              return <Stock />;
            case "Kedaluwarsa":
              return <Expiring />;
            case "Kartu Stok":
              return <StockCards />;
            case "Narkotika & Psikotropika":
              return <ControlledReport />;
            case "Defecta":
              return <Defecta />;
            default:
              return <Catalog />;
          }
        }}
      </ModuleLayout>
    </AppShell>
  );
}
