"""Domain 11 Telemedicine (PRD §7, ADR-0024).

Sesi telekonsultasi dari kunjungan aktif, catatan SOAP sesi, dan tautan sesi ke e-resep farmasi
(`prescriptions`, ADR-0018). `telemed_notes` dan `telemed_prescriptions` append-only (trigger).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

SESSION_STATUSES = ("scheduled", "in_progress", "completed", "cancelled")


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _staff_fk(nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=nullable)


def _session_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("telemed_sessions.id", ondelete="RESTRICT"))


class TelemedSession(Base):
    """Sesi telekonsultasi dokter–pasien; satu sesi terbuka per kunjungan."""

    __tablename__ = "telemed_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'completed', 'cancelled')", name="status_valid"
        ),
        CheckConstraint(
            "(status = 'scheduled' AND started_at IS NULL AND ended_at IS NULL) "
            "OR (status = 'in_progress' AND started_at IS NOT NULL AND ended_at IS NULL) "
            "OR (status = 'completed' AND started_at IS NOT NULL AND ended_at IS NOT NULL) "
            "OR (status = 'cancelled' AND started_at IS NULL AND ended_at IS NOT NULL "
            "AND cancel_reason IS NOT NULL)",
            name="lifecycle",
        ),
        CheckConstraint(
            "ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at",
            name="end_after_start",
        ),
        Index(
            "uq_telemed_sessions_open_encounter",
            "encounter_id",
            unique=True,
            postgresql_where=text("status IN ('scheduled', 'in_progress')"),
        ),
        Index("ix_telemed_sessions_doctor", "doctor_id", "scheduled_at"),
        Index("ix_telemed_sessions_status", "status", "scheduled_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    doctor_id: Mapped[uuid.UUID] = _staff_fk()
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    chief_complaint: Mapped[str | None] = mapped_column(String(500))
    # Nama ruang video yang tidak bisa ditebak; tidak pernah dikirim di tampilan sesi.
    room_token: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(12), server_default=text("'scheduled'"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _now()


class TelemedNote(Base):
    """Catatan SOAP sesi telekonsultasi; append-only."""

    __tablename__ = "telemed_notes"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(subjective, objective, assessment, plan) >= 1", name="not_empty"
        ),
        Index("ix_telemed_notes_session", "session_id", "written_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    session_id: Mapped[uuid.UUID] = _session_fk()
    subjective: Mapped[str | None] = mapped_column(String(2000))
    objective: Mapped[str | None] = mapped_column(String(2000))
    assessment: Mapped[str | None] = mapped_column(String(2000))
    plan: Mapped[str | None] = mapped_column(String(2000))
    written_at: Mapped[datetime] = _now()
    author_id: Mapped[uuid.UUID] = _staff_fk()


class TelemedPrescription(Base):
    """Tautan sesi ke e-resep farmasi (telaah & penyerahan tetap di antrean farmasi)."""

    __tablename__ = "telemed_prescriptions"
    __table_args__ = (Index("ix_telemed_prescriptions_session", "session_id"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    session_id: Mapped[uuid.UUID] = _session_fk()
    prescription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("prescriptions.id", ondelete="RESTRICT"), unique=True
    )
    created_at: Mapped[datetime] = _now()
