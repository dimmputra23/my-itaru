"""Domain 03 Interoperability SATUSEHAT (PRD §7, ADR-0016).

Antrean hanya menyimpan referensi; payload FHIR dibangun saat kirim agar PHI tidak tergandakan.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

IHS_PATTERN = r"^[A-Za-z0-9.-]{1,64}$"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class IhsPatientMapping(Base):
    __tablename__ = "ihs_patient_mappings"
    __table_args__ = (CheckConstraint(f"ihs_number ~ '{IHS_PATTERN}'", name="ihs_format"),)

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), primary_key=True
    )
    ihs_number: Mapped[str] = mapped_column(String(64), unique=True)
    matched_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    matched_at: Mapped[datetime] = _now()


class IhsPractitionerMapping(Base):
    __tablename__ = "ihs_practitioner_mappings"
    __table_args__ = (CheckConstraint(f"ihs_number ~ '{IHS_PATTERN}'", name="ihs_format"),)

    staff_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT"), primary_key=True
    )
    ihs_number: Mapped[str] = mapped_column(String(64), unique=True)
    mapped_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    mapped_at: Mapped[datetime] = _now()


class FhirSyncQueue(Base):
    __tablename__ = "fhir_sync_queue"
    __table_args__ = (
        CheckConstraint("resource_type IN ('Encounter', 'Condition')", name="resource_type"),
        CheckConstraint("status IN ('pending', 'sent', 'dead')", name="status"),
        CheckConstraint("attempts >= 0", name="attempts"),
        CheckConstraint(
            "(status = 'sent') = (fhir_id IS NOT NULL AND sent_at IS NOT NULL)", name="sent_pair"
        ),
        Index("uq_fhir_sync_queue_resource", "resource_type", "local_id", unique=True),
        Index(
            "ix_fhir_sync_queue_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT"), index=True
    )
    resource_type: Mapped[str] = mapped_column(String(16))
    # id baris lokal: encounters.id untuk Encounter, diagnoses_icd10.id untuk Condition.
    local_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(8), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = _now()
    # Hanya kode internal (mis. MAPPING_PATIENT_MISSING, HTTP_400), tanpa isi respons.
    last_error_code: Mapped[str | None] = mapped_column(String(48))
    fhir_id: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class FhirTransactionLog(Base):
    __tablename__ = "fhir_transaction_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('sent', 'retry', 'dead', 'skipped')", name="outcome"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    queue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fhir_sync_queue.id", ondelete="RESTRICT"), index=True
    )
    attempted_at: Mapped[datetime] = _now()
    http_status: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(8))
    error_code: Mapped[str | None] = mapped_column(String(48))
