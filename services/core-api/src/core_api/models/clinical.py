"""Domain 02 Clinical Core: pasien dan kunjungan (PRD §7, ADR-0012). Tabel ini berisi PHI."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
    # ADR-0033: NULL = berlaku semua cabang.
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    started_at: Mapped[datetime] = _created_at()
    # ADR-0016: waktu pertama masuk in-progress, untuk statusHistory FHIR.
    in_progress_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    # ADR-0040: check-in mandiri portal; tepat satu dari created_by / created_by_account.
    created_by_account: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("num_nonnulls(created_by, created_by_account) = 1", name="creator_one"),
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


def _author() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))


def _encounter() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("encounters.id", ondelete="RESTRICT"))


_SOAP_PRESENT = (
    "coalesce(length(btrim(subjective)), 0) + coalesce(length(btrim(objective)), 0) + "
    "coalesce(length(btrim(assessment)), 0) + coalesce(length(btrim(plan)), 0) > 0"
)


class SoapNote(Base):
    """SOAP dokter. Terkunci = tidak bisa diubah/dihapus (trigger); koreksi lewat addendum."""

    __tablename__ = "soap_notes"

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter()
    author_id: Mapped[uuid.UUID] = _author()
    subjective: Mapped[str | None] = mapped_column(Text)
    objective: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text)
    amends_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("soap_notes.id", ondelete="RESTRICT")
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_soap_notes_encounter_id", "encounter_id"),
        Index("ix_soap_notes_author_id", "author_id"),
        Index("ix_soap_notes_amends_id", "amends_id"),
        CheckConstraint(_SOAP_PRESENT, name="content_required"),
        CheckConstraint("amends_id IS NULL OR locked_at IS NOT NULL", name="addendum_locked"),
        CheckConstraint("amends_id IS NULL OR amends_id <> id", name="addendum_not_self"),
    )


class CpptEntry(Base):
    """CPPT lintas profesi. Terkunci sejak dibuat; hanya verifikasi DPJP sekali yang boleh."""

    __tablename__ = "cppt_entries"

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter()
    author_id: Mapped[uuid.UUID] = _author()
    profession: Mapped[str] = mapped_column(String(16))
    subjective: Mapped[str | None] = mapped_column(Text)
    objective: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text)
    instruction: Mapped[str | None] = mapped_column(Text)
    amends_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cppt_entries.id", ondelete="RESTRICT")
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_cppt_entries_encounter_id", "encounter_id"),
        Index("ix_cppt_entries_author_id", "author_id"),
        Index("ix_cppt_entries_amends_id", "amends_id"),
        Index("ix_cppt_entries_verified_by", "verified_by"),
        CheckConstraint(
            "profession IN ('dokter', 'perawat', 'bidan', 'apoteker', 'gizi', 'rehab', 'lainnya')",
            name="profession_valid",
        ),
        CheckConstraint(_SOAP_PRESENT, name="content_required"),
        CheckConstraint(
            "(verified_by IS NULL) = (verified_at IS NULL)", name="verification_complete"
        ),
        CheckConstraint("amends_id IS NULL OR amends_id <> id", name="addendum_not_self"),
    )


class DiagnosisIcd10(Base):
    __tablename__ = "diagnoses_icd10"

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter()
    icd10_code: Mapped[str] = mapped_column(ForeignKey("icd10_codes.code", ondelete="RESTRICT"))
    rank: Mapped[str] = mapped_column(String(9))
    author_id: Mapped[uuid.UUID] = _author()
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("uq_diagnoses_icd10_encounter_code", "encounter_id", "icd10_code", unique=True),
        Index(
            "uq_diagnoses_icd10_one_primary",
            "encounter_id",
            unique=True,
            postgresql_where=text("rank = 'primary'"),
        ),
        Index("ix_diagnoses_icd10_icd10_code", "icd10_code"),
        Index("ix_diagnoses_icd10_author_id", "author_id"),
        CheckConstraint("rank IN ('primary', 'secondary')", name="rank_valid"),
    )


class ProcedureIcd9(Base):
    __tablename__ = "procedures_icd9"

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter()
    icd9cm_code: Mapped[str] = mapped_column(ForeignKey("icd9cm_codes.code", ondelete="RESTRICT"))
    performed_at: Mapped[datetime] = _created_at()
    author_id: Mapped[uuid.UUID] = _author()
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_procedures_icd9_encounter_id", "encounter_id"),
        Index("ix_procedures_icd9_icd9cm_code", "icd9cm_code"),
        Index("ix_procedures_icd9_author_id", "author_id"),
    )


class ClinicalDossier(Base):
    """Satu pengisian form dossier (ADR-0015). Final = tidak bisa diubah/dihapus (trigger)."""

    __tablename__ = "clinical_dossiers"

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter()
    form_code: Mapped[str] = mapped_column(String(40))
    definition_version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    score: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    score_band: Mapped[str | None] = mapped_column(String(40))
    author_id: Mapped[uuid.UUID] = _author()
    amends_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clinical_dossiers.id", ondelete="RESTRICT")
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("ix_clinical_dossiers_encounter_id_form_code", "encounter_id", "form_code"),
        Index("ix_clinical_dossiers_author_id", "author_id"),
        Index("ix_clinical_dossiers_amends_id", "amends_id"),
        CheckConstraint("form_code ~ '^[a-z][a-z0-9_]{2,39}$'", name="form_code_format"),
        CheckConstraint("definition_version >= 1", name="definition_version_positive"),
        CheckConstraint("jsonb_typeof(data) = 'object'", name="data_is_object"),
        CheckConstraint("score_band IS NULL OR score IS NOT NULL", name="band_needs_score"),
        CheckConstraint("amends_id IS NULL OR finalized_at IS NOT NULL", name="addendum_final"),
        CheckConstraint("amends_id IS NULL OR amends_id <> id", name="addendum_not_self"),
    )
