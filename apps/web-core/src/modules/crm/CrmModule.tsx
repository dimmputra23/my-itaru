import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useState } from "react";
import { HeartHandshake, MessageSquareWarning, PhoneCall, Star } from "lucide-react";
import { Button, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { attempt } from "../../lib/useLoad";
import { Complaints } from "./Complaints";
import { Followups } from "./Followups";
import { Surveys } from "./Surveys";

export const MANAGE = "crm.manage";
export const CRM_PERMISSIONS = [MANAGE, "dashboard.executive.read"];

export const CHANNEL: Record<string, string> = { langsung: "Langsung", telepon: "Telepon", whatsapp: "WhatsApp", email: "Email", kotak_saran: "Kotak saran", portal: "Portal pasien" };
export const CATEGORY: Record<string, string> = {
  pelayanan_medis: "Pelayanan medis",
  keperawatan: "Keperawatan",
  administrasi: "Administrasi",
  fasilitas: "Fasilitas",
  biaya: "Biaya",
  farmasi: "Farmasi",
  lainnya: "Lainnya",
};
export const SEVERITY: Record<string, string> = { rendah: "Rendah", sedang: "Sedang", tinggi: "Tinggi" };
export const SEVERITY_TONE: Record<string, "slate" | "amber" | "rose"> = { rendah: "slate", sedang: "amber", tinggi: "rose" };
export const COMPLAINT_STATUS: Record<string, string> = { open: "Baru", in_progress: "Ditangani", resolved: "Selesai", closed: "Ditutup" };
export const PURPOSE: Record<string, string> = { keluhan: "Keluhan", pasca_rawat: "Pasca-rawat", kontrol: "Pengingat kontrol", lainnya: "Lainnya" };
export const METHOD: Record<string, string> = { telepon: "Telepon", whatsapp: "WhatsApp", kunjungan: "Kunjungan", email: "Email" };
export const FOLLOWUP_STATUS: Record<string, string> = { planned: "Terjadwal", done: "Selesai", cancelled: "Dibatalkan" };

type Encounter = Schemas["EncounterView"];

/** Cari No. RM → pilih kunjungan (disaring `keep`). Hasil: id kunjungan atau "" bila belum dipilih. */
export function EncounterLookup({ keep, value, onChange, emptyText }: { keep: (e: Encounter) => boolean; value: string; onChange: (id: string) => void; emptyText: string }) {
  const [mrn, setMrn] = useState("");
  const [encounters, setEncounters] = useState<Encounter[] | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function find(e: FormEvent) {
    e.preventDefault();
    setEncounters(null);
    onChange("");
    const err = await attempt(async () => {
      const found = (await unwrap(api.POST("/api/v1/patients/search", { body: { mrn: mrn.replace(/\D/g, "") } }))).patients ?? [];
      if (!found[0]) return setEncounters([]);
      const list = (await unwrap(api.GET("/api/v1/patients/{patient_id}/encounters", { params: { path: { patient_id: found[0].id } } }))).encounters ?? [];
      setEncounters(list.filter(keep));
    });
    setError(err);
  }

  return (
    <div className="flex flex-col gap-2">
      <ErrorBanner error={error} />
      <form onSubmit={find} className="flex flex-wrap items-end gap-2">
        <Field label="No. RM">
          <Input aria-label="No. RM pasien" inputMode="numeric" value={mrn} onChange={(e) => setMrn(e.target.value)} />
        </Field>
        <Button type="submit" variant="secondary" disabled={mrn.replace(/\D/g, "").length !== 8}>
          Cari kunjungan
        </Button>
      </form>
      {encounters?.length === 0 && <p className="text-sm text-slate-500">{emptyText}</p>}
      {encounters && encounters.length > 0 && (
        <Field label="Kunjungan">
          <Select aria-label="Kunjungan" value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">Pilih…</option>
            {encounters.map((x) => (
              <option key={x.id} value={x.id}>
                {x.encounter_class} · {formatDateTime(x.started_at)} · {x.status}
              </option>
            ))}
          </Select>
        </Field>
      )}
    </div>
  );
}

const TITLE = "CRM & Keluhan";

export function CrmModule() {
  const tabs = [
    { label: "Keluhan", icon: MessageSquareWarning },
    { label: "Tindak Lanjut", icon: PhoneCall },
    { label: "Survei Kepuasan", icon: Star },
  ];
  return (
    <AppShell crumbs={[{ label: TITLE }]}>
      <ModuleLayout title={TITLE} category="Manajemen" icon={HeartHandshake} tabs={tabs}>
        {(tab) => (tab === "Tindak Lanjut" ? <Followups /> : tab === "Survei Kepuasan" ? <Surveys /> : <Complaints />)}
      </ModuleLayout>
    </AppShell>
  );
}
