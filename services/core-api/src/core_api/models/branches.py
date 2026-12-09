"""Domain 14 Multi-Branch (PRD §7, ADR-0027).

Cabang faskes, konfigurasi non-rahasia per cabang, rujukan/transfer pasien antar cabang.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

BRANCH_KINDS = ("rumah_sakit", "klinik")
# Kunci konfigurasi non-rahasia; kredensial integrasi tetap lewat env (CLAUDE.md).
CONFIG_KEYS = ("timezone", "kode_ppk_bpjs", "satusehat_organization_id", "jam_operasional")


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


class Branch(Base):
    """Cabang faskes; tepat satu cabang induk (is_main) bila ada."""

    __tablename__ = "branches"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9]{2,16}$'", name="code_format"),
        CheckConstraint(_in("kind", BRANCH_KINDS), name="kind_valid"),
        CheckConstraint("status IN ('active', 'inactive')", name="status_valid"),
        CheckConstraint("NOT (is_main AND status = 'inactive')", name="main_active"),
        Index("uq_branches_main", "is_main", unique=True, postgresql_where=text("is_main")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    address: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(20))
    is_main: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(10), server_default=text("'active'"))
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    created_at: Mapped[datetime] = _now()


class BranchConfig(Base):
    """Nilai konfigurasi per cabang (kunci terdaftar)."""

    __tablename__ = "branch_configs"
    __table_args__ = (CheckConstraint(_in("key", CONFIG_KEYS), name="key_valid"),)

    branch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(500))
    updated_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    updated_at: Mapped[datetime] = _now()


class CrossBranchTransfer(Base):
    """Rujukan/transfer pasien dari satu cabang ke cabang lain."""

    __tablename__ = "cross_branch_transfers"
    __table_args__ = (
        CheckConstraint("from_branch_id <> to_branch_id", name="distinct_branches"),
        CheckConstraint(
            "(status = 'requested' AND decided_at IS NULL AND completed_at IS NULL) "
            "OR (status = 'accepted' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND completed_at IS NULL) "
            "OR (status = 'completed' AND decided_by IS NOT NULL AND decided_at IS NOT NULL "
            "AND completed_at IS NOT NULL) "
            "OR (status IN ('rejected', 'cancelled') AND decided_by IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_note IS NOT NULL AND completed_at IS NULL)",
            name="lifecycle",
        ),
        CheckConstraint(
            "status IN ('requested', 'accepted', 'completed', 'rejected', 'cancelled')",
            name="status_valid",
        ),
        Index("ix_cross_branch_transfers_status", "status", "requested_at"),
        Index("ix_cross_branch_transfers_patient", "patient_id"),
        Index("ix_cross_branch_transfers_destination_encounter_id", "destination_encounter_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    encounter_id: Mapped[uuid.UUID | None] = _fk("encounters.id", nullable=True)
    from_branch_id: Mapped[uuid.UUID] = _fk("branches.id")
    to_branch_id: Mapped[uuid.UUID] = _fk("branches.id")
    reason: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(10), server_default=text("'requested'"))
    requested_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    requested_at: Mapped[datetime] = _now()
    decided_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ADR-0034: kunjungan yang dibuat otomatis di cabang tujuan saat transfer selesai.
    destination_encounter_id: Mapped[uuid.UUID | None] = _fk("encounters.id", nullable=True)
