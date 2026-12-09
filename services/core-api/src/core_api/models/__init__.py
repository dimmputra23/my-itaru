"""Semua model diimpor di sini agar terlihat oleh Alembic autogenerate."""

from core_api.models.api_management import (
    ApiKey,
    ExternalBridgeConfig,
    WaDeviceSession,
    WaMessageOutbox,
    WebhookDelivery,
    WebhookSubscription,
)
from core_api.models.audit import AuditEvent, AuditRetentionSeal
from core_api.models.backup import BackupArchive, BackupSchedule, RestoreVerificationLog
from core_api.models.branches import Branch, BranchConfig, CrossBranchTransfer
from core_api.models.clinical import (
    ClinicalDossier,
    CpptEntry,
    DiagnosisIcd10,
    Encounter,
    Patient,
    ProcedureIcd9,
    SoapNote,
)
from core_api.models.crm import CrmFollowup, PatientComplaint, SatisfactionSurvey
from core_api.models.cssd import CssdDistribution, InstrumentSet, SterilizationCycle
from core_api.models.documents import DocumentRegistry
from core_api.models.hr import (
    AttendanceLog,
    DoctorSchedule,
    Employee,
    LeaveRequest,
    ShiftRoster,
    ShiftSwapRequest,
)
from core_api.models.icu import IcuAdmission, IcuFluidBalance, IcuVitalFlow, VentilatorLog
from core_api.models.identity import (
    ActiveSession,
    Role,
    RolePermission,
    StaffUser,
    UserPermissionOverride,
)
from core_api.models.interop import (
    FhirSyncQueue,
    FhirTransactionLog,
    IhsPatientMapping,
    IhsPractitionerMapping,
)
from core_api.models.masterdata import Clinic, Icd9cmCode, Icd10Code, Region
from core_api.models.monitoring import ErrorRateLog, HardwareBridgeStatus, ServiceHealthMetric
from core_api.models.nutrition import DietOrder, MealDistribution, NutritionAssessment
from core_api.models.pathway import PathwayStep, PathwayTemplate, PathwayVariance
from core_api.models.pharmacy import (
    DefectaOrder,
    ItemBatch,
    ItemCatalog,
    Prescription,
    PrescriptionItem,
    StockCard,
)
from core_api.models.portal import (
    OnlineAppointment,
    PatientAccount,
    PatientOtpChallenge,
    PatientSession,
    PrevisitIntake,
    RecoveryCheckin,
)
from core_api.models.rehab import RehabProgram, RehabSession, TherapyEvaluation
from core_api.models.safety import (
    ActiveIngredient,
    DrugInteraction,
    IngredientInteraction,
    ItemIngredient,
    LasaHighAlertRule,
    PatientAllergy,
    SafetyIncident,
)
from core_api.models.surgery import (
    SurgeryBooking,
    SurgeryConsumable,
    SurgeryPackage,
    SurgeryReport,
)
from core_api.models.telemedicine import TelemedNote, TelemedPrescription, TelemedSession

__all__ = [
    "ApiKey",
    "BackupArchive",
    "BackupSchedule",
    "RestoreVerificationLog",
    "Branch",
    "BranchConfig",
    "CrossBranchTransfer",
    "OnlineAppointment",
    "PatientAccount",
    "PatientOtpChallenge",
    "PatientSession",
    "PrevisitIntake",
    "RecoveryCheckin",
    "CrmFollowup",
    "PatientComplaint",
    "SatisfactionSurvey",
    "CssdDistribution",
    "InstrumentSet",
    "SterilizationCycle",
    "DietOrder",
    "MealDistribution",
    "NutritionAssessment",
    "RehabProgram",
    "RehabSession",
    "TelemedNote",
    "TelemedPrescription",
    "TelemedSession",
    "TherapyEvaluation",
    "SurgeryBooking",
    "SurgeryConsumable",
    "SurgeryPackage",
    "SurgeryReport",
    "IcuAdmission",
    "IcuFluidBalance",
    "IcuVitalFlow",
    "VentilatorLog",
    "DefectaOrder",
    "ItemBatch",
    "ItemCatalog",
    "Prescription",
    "PrescriptionItem",
    "StockCard",
    "ShiftSwapRequest",
    "ShiftRoster",
    "LeaveRequest",
    "Employee",
    "DoctorSchedule",
    "AttendanceLog",
    "ActiveSession",
    "AuditEvent",
    "AuditRetentionSeal",
    "Clinic",
    "ClinicalDossier",
    "CpptEntry",
    "DiagnosisIcd10",
    "DocumentRegistry",
    "ExternalBridgeConfig",
    "DrugInteraction",
    "Encounter",
    "ErrorRateLog",
    "HardwareBridgeStatus",
    "LasaHighAlertRule",
    "FhirSyncQueue",
    "FhirTransactionLog",
    "Icd9cmCode",
    "Icd10Code",
    "IhsPatientMapping",
    "IhsPractitionerMapping",
    "Patient",
    "PathwayStep",
    "PathwayTemplate",
    "PathwayVariance",
    "PatientAllergy",
    "ActiveIngredient",
    "IngredientInteraction",
    "ItemIngredient",
    "ProcedureIcd9",
    "Region",
    "Role",
    "SoapNote",
    "RolePermission",
    "SafetyIncident",
    "ServiceHealthMetric",
    "StaffUser",
    "UserPermissionOverride",
    "WaDeviceSession",
    "WaMessageOutbox",
    "WebhookSubscription",
    "WebhookDelivery",
]
