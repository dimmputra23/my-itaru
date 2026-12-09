"""Domain 13 Patient Portal (PRD §7, ADR-0026).

Akun pasien (kartu digital), booking poli daring, pre-visit intake, recovery check-in.
`previsit_intakes` dan `recovery_checkins` append-only (trigger).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

BOOKING_CHANNELS = ("loket", "telepon", "whatsapp", "portal")
CONDITIONS = ("membaik", "sama", "memburuk")
ADHERENCE = ("teratur", "terlewat", "berhenti", "tidak_ada_obat")
CHECKIN_CHANNELS = ("telepon", "whatsapp", "kunjungan")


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


class PatientAccount(Base):
    """Akun portal; satu per pasien, diverifikasi petugas."""

    __tablename__ = "patient_accounts"
    __table_args__ = (
        CheckConstraint(
            "(status = 'active' AND suspended_at IS NULL) "
            "OR (status = 'suspended' AND suspended_at IS NOT NULL)",
            name="lifecycle",
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), unique=True
    )
    status: Mapped[str] = mapped_column(String(10), server_default=text("'active'"))
    card_token: Mapped[str] = mapped_column(String(64), unique=True)
    verified_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    verified_at: Mapped[datetime] = _now()
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OnlineAppointment(Base):
    """Booking poli pada jadwal dokter + tanggal; nomor antrean dari server."""

    __tablename__ = "online_appointments"
    __table_args__ = (
        CheckConstraint(_in("channel", BOOKING_CHANNELS), name="channel_valid"),
        CheckConstraint("payer_type IN ('umum', 'bpjs', 'asuransi')", name="payer_type_valid"),
        CheckConstraint("queue_number > 0", name="queue_positive"),
        CheckConstraint(
            "(status = 'booked' AND encounter_id IS NULL AND closed_at IS NULL) "
            "OR (status = 'checked_in' AND encounter_id IS NOT NULL AND closed_at IS NOT NULL "
            "AND num_nonnulls(closed_by, closed_by_account) = 1) "
            "OR (status = 'cancelled' AND encounter_id IS NULL AND cancel_reason IS NOT NULL "
            "AND closed_at IS NOT NULL AND num_nonnulls(closed_by, closed_by_account) = 1) "
            "OR (status = 'no_show' AND encounter_id IS NULL AND closed_at IS NOT NULL "
            "AND num_nonnulls(closed_by, closed_by_account) = 1)",
            name="lifecycle",
        ),
        # ADR-0040: pembuat booking staf atau akun pasien (kanal portal), tepat satu.
        CheckConstraint("num_nonnulls(booked_by, booked_by_account) = 1", name="booker_one"),
        Index(
            "uq_online_appointments_slot_queue",
            "doctor_schedule_id",
            "appointment_date",
            "queue_number",
            unique=True,
        ),
        Index(
            "uq_online_appointments_patient_active",
            "patient_id",
            "doctor_schedule_id",
            "appointment_date",
            unique=True,
            postgresql_where=text("status IN ('booked', 'checked_in')"),
        ),
        Index("ix_online_appointments_date", "appointment_date", "status"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    doctor_schedule_id: Mapped[uuid.UUID] = _fk("doctor_schedules.id")
    appointment_date: Mapped[date] = mapped_column(Date)
    queue_number: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(10))
    payer_type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(12), server_default=text("'booked'"))
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT"), unique=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    booked_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    booked_by_account: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="RESTRICT"), index=True
    )
    booked_at: Mapped[datetime] = _now()
    closed_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    closed_by_account: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="RESTRICT"), index=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrevisitIntake(Base):
    """Kuesioner keluhan awal; satu per booking (append-only)."""

    __tablename__ = "previsit_intakes"
    __table_args__ = (
        CheckConstraint("symptom_days IS NULL OR symptom_days >= 0", name="symptom_days_valid"),
        CheckConstraint("num_nonnulls(recorded_by, recorded_by_account) = 1", name="recorder_one"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("online_appointments.id", ondelete="RESTRICT"), unique=True
    )
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    chief_complaint: Mapped[str] = mapped_column(String(1000))
    symptom_days: Mapped[int | None] = mapped_column(SmallInteger)
    allergies: Mapped[str | None] = mapped_column(String(500))
    current_medications: Mapped[str | None] = mapped_column(String(1000))
    recorded_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    recorded_by_account: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="RESTRICT"), index=True
    )
    recorded_at: Mapped[datetime] = _now()


class RecoveryCheckin(Base):
    """Pemantauan pemulihan pasca-kunjungan (append-only)."""

    __tablename__ = "recovery_checkins"
    __table_args__ = (
        CheckConstraint(_in("condition", CONDITIONS), name="condition_valid"),
        CheckConstraint(_in("medication_adherence", ADHERENCE), name="adherence_valid"),
        CheckConstraint(_in("channel", CHECKIN_CHANNELS), name="channel_valid"),
        CheckConstraint("pain_score IS NULL OR pain_score BETWEEN 0 AND 10", name="pain_range"),
        Index("ix_recovery_checkins_recorded", "recorded_at"),
        Index("ix_recovery_checkins_encounter", "encounter_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _fk("encounters.id")
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    condition: Mapped[str] = mapped_column(String(10))
    pain_score: Mapped[int | None] = mapped_column(SmallInteger)
    medication_adherence: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(1000))
    channel: Mapped[str] = mapped_column(String(10))
    recorded_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    recorded_at: Mapped[datetime] = _now()


class PatientOtpChallenge(Base):
    """Tantangan OTP login portal (ADR-0036); kode hanya disimpan sebagai HMAC."""

    __tablename__ = "patient_otp_challenges"
    __table_args__ = (
        Index("ix_patient_otp_challenges_account_created", "account_id", "created_at"),
        CheckConstraint("octet_length(code_hash) = 32", name="code_hash_len"),
        CheckConstraint("attempts >= 0", name="attempts"),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="CASCADE")
    )
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PatientSession(Base):
    """Sesi portal pasien (ADR-0036), terpisah dari `active_sessions` staf."""

    __tablename__ = "patient_sessions"
    __table_args__ = (
        Index("ix_patient_sessions_account_id", "account_id"),
        CheckConstraint("octet_length(token_hash) = 32", name="token_hash_len"),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patient_accounts.id", ondelete="CASCADE")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(512))
