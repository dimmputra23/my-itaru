import type { Schemas } from "@myitaru/api-client";
import { ClipboardCheck, FileStack, NotebookPen, Pill, Route, Stethoscope, Syringe, Tags } from "lucide-react";
import { useCallback } from "react";
import { useParams } from "react-router-dom";
import { Badge, ErrorBanner } from "../../components/ui";
import { AppShell } from "../../layout/AppShell";
import { ModuleLayout } from "../../layout/ModuleLayout";
import { api, unwrap } from "../../lib/api";
import { ENCOUNTER_CLASS, ENCOUNTER_STATUS, PAYER, SEX, formatDate, formatDateTime } from "../../lib/format";
import { useLoad } from "../../lib/useLoad";
import { AllergyBanner } from "../safety/AllergyBanner";
import { DiagnosisTab, ProcedureTab } from "./CodingTab";
import { CpptTab } from "./CpptTab";
import { DossierTab } from "./DossierTab";
import { PathwayTab } from "./PathwayTab";
import { RxTab } from "./RxTab";
import { SoapTab } from "./SoapTab";

type Ctx = { encounter: Schemas["EncounterView"]; patient: Schemas["PatientView"] };

const TABS = [
  { label: "SOAP", icon: Stethoscope },
  { label: "CPPT", icon: NotebookPen },
  { label: "Diagnosis ICD-10", icon: Tags },
  { label: "Tindakan ICD-9-CM", icon: Syringe },
  { label: "E-Resep", icon: Pill },
  { label: "Dossier", icon: FileStack },
  { label: "Clinical Pathway", icon: Route },
];

export function RmePage() {
  const { encounterId = "" } = useParams();
  const load = useCallback(async (): Promise<Ctx> => {
    const encounter = await unwrap(api.GET("/api/v1/encounters/{encounter_id}", { params: { path: { encounter_id: encounterId } } }));
    const patient = await unwrap(api.GET("/api/v1/patients/{patient_id}", { params: { path: { patient_id: encounter.patient_id } } }));
    return { encounter, patient };
  }, [encounterId]);
  const { data, error } = useLoad<Ctx>(load);

  return (
    <AppShell
      crumbs={[
        { label: "Pendaftaran & Front-Office", to: "/pendaftaran" },
        ...(data ? [{ label: data.patient.mrn, to: `/pasien/${data.patient.id}` }] : []),
        { label: "Rekam Medis Elektronik" },
      ]}
    >
      <ErrorBanner error={error} />
      {data && (
        <>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 rounded-2xl border border-gold/40 bg-navy px-4 py-3 text-sm text-white">
            <span className="font-mono text-base font-bold text-gold">{data.patient.mrn}</span>
            <span className="font-bold">{data.patient.full_name}</span>
            <span>
              {SEX[data.patient.sex]} · {formatDate(data.patient.birth_date)}
            </span>
            <span>
              {ENCOUNTER_CLASS[data.encounter.encounter_class]} · {PAYER[data.encounter.payer_type]} · {formatDateTime(data.encounter.started_at)}
            </span>
            <Badge tone={data.encounter.status === "in-progress" ? "blue" : "slate"}>{ENCOUNTER_STATUS[data.encounter.status]}</Badge>
          </div>
          <AllergyBanner patientId={data.patient.id} />
          <ModuleLayout title="Rekam Medis Elektronik" category="RME" icon={ClipboardCheck} tabs={TABS}>
            {(tab) => {
              const props = { encounterId: data.encounter.id, status: data.encounter.status };
              switch (tab) {
                case "CPPT":
                  return <CpptTab {...props} />;
                case "Diagnosis ICD-10":
                  return <DiagnosisTab {...props} />;
                case "Tindakan ICD-9-CM":
                  return <ProcedureTab {...props} />;
                case "E-Resep":
                  return <RxTab {...props} />;
                case "Dossier":
                  return <DossierTab {...props} />;
                case "Clinical Pathway":
                  return <PathwayTab {...props} />;
                default:
                  return <SoapTab {...props} />;
              }
            }}
          </ModuleLayout>
        </>
      )}
    </AppShell>
  );
}
