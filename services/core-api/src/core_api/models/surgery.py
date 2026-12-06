"""Domain 07 Operating Theater (PRD §7, ADR-0020)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

ROOM_PATTERN = r"^[a-z0-9_]{1,32}$"
PACKAGE_CODE_PATTERN = r"^[A-Za-z0-9_.-]{1,32}$"
ANESTHESIA = ("umum", "regional", "lokal", "sedasi")
URGENCY = ("elektif", "cito")
STATUSES = ("scheduled", "pre_op", "in_surgery", "recovery", "completed", "cancelled")
OPEN_STATUSES = ("scheduled", "pre_op", "in_surgery", "recovery")
WOUND_CLASSES = ("bersih", "bersih_terkontaminasi", "terkontaminasi", "kotor")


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


def _ts() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True))


class SurgeryPackage(Base):
    __tablename__ = "surgery_packages"
    __table_args__ = (
        CheckConstraint(f"code ~ '{PACKAGE_CODE_PATTERN}'", name="code_format"),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint("est_duration_min BETWEEN 5 AND 1440", name="duration_range"),
        CheckConstraint("jsonb_typeof(default_items) = 'array'", name="items_array"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    icd9_code: Mapped[str | None] = mapped_column(
        ForeignKey("icd9cm_codes.code", ondelete="RESTRICT")
    )
    est_duration_min: Mapped[int] = mapped_column(Integer)
    default_items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = _now()


class SurgeryBooking(Base):
    __tablename__ = "surgery_bookings"
    __table_args__ = (
        CheckConstraint(f"room_code ~ '{ROOM_PATTERN}'", name="room_format"),
        CheckConstraint("length(btrim(procedure_name)) > 0", name="procedure_required"),
        CheckConstraint("duration_min BETWEEN 5 AND 1440", name="duration_range"),
        CheckConstraint(_in("anesthesia_type", ANESTHESIA), name="anesthesia_valid"),
        CheckConstraint(_in("urgency", URGENCY), name="urgency_valid"),
        CheckConstraint(_in("status", STATUSES), name="status_valid"),
        CheckConstraint(
            "anesthetist_id IS NULL OR anesthetist_id <> surgeon_id", name="anesthetist_differs"
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL AND cancel_reason IS NOT NULL)",
            name="cancel_complete",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'cancelled') OR arrived_at IS NOT NULL", name="arrived_set"
        ),
        CheckConstraint(
            "status NOT IN ('in_surgery', 'recovery', 'completed') OR incision_at IS NOT NULL",
            name="incision_set",
        ),
        CheckConstraint(
            "status NOT IN ('recovery', 'completed') OR closure_at IS NOT NULL",
            name="closure_set",
        ),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_set"
        ),
        Index("ix_surgery_bookings_room_time", "room_code", "scheduled_start"),
        Index("ix_surgery_bookings_encounter", "encounter_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    package_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("surgery_packages.id", ondelete="RESTRICT")
    )
    procedure_name: Mapped[str] = mapped_column(String(200))
    room_code: Mapped[str] = mapped_column(String(32))
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_min: Mapped[int] = mapped_column(Integer)
    surgeon_id: Mapped[uuid.UUID] = _staff_fk()
    anesthetist_id: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    anesthesia_type: Mapped[str] = mapped_column(String(16))
    urgency: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'scheduled'"))
    arrived_at: Mapped[datetime | None] = _ts()
    incision_at: Mapped[datetime | None] = _ts()
    closure_at: Mapped[datetime | None] = _ts()
    completed_at: Mapped[datetime | None] = _ts()
    cancelled_at: Mapped[datetime | None] = _ts()
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class SurgeryConsumable(Base):
    __tablename__ = "surgery_consumables"
    __table_args__ = (
        CheckConstraint("kind IN ('use', 'return')", name="kind_valid"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("(kind = 'return') = (returns_id IS NOT NULL)", name="return_ref"),
        Index("ix_surgery_consumables_booking", "booking_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    booking_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("surgery_bookings.id", ondelete="RESTRICT")
    )
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items_catalog.id", ondelete="RESTRICT"))
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item_batches.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[int] = mapped_column(Integer)
    returns_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("surgery_consumables.id", ondelete="RESTRICT")
    )
    recorded_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class SurgeryReport(Base):
    __tablename__ = "surgery_reports"
    __table_args__ = (
        CheckConstraint(_in("wound_class", WOUND_CLASSES), name="wound_valid"),
        CheckConstraint("blood_loss_ml BETWEEN 0 AND 50000", name="blood_loss_range"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    booking_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("surgery_bookings.id", ondelete="RESTRICT"), unique=True
    )
    procedure_icd9: Mapped[str] = mapped_column(
        ForeignKey("icd9cm_codes.code", ondelete="RESTRICT")
    )
    wound_class: Mapped[str] = mapped_column(String(24))
    blood_loss_ml: Mapped[int] = mapped_column(Integer)
    specimen_pa: Mapped[bool] = mapped_column(Boolean)
    complications: Mapped[str | None] = mapped_column(String(1000))
    report_dossier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clinical_dossiers.id", ondelete="RESTRICT"), unique=True
    )
    author_id: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
