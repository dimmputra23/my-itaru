"""Domain 16 System Monitoring (PRD §7, ADR-0029).

Data operasional tanpa PHI: snapshot kesehatan layanan, status perangkat hardware bridge, dan
agregat laju error per jendela waktu. Kolom keterangan hanya berupa kode (`^[A-Z0-9_]+$`),
bukan teks bebas, sehingga pesan error yang memuat No. RM/NIK/nama tidak bisa tersimpan.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

SERVICES = ("core-api", "security-edge", "wa-gateway", "web-core", "postgres")
HEALTH_STATUSES = ("up", "degraded", "down")
BRIDGE_KINDS = ("printer_thermal", "printer_label", "barcode_scanner", "card_reader", "lainnya")
BRIDGE_STATUSES = ("online", "error", "offline")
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


class ServiceHealthMetric(Base):
    """Satu snapshot kesehatan layanan (append-only)."""

    __tablename__ = "service_health_metrics"
    __table_args__ = (
        CheckConstraint(_in("service", SERVICES), name="service_valid"),
        CheckConstraint(_in("status", HEALTH_STATUSES), name="status_valid"),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_nonneg"),
        CheckConstraint(_code("detail_code"), name="detail_is_code"),
        Index("ix_service_health_metrics_service_time", "service", "checked_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    service: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    detail_code: Mapped[str | None] = mapped_column(String(64))
    checked_at: Mapped[datetime] = _now()
    recorded_by: Mapped[uuid.UUID] = _by()


class HardwareBridgeStatus(Base):
    """Status terakhir satu perangkat di Local Hardware Bridge (upsert per heartbeat)."""

    __tablename__ = "hardware_bridge_status"
    __table_args__ = (
        CheckConstraint("device_code ~ '^[A-Z0-9-]{2,32}$'", name="device_code_format"),
        CheckConstraint(_in("kind", BRIDGE_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", BRIDGE_STATUSES), name="status_valid"),
        CheckConstraint(_code("error_code"), name="error_is_code"),
        CheckConstraint("status = 'error' OR error_code IS NULL", name="error_only_on_error"),
        Index("uq_hardware_bridge_status_device", "device_code", unique=True),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    device_code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(10))
    error_code: Mapped[str | None] = mapped_column(String(64))
    last_seen_at: Mapped[datetime] = _now()
    reported_by: Mapped[uuid.UUID] = _by()


class ErrorRateLog(Base):
    """Agregat request/error satu layanan per jendela waktu (upsert per layanan+awal jendela)."""

    __tablename__ = "error_rate_logs"
    __table_args__ = (
        CheckConstraint(_in("service", SERVICES), name="service_valid"),
        CheckConstraint("window_minutes BETWEEN 1 AND 1440", name="window_range"),
        CheckConstraint("request_count >= 0", name="requests_nonneg"),
        CheckConstraint("error_count BETWEEN 0 AND request_count", name="errors_le_requests"),
        CheckConstraint(_code("top_error_code"), name="top_error_is_code"),
        Index("uq_error_rate_logs_window", "service", "window_start", unique=True),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    service: Mapped[str] = mapped_column(String(20))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_minutes: Mapped[int] = mapped_column(Integer)
    request_count: Mapped[int] = mapped_column(Integer)
    error_count: Mapped[int] = mapped_column(Integer)
    top_error_code: Mapped[str | None] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = _now()
    recorded_by: Mapped[uuid.UUID] = _by()
