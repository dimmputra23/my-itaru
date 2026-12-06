"""Domain 02 Clinical Core: pasien dan kunjungan (PRD §7, ADR-0012). Tabel ini berisi PHI."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = _uuid_pk()
    # No. RM 8 digit dari sequence patients_mrn_seq (dibuat di migrasi); tidak dipakai ulang.
    mrn: Mapped[str] = mapped_column(
        String(8),
        unique=True,
        server_default=text("lpad(nextval('patients_mrn_seq')::text, 8, '0')"),
    )
    full_name: Mapped[str] = mapped_column(String(200))
    birth_date: Mapped[date] = mapped_column(Date)
    sex: Mapped[str] = mapped_column(String(7))
    # NIK terenkripsi AES-256-GCM + blind index HMAC; keduanya null bila tanpa NIK.
    nik_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    nik_blind_index: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    address_line: Mapped[str | None] = mapped_column(Text)
    region_code: Mapped[str | None] = mapped_column(ForeignKey("regions.code", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_patients_region_code", "region_code"),
        Index("ix_patients_created_by", "created_by"),
        Index("ix_patients_birth_date", "birth_date"),
        CheckConstraint("mrn ~ '^[0-9]{8}$'", name="mrn_format"),
        CheckConstraint("length(btrim(full_name)) > 0", name="full_name_required"),
        CheckConstraint("birth_date >= DATE '1900-01-01'", name="birth_date_plausible"),
        CheckConstraint("sex IN ('male', 'female', 'other', 'unknown')", name="sex_valid"),
        CheckConstraint(
            "(nik_ciphertext IS NULL) = (nik_blind_index IS NULL)", name="nik_pair_complete"
        ),
        CheckConstraint(
            "nik_blind_index IS NULL OR octet_length(nik_blind_index) = 32",
            name="nik_blind_index_len",
        ),
        # versi(1) + nonce(12) + 16 digit + tag(16)
        CheckConstraint(
            "nik_ciphertext IS NULL OR octet_length(nik_ciphertext) = 45",
            name="nik_ciphertext_len",
        ),
        CheckConstraint("phone IS NULL OR phone ~ '^\\+?[0-9]{8,15}$'", name="phone_format"),
    )


class Encounter(Base):
    __tablename__ = "encounters"

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    # Kode FHIR (SATUSEHAT): AMB rawat jalan, EMER IGD, IMP rawat inap.
    encounter_class: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'planned'"))
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clinics.id", ondelete="RESTRICT")
    )
    practitioner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    payer_type: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = _created_at()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_encounters_patient_id_started_at", "patient_id", "started_at"),
        Index("ix_encounters_clinic_id_started_at", "clinic_id", "started_at"),
        Index("ix_encounters_practitioner_id", "practitioner_id"),
        Index("ix_encounters_created_by", "created_by"),
        CheckConstraint("encounter_class IN ('AMB', 'EMER', 'IMP')", name="class_valid"),
        CheckConstraint(
            "status IN ('planned', 'arrived', 'in-progress', 'finished', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint("payer_type IN ('umum', 'bpjs', 'asuransi')", name="payer_type_valid"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ended_after_started"),
        CheckConstraint(
            "status <> 'finished' OR ended_at IS NOT NULL", name="finished_has_ended_at"
        ),
        CheckConstraint(
            "encounter_class <> 'AMB' OR status IN ('planned', 'cancelled') "
            "OR clinic_id IS NOT NULL",
            name="outpatient_has_clinic",
        ),
    )
