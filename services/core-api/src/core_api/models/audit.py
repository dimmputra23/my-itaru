"""Audit trail append-only dengan hash-chain (ADR-0010-a).

`id`, `occurred_at`, `prev_hash`, dan `hash` diisi trigger database, bukan aplikasi.
Tanpa FK ke staff_users: jejak audit harus tetap ada walau akun dihapus.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    LargeBinary,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actor_kind: Mapped[str] = mapped_column(String(16))
    actor_user_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    session_id: Mapped[Any | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str | None] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(128))
    outcome: Mapped[str] = mapped_column(String(16))
    ip: Mapped[str | None] = mapped_column(INET)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    prev_hash: Mapped[bytes] = mapped_column(LargeBinary)
    hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)

    __table_args__ = (
        Index("ix_audit_events_actor_user_id", "actor_user_id"),
        Index("ix_audit_events_resource", "resource_type", "resource_id"),
        Index("ix_audit_events_occurred_at", "occurred_at"),
        CheckConstraint("actor_kind IN ('staff', 'patient', 'system')", name="actor_kind_valid"),
        CheckConstraint(
            "actor_kind <> 'system' OR actor_user_id IS NULL", name="system_has_no_user"
        ),
        CheckConstraint("outcome IN ('success', 'denied', 'error')", name="outcome_valid"),
        CheckConstraint(r"action ~ '^[a-z0-9_]+(\.[a-z0-9_]+)+$'", name="action_format"),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="details_object"),
        CheckConstraint("octet_length(prev_hash) = 32", name="prev_hash_sha256"),
        CheckConstraint("octet_length(hash) = 32", name="hash_sha256"),
    )


class AuditRetentionSeal(Base):
    """Segel pangkas retensi (ADR-0035); append-only lewat trigger, diisi job retensi."""

    __tablename__ = "audit_retention_seals"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    sealed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_id: Mapped[int] = mapped_column(BigInteger)
    through_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    row_count: Mapped[int] = mapped_column(BigInteger)
    through_hash: Mapped[bytes] = mapped_column(LargeBinary)
    archive_sha256: Mapped[bytes] = mapped_column(LargeBinary)

    __table_args__ = (
        CheckConstraint("first_id <= through_id AND row_count > 0", name="range"),
        CheckConstraint("octet_length(through_hash) = 32", name="through_hash_sha256"),
        CheckConstraint("octet_length(archive_sha256) = 32", name="archive_sha256"),
    )
