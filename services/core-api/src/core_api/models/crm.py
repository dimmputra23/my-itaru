"""Domain 12 Patient Relations / CRM (PRD §7, ADR-0025).

Keluhan pasien/pengunjung, tindak lanjut (keluhan atau pasca-kunjungan), dan survei kepuasan
per kunjungan. `satisfaction_surveys` append-only (trigger).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

COMPLAINT_CHANNELS = ("langsung", "telepon", "whatsapp", "email", "kotak_saran", "portal")
COMPLAINT_CATEGORIES = (
    "pelayanan_medis",
    "keperawatan",
    "administrasi",
    "fasilitas",
    "biaya",
    "farmasi",
    "lainnya",
)
SEVERITIES = ("rendah", "sedang", "tinggi")
FOLLOWUP_PURPOSES = ("keluhan", "pasca_rawat", "kontrol", "lainnya")
FOLLOWUP_METHODS = ("telepon", "whatsapp", "kunjungan", "email")
SURVEY_CHANNELS = ("petugas", "kiosk", "whatsapp", "portal")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _fk(target: str, nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey(target, ondelete="RESTRICT"), nullable=nullable)


class PatientComplaint(Base):
    """Keluhan; pasien opsional (pengunjung/anonim)."""

    __tablename__ = "patient_complaints"
    __table_args__ = (
        CheckConstraint(_in("channel", COMPLAINT_CHANNELS), name="channel_valid"),
        CheckConstraint(_in("category", COMPLAINT_CATEGORIES), name="category_valid"),
        CheckConstraint(_in("severity", SEVERITIES), name="severity_valid"),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'resolved', 'closed')", name="status_valid"
        ),
        CheckConstraint("encounter_id IS NULL OR patient_id IS NOT NULL", name="encounter_patient"),
        CheckConstraint(
            "(status = 'open' AND resolved_at IS NULL AND closed_at IS NULL) "
            "OR (status = 'in_progress' AND handled_by IS NOT NULL AND resolved_at IS NULL "
            "AND closed_at IS NULL) "
            "OR (status = 'resolved' AND handled_by IS NOT NULL AND resolution IS NOT NULL "
            "AND resolved_at IS NOT NULL AND closed_at IS NULL) "
            "OR (status = 'closed' AND resolution IS NOT NULL AND resolved_at IS NOT NULL "
            "AND closed_at IS NOT NULL)",
            name="lifecycle",
        ),
        Index("ix_patient_complaints_status", "status", "received_at"),
        Index("ix_patient_complaints_patient", "patient_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID | None] = _fk("patients.id", nullable=True)
    encounter_id: Mapped[uuid.UUID | None] = _fk("encounters.id", nullable=True)
    channel: Mapped[str] = mapped_column(String(12))
    category: Mapped[str] = mapped_column(String(16))
    severity: Mapped[str] = mapped_column(String(8))
    description: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(12), server_default=text("'open'"))
    received_at: Mapped[datetime] = _now()
    received_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    handled_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(2000))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CrmFollowup(Base):
    """Tindak lanjut untuk tepat satu keluhan atau satu kunjungan."""

    __tablename__ = "crm_followups"
    __table_args__ = (
        CheckConstraint(_in("purpose", FOLLOWUP_PURPOSES), name="purpose_valid"),
        CheckConstraint(_in("method", FOLLOWUP_METHODS), name="method_valid"),
        CheckConstraint("status IN ('planned', 'done', 'cancelled')", name="status_valid"),
        CheckConstraint(
            "(purpose = 'keluhan' AND complaint_id IS NOT NULL AND encounter_id IS NULL) "
            "OR (purpose <> 'keluhan' AND complaint_id IS NULL AND encounter_id IS NOT NULL)",
            name="parent",
        ),
        CheckConstraint(
            "(status = 'planned' AND outcome IS NULL AND completed_at IS NULL) "
            "OR (status = 'done' AND outcome IN ('tercapai', 'tidak_tercapai') "
            "AND completed_at IS NOT NULL AND completed_by IS NOT NULL) "
            "OR (status = 'cancelled' AND outcome IS NULL AND notes IS NOT NULL "
            "AND completed_at IS NOT NULL AND completed_by IS NOT NULL)",
            name="lifecycle",
        ),
        Index("ix_crm_followups_status_due", "status", "due_date"),
        Index("ix_crm_followups_complaint", "complaint_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID | None] = _fk("patients.id", nullable=True)
    complaint_id: Mapped[uuid.UUID | None] = _fk("patient_complaints.id", nullable=True)
    encounter_id: Mapped[uuid.UUID | None] = _fk("encounters.id", nullable=True)
    purpose: Mapped[str] = mapped_column(String(12))
    method: Mapped[str] = mapped_column(String(10))
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), server_default=text("'planned'"))
    outcome: Mapped[str | None] = mapped_column(String(16))
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = _now()
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)


class SatisfactionSurvey(Base):
    """Survei kepuasan satu per kunjungan selesai (append-only)."""

    __tablename__ = "satisfaction_surveys"
    __table_args__ = (
        CheckConstraint("overall_score BETWEEN 1 AND 5", name="score_range"),
        CheckConstraint("nps IS NULL OR nps BETWEEN 0 AND 10", name="nps_range"),
        CheckConstraint(_in("channel", SURVEY_CHANNELS), name="channel_valid"),
        Index("ix_satisfaction_surveys_recorded", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT"), unique=True
    )
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    overall_score: Mapped[int] = mapped_column(SmallInteger)
    nps: Mapped[int | None] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(String(1000))
    channel: Mapped[str] = mapped_column(String(10))
    recorded_at: Mapped[datetime] = _now()
    recorded_by: Mapped[uuid.UUID] = _fk("staff_users.id")
