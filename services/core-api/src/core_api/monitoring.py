"""Domain 16 System Monitoring (ADR-0029): kesehatan layanan, hardware bridge, laju error.

Baca = `command_center.read` (direksi) atau `admin.settings.manage`; tulis/ingest =
`admin.settings.manage`. Ingest lewat security-edge dengan identitas staf bertanda tangan
(ADR-0013), sama seperti endpoint lain. Data operasional tanpa PHI: keterangan hanya kode
(`^[A-Z0-9_]+$`), tidak ada teks bebas. Ingest tidak diaudit (volume tinggi, tanpa PHI);
jejaknya kolom `recorded_by`/`reported_by`.
"""

import time
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text

from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import Conn

MANAGE = "admin.settings.manage"
READ = ("command_center.read", MANAGE)
STALE_MINUTES = 5
CODE = r"^[A-Z0-9_]{1,64}$"

router = APIRouter(tags=["system-monitoring"])

Service = Literal["core-api", "security-edge", "wa-gateway", "web-core", "postgres"]
HealthStatus = Literal["up", "degraded", "down"]
BridgeKind = Literal[
    "printer_thermal", "printer_label", "barcode_scanner", "card_reader", "lainnya"
]
BridgeStatus = Literal["online", "error", "offline"]


class _MonIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HealthMetricView(BaseModel):
    id: uuid.UUID
    service: str
    status: str
    latency_ms: int | None
    detail_code: str | None
    checked_at: datetime


class HealthMetricCreate(_MonIn):
    service: Service
    status: HealthStatus
    latency_ms: int | None = Field(default=None, ge=0, le=600_000)
    detail_code: str | None = Field(default=None, pattern=CODE)


class BridgeView(BaseModel):
    device_code: str
    kind: str
    location: str
    status: str
    error_code: str | None
    last_seen_at: datetime
    is_stale: bool


class BridgeHeartbeat(_MonIn):
    kind: BridgeKind
    location: str = Field(min_length=1, max_length=100)
    status: BridgeStatus
    error_code: str | None = Field(default=None, pattern=CODE)


class ErrorRateView(BaseModel):
    service: str
    window_start: datetime
    window_minutes: int
    request_count: int
    error_count: int
    error_rate: float
    top_error_code: str | None


class ErrorRateCreate(_MonIn):
    service: Service
    window_start: AwareDatetime
    window_minutes: int = Field(ge=1, le=1440)
    request_count: int = Field(ge=0)
    error_count: int = Field(ge=0)
    top_error_code: str | None = Field(default=None, pattern=CODE)


class MonitoringOverview(BaseModel):
    services: list[HealthMetricView]
    bridges: list[BridgeView]
    error_rates: list[ErrorRateView]
    stale_after_minutes: int


_H_COLS = "id, service, status, latency_ms, detail_code, checked_at"
_B_SQL = (
    "SELECT device_code, kind, location, status, error_code, last_seen_at, "  # noqa: S608 - konstan
    f"last_seen_at < now() - interval '{STALE_MINUTES} minutes' AS is_stale "
    "FROM hardware_bridge_status"
)
_E_COLS = (
    "service, window_start, window_minutes, request_count, error_count, top_error_code, "
    "CASE WHEN request_count = 0 THEN 0 ELSE error_count::float / request_count END AS error_rate"
)
_E_SQL = (
    f"SELECT {_E_COLS} FROM error_rate_logs "  # noqa: S608 - konstan
    "WHERE window_start >= now() - make_interval(hours => :hours) "
    "AND (CAST(:service AS text) IS NULL OR service = :service) ORDER BY window_start DESC, service"
)


def _insert_health(conn: Conn, staff: Staff, body: HealthMetricCreate) -> HealthMetricView:
    row = (
        conn.execute(
            text(
                "INSERT INTO service_health_metrics "  # noqa: S608 - konstan
                "(service, status, latency_ms, detail_code, recorded_by) "
                f"VALUES (:s, :st, :l, :d, :by) RETURNING {_H_COLS}"
            ),
            {
                "s": body.service,
                "st": body.status,
                "l": body.latency_ms,
                "d": body.detail_code,
                "by": staff.user_id,
            },
        )
        .mappings()
        .one()
    )
    return HealthMetricView(**dict(row))


@router.get("/api/v1/monitoring/overview")
def overview(staff: Staff, conn: Conn) -> MonitoringOverview:
    """Snapshot terakhir per layanan, semua perangkat bridge, dan laju error 24 jam."""
    staff.require_any(*READ)
    services = conn.execute(
        text(
            f"SELECT DISTINCT ON (service) {_H_COLS} FROM service_health_metrics "  # noqa: S608 - konstan
            "ORDER BY service, checked_at DESC"
        )
    ).mappings()
    bridges = conn.execute(text(f"{_B_SQL} ORDER BY is_stale DESC, status, device_code"))
    rates = conn.execute(text(_E_SQL), {"hours": 24, "service": None})
    return MonitoringOverview(
        services=[HealthMetricView(**dict(r)) for r in services],
        bridges=[BridgeView(**dict(r)) for r in bridges.mappings()],
        error_rates=[ErrorRateView(**dict(r)) for r in rates.mappings()],
        stale_after_minutes=STALE_MINUTES,
    )


@router.get("/api/v1/monitoring/health-metrics")
def list_health(
    staff: Staff,
    conn: Conn,
    service: Annotated[Service | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[HealthMetricView]:
    staff.require_any(*READ)
    rows = conn.execute(
        text(
            f"SELECT {_H_COLS} FROM service_health_metrics "  # noqa: S608 - konstan
            "WHERE CAST(:s AS text) IS NULL OR service = :s ORDER BY checked_at DESC LIMIT :n"
        ),
        {"s": service, "n": limit},
    ).mappings()
    return [HealthMetricView(**dict(r)) for r in rows]


@router.post("/api/v1/monitoring/health-metrics", status_code=status.HTTP_201_CREATED)
def record_health(body: HealthMetricCreate, staff: Staff, conn: Conn) -> HealthMetricView:
    staff.require_any(MANAGE)
    return _insert_health(conn, staff, body)


@router.post("/api/v1/monitoring/health-metrics/probe", status_code=status.HTTP_201_CREATED)
def probe(staff: Staff, conn: Conn) -> list[HealthMetricView]:
    """Cek nyata dari core-api: round-trip `SELECT 1` ke PostgreSQL, dicatat untuk keduanya."""
    staff.require_any(MANAGE)
    start = time.perf_counter()
    conn.execute(text("SELECT 1"))
    latency = round((time.perf_counter() - start) * 1000)
    return [
        _insert_health(conn, staff, HealthMetricCreate(service=s, status="up", latency_ms=latency))
        for s in ("postgres", "core-api")
    ]


@router.get("/api/v1/monitoring/hardware-bridges")
def list_bridges(staff: Staff, conn: Conn) -> list[BridgeView]:
    staff.require_any(*READ)
    rows = conn.execute(text(f"{_B_SQL} ORDER BY device_code")).mappings()
    return [BridgeView(**dict(r)) for r in rows]


@router.put("/api/v1/monitoring/hardware-bridges/{device_code}")
def bridge_heartbeat(
    device_code: Annotated[str, Path(pattern=r"^[A-Z0-9-]{2,32}$")],
    body: BridgeHeartbeat,
    staff: Staff,
    conn: Conn,
) -> BridgeView:
    """Upsert status perangkat; `error_code` hanya boleh saat status `error`."""
    staff.require_any(MANAGE)
    if body.error_code and body.status != "error":
        raise ApiError(422, "BRIDGE_ERROR_CODE_NOT_ERROR", "Kode error hanya untuk status error.")
    conn.execute(
        text(
            "INSERT INTO hardware_bridge_status (device_code, kind, location, status, error_code, "
            "reported_by) VALUES (:c, :k, :loc, :st, :e, :by) ON CONFLICT (device_code) DO UPDATE "
            "SET kind = EXCLUDED.kind, location = EXCLUDED.location, status = EXCLUDED.status, "
            "error_code = EXCLUDED.error_code, reported_by = EXCLUDED.reported_by, "
            "last_seen_at = now()"
        ),
        {
            "c": device_code,
            "k": body.kind,
            "loc": body.location,
            "st": body.status,
            "e": body.error_code,
            "by": staff.user_id,
        },
    )
    row = conn.execute(text(f"{_B_SQL} WHERE device_code = :c"), {"c": device_code}).mappings()
    return BridgeView(**dict(row.one()))


@router.get("/api/v1/monitoring/error-rates")
def list_error_rates(
    staff: Staff,
    conn: Conn,
    service: Annotated[Service | None, Query()] = None,
    hours: Annotated[int, Query(ge=1, le=720)] = 24,
) -> list[ErrorRateView]:
    staff.require_any(*READ)
    rows = conn.execute(text(_E_SQL), {"hours": hours, "service": service}).mappings()
    return [ErrorRateView(**dict(r)) for r in rows]


@router.put("/api/v1/monitoring/error-rates")
def record_error_rate(body: ErrorRateCreate, staff: Staff, conn: Conn) -> ErrorRateView:
    """Upsert agregat per (layanan, awal jendela); kirim ulang jendela yang sama = timpa."""
    staff.require_any(MANAGE)
    if body.error_count > body.request_count:
        raise ApiError(422, "ERROR_RATE_INVALID", "Jumlah error melebihi jumlah request.")
    if body.window_start > datetime.now(UTC):
        raise ApiError(422, "ERROR_RATE_FUTURE_WINDOW", "Awal jendela tidak boleh di masa depan.")
    conn.execute(
        text(
            "INSERT INTO error_rate_logs (service, window_start, window_minutes, request_count, "
            "error_count, top_error_code, recorded_by) VALUES (:s, :w, :m, :r, :e, :t, :by) "
            "ON CONFLICT (service, window_start) DO UPDATE SET window_minutes = "
            "EXCLUDED.window_minutes, request_count = EXCLUDED.request_count, error_count = "
            "EXCLUDED.error_count, top_error_code = EXCLUDED.top_error_code, recorded_by = "
            "EXCLUDED.recorded_by, recorded_at = now()"
        ),
        {
            "s": body.service,
            "w": body.window_start,
            "m": body.window_minutes,
            "r": body.request_count,
            "e": body.error_count,
            "t": body.top_error_code,
            "by": staff.user_id,
        },
    )
    row = conn.execute(
        text(f"SELECT {_E_COLS} FROM error_rate_logs WHERE service = :s AND window_start = :w"),  # noqa: S608 - konstan
        {"s": body.service, "w": body.window_start},
    ).mappings()
    return ErrorRateView(**dict(row.one()))
