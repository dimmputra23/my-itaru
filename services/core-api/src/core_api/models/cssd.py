"""Domain 09 Sterilization / CSSD (PRD §7, ADR-0022).

Satu baris `sterilization_cycles` = satu kemasan set yang diproses (kemas → sterilisasi →
rilis/gagal → distribusi → kembali). Data non-PHI; tautan ke booking OK hanya id.
"""

import uuid
from datetime import datetime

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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

SET_CODE_PATTERN = r"^[A-Z0-9][A-Z0-9-]{1,31}$"
UNIT_PATTERN = r"^[a-z0-9_]{1,32}$"
SET_CATEGORIES = ("bedah_umum", "obsgyn", "ortopedi", "mata", "tht", "gigi", "linen", "lainnya")
METHODS = ("uap", "eto", "plasma", "panas_kering")
CYCLE_STATUSES = (
    "packed",
    "sterilizing",
    "sterile",
    "failed",
    "distributed",
    "returned",
    "expired",
)
OPEN_CYCLE = ("packed", "sterilizing", "sterile", "distributed")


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


class InstrumentSet(Base):
    """Master set instrumen bedah yang dapat dipakai ulang (satu kode = satu set fisik)."""

    __tablename__ = "instrument_sets"
    __table_args__ = (
        CheckConstraint(f"code ~ '{SET_CODE_PATTERN}'", name="code_format"),
        CheckConstraint(_in("category", SET_CATEGORIES), name="category_valid"),
        CheckConstraint("instrument_count BETWEEN 1 AND 500", name="count_range"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(16))
    instrument_count: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class SterilizationCycle(Base):
    """Siklus kemas-sterilisasi satu set; satu siklus terbuka per set (indeks unik parsial)."""

    __tablename__ = "sterilization_cycles"
    __table_args__ = (
        CheckConstraint(_in("method", METHODS), name="method_valid"),
        CheckConstraint(_in("status", CYCLE_STATUSES), name="status_valid"),
        CheckConstraint(f"sterilizer_code ~ '{UNIT_PATTERN}'", name="sterilizer_format"),
        CheckConstraint("load_no BETWEEN 1 AND 9999", name="load_range"),
        CheckConstraint(
            "status IN ('packed') OR (started_at IS NOT NULL AND started_by IS NOT NULL)",
            name="started_set",
        ),
        CheckConstraint(
            "status IN ('packed', 'sterilizing') OR (finished_at IS NOT NULL "
            "AND finished_by IS NOT NULL AND chemical_pass IS NOT NULL)",
            name="finished_set",
        ),
        CheckConstraint(
            "(status IN ('sterile', 'distributed', 'returned', 'expired')) "
            "= (expires_at IS NOT NULL)",
            name="expiry_when_released",
        ),
        CheckConstraint(
            "status <> 'sterile' OR (chemical_pass AND biological_pass IS NOT FALSE)",
            name="release_requires_pass",
        ),
        CheckConstraint("started_at IS NULL OR started_at >= packed_at", name="start_after_pack"),
        CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at", name="finish_after_start"
        ),
        CheckConstraint("expires_at IS NULL OR expires_at > finished_at", name="expiry_after"),
        Index(
            "uq_sterilization_cycles_open_set",
            "instrument_set_id",
            unique=True,
            postgresql_where=text(f"{_in('status', OPEN_CYCLE)}"),
        ),
        Index("ix_sterilization_cycles_set", "instrument_set_id", "packed_at"),
        Index("ix_sterilization_cycles_status", "status", "packed_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    instrument_set_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instrument_sets.id", ondelete="RESTRICT")
    )
    method: Mapped[str] = mapped_column(String(16))
    sterilizer_code: Mapped[str] = mapped_column(String(32))
    load_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'packed'"))
    packed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    packed_by: Mapped[uuid.UUID] = _staff_fk()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    chemical_pass: Mapped[bool | None] = mapped_column(Boolean)
    biological_pass: Mapped[bool | None] = mapped_column(Boolean)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class CssdDistribution(Base):
    """Distribusi kemasan steril ke unit (opsional terkait booking OK) dan pengembaliannya."""

    __tablename__ = "cssd_distributions"
    __table_args__ = (
        CheckConstraint(f"destination_unit ~ '{UNIT_PATTERN}'", name="unit_format"),
        CheckConstraint("(returned_at IS NULL) = (returned_by IS NULL)", name="return_complete"),
        CheckConstraint(
            "returned_at IS NULL OR returned_at >= distributed_at", name="return_after"
        ),
        Index("ix_cssd_distributions_booking", "surgery_booking_id"),
        Index(
            "ix_cssd_distributions_open",
            "distributed_at",
            postgresql_where=text("returned_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sterilization_cycles.id", ondelete="RESTRICT"), unique=True
    )
    destination_unit: Mapped[str] = mapped_column(String(32))
    surgery_booking_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("surgery_bookings.id", ondelete="RESTRICT")
    )
    distributed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    distributed_by: Mapped[uuid.UUID] = _staff_fk()
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    returned_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    created_at: Mapped[datetime] = _now()
