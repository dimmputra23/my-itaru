"""Domain 18 Disaster Recovery (PRD §7, ADR-0031).

Katalog jadwal pencadangan, arsip hasil job backup, dan log verifikasi restore. core-api tidak
menjalankan backup sendiri: job eksternal (pg_dump terenkripsi di host) melapor lewat API.
Tanpa PHI dan tanpa kredensial: lokasi penyimpanan hanya kode target, keterangan hanya kode.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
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

SCOPES = ("database", "files", "full")
FREQUENCIES = ("hourly", "daily", "weekly")
ARCHIVE_STATUSES = ("running", "completed", "failed")
RESTORE_RESULTS = ("passed", "failed")
CODE_RE = "^[A-Z0-9_]{1,64}$"


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def _code(col: str) -> str:
    return f"{col} IS NULL OR {col} ~ '{CODE_RE}'"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _by() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))


class BackupSchedule(Base):
    __tablename__ = "backup_schedules"
    __table_args__ = (
        CheckConstraint(_in("scope", SCOPES), name="scope_valid"),
        CheckConstraint(_in("frequency", FREQUENCIES), name="frequency_valid"),
        CheckConstraint("run_minute BETWEEN 0 AND 59", name="run_minute_valid"),
        CheckConstraint("run_hour IS NULL OR run_hour BETWEEN 0 AND 23", name="run_hour_valid"),
        CheckConstraint("weekday IS NULL OR weekday BETWEEN 1 AND 7", name="weekday_valid"),
        CheckConstraint(
            "(frequency = 'hourly' AND run_hour IS NULL AND weekday IS NULL) OR "
            "(frequency = 'daily' AND run_hour IS NOT NULL AND weekday IS NULL) OR "
            "(frequency = 'weekly' AND run_hour IS NOT NULL AND weekday IS NOT NULL)",
            name="timing_matches_frequency",
        ),
        CheckConstraint("retention_days BETWEEN 1 AND 3650", name="retention_valid"),
        CheckConstraint(f"target_code ~ '{CODE_RE}'", name="target_is_code"),
        CheckConstraint(f"code ~ '{CODE_RE}'", name="code_valid"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(16))
    frequency: Mapped[str] = mapped_column(String(16))
    run_minute: Mapped[int] = mapped_column(Integer)
    run_hour: Mapped[int | None] = mapped_column(Integer)
    weekday: Mapped[int | None] = mapped_column(Integer)
    retention_days: Mapped[int] = mapped_column(Integer)
    target_code: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _by()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class BackupArchive(Base):
    """Satu hasil job backup. `running` → `completed`/`failed` sekali; tidak dihapus."""

    __tablename__ = "backup_archives"
    __table_args__ = (
        CheckConstraint(_in("status", ARCHIVE_STATUSES), name="status_valid"),
        CheckConstraint(_code("error_code"), name="error_is_code"),
        CheckConstraint(f"target_code ~ '{CODE_RE}'", name="target_is_code"),
        CheckConstraint(
            "status <> 'completed' OR (is_encrypted AND size_bytes > 0 AND "
            "checksum_sha256 IS NOT NULL AND finished_at IS NOT NULL AND error_code IS NULL)",
            name="completed_complete",
        ),
        CheckConstraint(
            "status <> 'failed' OR (error_code IS NOT NULL AND finished_at IS NOT NULL)",
            name="failed_has_code",
        ),
        CheckConstraint("status <> 'running' OR finished_at IS NULL", name="running_open"),
        CheckConstraint(
            "checksum_sha256 IS NULL OR checksum_sha256 ~ '^[0-9a-f]{64}$'", name="checksum_hex"
        ),
        CheckConstraint("finished_at IS NULL OR finished_at >= started_at", name="finish_order"),
        Index("ix_backup_archives_schedule_started", "schedule_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("backup_schedules.id", ondelete="RESTRICT")
    )
    target_code: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'running'"))
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    is_encrypted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    error_code: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reported_by: Mapped[uuid.UUID] = _by()


class RestoreVerificationLog(Base):
    """Uji restore satu arsip (append-only)."""

    __tablename__ = "restore_verification_logs"
    __table_args__ = (
        CheckConstraint(_in("result", RESTORE_RESULTS), name="result_valid"),
        CheckConstraint(_code("error_code"), name="error_is_code"),
        CheckConstraint(
            "(result = 'passed' AND checksum_match AND error_code IS NULL) OR "
            "(result = 'failed' AND error_code IS NOT NULL)",
            name="result_consistent",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0", name="duration_nonneg"
        ),
        Index("ix_restore_verification_logs_archive", "archive_id", "verified_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    archive_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("backup_archives.id", ondelete="RESTRICT")
    )
    result: Mapped[str] = mapped_column(String(16))
    checksum_match: Mapped[bool] = mapped_column(Boolean)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime] = _now()
    verified_by: Mapped[uuid.UUID] = _by()
