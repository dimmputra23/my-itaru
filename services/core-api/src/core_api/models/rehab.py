"""Domain 10 Rehabilitation / Rehabilitasi Medik (PRD §7, ADR-0023).

Program terapi per pasien (asal kunjungan), sesi terapi bernomor urut per program, dan evaluasi
sesi. `rehab_sessions` dan `therapy_evaluations` append-only (trigger di migrasi).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

THERAPY_TYPES = ("fisioterapi", "terapi_okupasi", "terapi_wicara")
PROGRAM_STATUSES = ("active", "completed", "stopped")
MISSED_REASONS = ("sakit", "pemeriksaan", "menolak", "tidak_datang", "lainnya")
PROGRESS = ("membaik", "tetap", "memburuk")
RECOMMENDATIONS = ("lanjut", "ubah_program", "selesai", "rujuk")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _staff_fk(nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=nullable)


def _program_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("rehab_programs.id", ondelete="RESTRICT"))


class RehabProgram(Base):
    """Program rehabilitasi medik; satu program aktif per pasien per jenis terapi."""

    __tablename__ = "rehab_programs"
    __table_args__ = (
        CheckConstraint(_in("therapy_type", THERAPY_TYPES), name="therapy_type_valid"),
        CheckConstraint(_in("status", PROGRAM_STATUSES), name="status_valid"),
        CheckConstraint("planned_sessions BETWEEN 1 AND 60", name="planned_range"),
        CheckConstraint("sessions_per_week BETWEEN 1 AND 14", name="frequency_range"),
        CheckConstraint(
            "(status = 'active' AND closed_at IS NULL AND closed_by IS NULL) "
            "OR (status <> 'active' AND closed_at IS NOT NULL AND closed_by IS NOT NULL)",
            name="close_complete",
        ),
        CheckConstraint("closed_at IS NULL OR closed_at >= started_at", name="close_after_start"),
        Index(
            "uq_rehab_programs_active_patient_type",
            "patient_id",
            "therapy_type",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_rehab_programs_encounter", "encounter_id"),
        Index("ix_rehab_programs_status", "status", "started_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    therapy_type: Mapped[str] = mapped_column(String(16))
    goals: Mapped[str] = mapped_column(String(1000))
    plan: Mapped[str | None] = mapped_column(String(1000))
    planned_sessions: Mapped[int] = mapped_column(Integer)
    sessions_per_week: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), server_default=text("'active'"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ordered_by: Mapped[uuid.UUID] = _staff_fk()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    close_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _now()


class RehabSession(Base):
    """Sesi terapi (hadir/tidak hadir) bernomor urut per program; append-only."""

    __tablename__ = "rehab_sessions"
    __table_args__ = (
        UniqueConstraint("program_id", "session_no", name="uq_rehab_sessions_program_no"),
        CheckConstraint("session_no >= 1", name="session_no_positive"),
        CheckConstraint(
            "(attended AND missed_reason IS NULL AND duration_min BETWEEN 5 AND 240 "
            "AND interventions IS NOT NULL) "
            f"OR (NOT attended AND {_in('missed_reason', MISSED_REASONS)} "
            "AND duration_min IS NULL)",
            name="attendance_rule",
        ),
        Index("ix_rehab_sessions_encounter", "encounter_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    program_id: Mapped[uuid.UUID] = _program_fk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    session_no: Mapped[int] = mapped_column(Integer)
    attended: Mapped[bool]
    missed_reason: Mapped[str | None] = mapped_column(String(16))
    duration_min: Mapped[int | None] = mapped_column(Integer)
    interventions: Mapped[str | None] = mapped_column(String(1000))
    notes: Mapped[str | None] = mapped_column(String(500))
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    therapist_id: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class TherapyEvaluation(Base):
    """Evaluasi kemajuan terapi (opsional terkait satu sesi hadir); append-only."""

    __tablename__ = "therapy_evaluations"
    __table_args__ = (
        CheckConstraint("pain_nrs IS NULL OR pain_nrs BETWEEN 0 AND 10", name="pain_range"),
        CheckConstraint(_in("progress", PROGRESS), name="progress_valid"),
        CheckConstraint(_in("recommendation", RECOMMENDATIONS), name="recommendation_valid"),
        Index("ix_therapy_evaluations_program", "program_id", "evaluated_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    program_id: Mapped[uuid.UUID] = _program_fk()
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("rehab_sessions.id", ondelete="RESTRICT"), unique=True
    )
    pain_nrs: Mapped[int | None] = mapped_column(Integer)
    progress: Mapped[str] = mapped_column(String(10))
    recommendation: Mapped[str] = mapped_column(String(16))
    notes: Mapped[str | None] = mapped_column(String(1000))
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    evaluated_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
