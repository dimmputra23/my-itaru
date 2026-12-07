"""Domain 09 CSSD (ADR-0022): master set instrumen, siklus kemas-sterilisasi, distribusi steril.

Alur satu kemasan: packed → sterilizing → sterile/failed → distributed → returned. Kemasan steril
yang lewat kedaluwarsa ditutup `expired` saat set dikemas ulang. Rilis steril wajib indikator
kimia lulus dan indikator biologis tidak gagal. Data non-PHI; audit hanya id + status.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.models.cssd import SET_CODE_PATTERN, UNIT_PATTERN
from core_api.models.surgery import OPEN_STATUSES
from core_api.patients import Conn

CYCLE = "cssd.cycle.write"
DISTRIBUTE = "cssd.distribution.write"
OK_SCHEDULE = "ok.schedule.manage"
CSSD_READ = (CYCLE, DISTRIBUTE, OK_SCHEDULE)
CLOCK_SKEW = timedelta(minutes=5)
LIST_LIMIT = 200

router = APIRouter(tags=["cssd"])

SetCategory = Literal["bedah_umum", "obsgyn", "ortopedi", "mata", "tht", "gigi", "linen", "lainnya"]
SterilizeMethod = Literal["uap", "eto", "plasma", "panas_kering"]
CycleStatus = Literal[
    "packed", "sterilizing", "sterile", "failed", "distributed", "returned", "expired"
]
UnitCode = Annotated[str, Field(pattern=UNIT_PATTERN)]


def _now() -> datetime:
    return datetime.now(UTC)


def _at(value: datetime | None, not_before: datetime | None = None) -> datetime:
    at = value or _now()
    if at > _now() + CLOCK_SKEW:
        raise ApiError(422, "TIME_IN_FUTURE", "Waktu tidak boleh di masa depan.")
    if not_before is not None and at < not_before:
        raise ApiError(422, "TIME_ORDER_INVALID", "Waktu tidak boleh sebelum langkah sebelumnya.")
    return at


# ---------- master set ----------


class InstrumentSetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(pattern=SET_CODE_PATTERN)
    name: str = Field(min_length=1, max_length=120)
    category: SetCategory
    instrument_count: int = Field(ge=1, le=500)


class InstrumentSetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    instrument_count: int | None = Field(default=None, ge=1, le=500)
    is_active: bool | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "InstrumentSetUpdate":
        if self.name is None and self.instrument_count is None and self.is_active is None:
            raise ValueError("Tidak ada perubahan.")
        return self


class InstrumentSetView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    category: str
    instrument_count: int
    is_active: bool
    current_cycle_id: uuid.UUID | None
    current_status: str | None


_SET_SELECT = (
    "SELECT s.id, s.code, s.name, s.category, s.instrument_count, s.is_active, "
    "c.id AS current_cycle_id, c.status AS current_status FROM instrument_sets s "
    "LEFT JOIN sterilization_cycles c ON c.instrument_set_id = s.id "
    "AND c.status IN ('packed', 'sterilizing', 'sterile', 'distributed')"
)


def _load_set(conn: Connection, set_id: uuid.UUID) -> InstrumentSetView:
    row = conn.execute(text(f"{_SET_SELECT} WHERE s.id = :id"), {"id": set_id}).mappings()
    found = row.one_or_none()
    if found is None:
        raise ApiError(404, "INSTRUMENT_SET_NOT_FOUND", "Set instrumen tidak ditemukan.")
    return InstrumentSetView(**found)


@router.get("/api/v1/cssd/sets")
def list_instrument_sets(
    staff: Staff, conn: Conn, include_inactive: bool = False
) -> list[InstrumentSetView]:
    staff.require_any(*CSSD_READ)
    where = "" if include_inactive else " WHERE s.is_active"
    rows = conn.execute(text(f"{_SET_SELECT}{where} ORDER BY s.code")).mappings()
    return [InstrumentSetView(**r) for r in rows]


@router.post("/api/v1/cssd/sets", status_code=status.HTTP_201_CREATED)
def create_instrument_set(body: InstrumentSetCreate, staff: Staff, conn: Conn) -> InstrumentSetView:
    staff.require_any(CYCLE)
    try:
        with conn.begin_nested():
            new_id = conn.execute(
                text(
                    "INSERT INTO instrument_sets (code, name, category, instrument_count, "
                    "created_by) VALUES (:c, :n, :cat, :cnt, :by) RETURNING id"
                ),
                {
                    "c": body.code,
                    "n": body.name,
                    "cat": body.category,
                    "cnt": body.instrument_count,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "INSTRUMENT_SET_CODE_TAKEN", "Kode set sudah dipakai.") from exc
    audit.record(conn, staff, "cssd.set.create", ("instrument_set", str(new_id)), {})
    return _load_set(conn, new_id)


@router.patch("/api/v1/cssd/sets/{set_id}")
def update_instrument_set(
    set_id: uuid.UUID, body: InstrumentSetUpdate, staff: Staff, conn: Conn
) -> InstrumentSetView:
    staff.require_any(CYCLE)
    current = _load_set(conn, set_id)
    if body.is_active is False and current.current_cycle_id is not None:
        raise ApiError(409, "INSTRUMENT_SET_IN_CYCLE", "Set masih dalam siklus; selesaikan dulu.")
    conn.execute(
        text(
            "UPDATE instrument_sets SET name = COALESCE(:n, name), "
            "instrument_count = COALESCE(:cnt, instrument_count), "
            "is_active = COALESCE(:a, is_active) WHERE id = :id"
        ),
        {"n": body.name, "cnt": body.instrument_count, "a": body.is_active, "id": set_id},
    )
    audit.record(
        conn,
        staff,
        "cssd.set.update",
        ("instrument_set", str(set_id)),
        {"fields": sorted(body.model_dump(exclude_none=True))},
    )
    return _load_set(conn, set_id)


# ---------- siklus sterilisasi ----------


class CyclePack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument_set_id: uuid.UUID
    method: SterilizeMethod
    sterilizer_code: UnitCode
    load_no: int = Field(ge=1, le=9999)
    packed_at: AwareDatetime | None = None


class CycleStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    started_at: AwareDatetime | None = None


class CycleFinish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chemical_pass: bool
    biological_pass: bool | None = None
    shelf_life_days: int = Field(default=30, ge=1, le=365)
    finished_at: AwareDatetime | None = None


class SterilizationCycleView(BaseModel):
    id: uuid.UUID
    instrument_set_id: uuid.UUID
    set_code: str
    set_name: str
    method: str
    sterilizer_code: str
    load_no: int
    status: str
    packed_at: datetime
    packed_by_name: str
    started_at: datetime | None
    finished_at: datetime | None
    chemical_pass: bool | None
    biological_pass: bool | None
    expires_at: datetime | None
    is_expired: bool


_CYCLE_SELECT = (
    "SELECT c.id, c.instrument_set_id, s.code AS set_code, s.name AS set_name, c.method, "
    "c.sterilizer_code, c.load_no, c.status, c.packed_at, u.full_name AS packed_by_name, "
    "c.started_at, c.finished_at, c.chemical_pass, c.biological_pass, c.expires_at "
    "FROM sterilization_cycles c JOIN instrument_sets s ON s.id = c.instrument_set_id "
    "JOIN staff_users u ON u.id = c.packed_by"
)


def _cycle_view(row: RowMapping) -> SterilizationCycleView:
    expired = row["status"] == "sterile" and row["expires_at"] <= _now()
    return SterilizationCycleView(**row, is_expired=expired)


def _load_cycle(conn: Connection, cycle_id: uuid.UUID) -> SterilizationCycleView:
    row = conn.execute(text(f"{_CYCLE_SELECT} WHERE c.id = :id"), {"id": cycle_id}).mappings()
    return _cycle_view(row.one())


def _lock_cycle(conn: Connection, cycle_id: uuid.UUID, expected: str) -> RowMapping:
    row = (
        conn.execute(
            text("SELECT * FROM sterilization_cycles WHERE id = :id FOR UPDATE"),
            {"id": cycle_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "CYCLE_NOT_FOUND", "Siklus sterilisasi tidak ditemukan.")
    if row["status"] != expected:
        raise ApiError(409, "CYCLE_STATUS_INVALID", f"Siklus harus berstatus {expected}.")
    return row


@router.get("/api/v1/cssd/cycles")
def list_cycles(
    staff: Staff,
    conn: Conn,
    status_filter: Annotated[CycleStatus | None, Query(alias="status")] = None,
    instrument_set_id: uuid.UUID | None = None,
) -> list[SterilizationCycleView]:
    staff.require_any(*CSSD_READ)
    rows = conn.execute(
        text(
            f"{_CYCLE_SELECT} WHERE (CAST(:st AS text) IS NULL OR c.status = :st) "
            "AND (CAST(:sid AS uuid) IS NULL OR c.instrument_set_id = :sid) "
            f"ORDER BY c.packed_at DESC LIMIT {LIST_LIMIT}"
        ),
        {"st": status_filter, "sid": instrument_set_id},
    ).mappings()
    return [_cycle_view(r) for r in rows]


@router.post("/api/v1/cssd/cycles", status_code=status.HTTP_201_CREATED)
def pack_cycle(body: CyclePack, staff: Staff, conn: Conn) -> SterilizationCycleView:
    """Kemas set untuk disterilkan. Kemasan steril lama yang kedaluwarsa ditutup `expired`."""
    staff.require_any(CYCLE)
    active = conn.execute(
        text("SELECT is_active FROM instrument_sets WHERE id = :id FOR UPDATE"),
        {"id": body.instrument_set_id},
    ).scalar_one_or_none()
    if active is None:
        raise ApiError(404, "INSTRUMENT_SET_NOT_FOUND", "Set instrumen tidak ditemukan.")
    if not active:
        raise ApiError(409, "INSTRUMENT_SET_INACTIVE", "Set instrumen tidak aktif.")
    at = _at(body.packed_at)
    expired = conn.execute(
        text(
            "UPDATE sterilization_cycles SET status = 'expired' WHERE instrument_set_id = :s "
            "AND status = 'sterile' AND expires_at <= now() RETURNING id"
        ),
        {"s": body.instrument_set_id},
    ).scalar_one_or_none()
    try:
        with conn.begin_nested():
            new_id = conn.execute(
                text(
                    "INSERT INTO sterilization_cycles (instrument_set_id, method, "
                    "sterilizer_code, load_no, packed_at, packed_by) "
                    "VALUES (:s, :m, :sc, :ln, :at, :by) RETURNING id"
                ),
                {
                    "s": body.instrument_set_id,
                    "m": body.method,
                    "sc": body.sterilizer_code,
                    "ln": body.load_no,
                    "at": at,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(
            409, "INSTRUMENT_SET_IN_CYCLE", "Set masih dalam siklus yang belum selesai."
        ) from exc
    if expired is not None:
        audit.record(conn, staff, "cssd.cycle.expire", ("sterilization_cycle", str(expired)), {})
    audit.record(conn, staff, "cssd.cycle.pack", ("sterilization_cycle", str(new_id)), {})
    return _load_cycle(conn, new_id)


@router.post("/api/v1/cssd/cycles/{cycle_id}/start")
def start_cycle(
    cycle_id: uuid.UUID, body: CycleStart, staff: Staff, conn: Conn
) -> SterilizationCycleView:
    staff.require_any(CYCLE)
    row = _lock_cycle(conn, cycle_id, "packed")
    at = _at(body.started_at, row["packed_at"])
    conn.execute(
        text(
            "UPDATE sterilization_cycles SET status = 'sterilizing', started_at = :at, "
            "started_by = :by WHERE id = :id"
        ),
        {"at": at, "by": staff.user_id, "id": cycle_id},
    )
    audit.record(conn, staff, "cssd.cycle.start", ("sterilization_cycle", str(cycle_id)), {})
    return _load_cycle(conn, cycle_id)


@router.post("/api/v1/cssd/cycles/{cycle_id}/finish")
def finish_cycle(
    cycle_id: uuid.UUID, body: CycleFinish, staff: Staff, conn: Conn
) -> SterilizationCycleView:
    """Catat hasil indikator; lulus → `sterile` + kedaluwarsa, selain itu `failed`."""
    staff.require_any(CYCLE)
    row = _lock_cycle(conn, cycle_id, "sterilizing")
    at = _at(body.finished_at, row["started_at"])
    passed = body.chemical_pass and body.biological_pass is not False
    conn.execute(
        text(
            "UPDATE sterilization_cycles SET status = :st, finished_at = :at, finished_by = :by, "
            "chemical_pass = :cp, biological_pass = :bp, expires_at = :exp WHERE id = :id"
        ),
        {
            "st": "sterile" if passed else "failed",
            "at": at,
            "by": staff.user_id,
            "cp": body.chemical_pass,
            "bp": body.biological_pass,
            "exp": at + timedelta(days=body.shelf_life_days) if passed else None,
            "id": cycle_id,
        },
    )
    audit.record(
        conn,
        staff,
        "cssd.cycle.finish",
        ("sterilization_cycle", str(cycle_id)),
        {"passed": passed},
    )
    return _load_cycle(conn, cycle_id)


# ---------- distribusi ----------


class CssdDistributionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cycle_id: uuid.UUID
    destination_unit: UnitCode | None = None
    surgery_booking_id: uuid.UUID | None = None
    distributed_at: AwareDatetime | None = None


class CssdDistributionReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    returned_at: AwareDatetime | None = None


class CssdDistributionView(BaseModel):
    id: uuid.UUID
    cycle_id: uuid.UUID
    set_code: str
    set_name: str
    destination_unit: str
    surgery_booking_id: uuid.UUID | None
    booking_scheduled_start: datetime | None
    distributed_at: datetime
    distributed_by_name: str
    returned_at: datetime | None


_DIST_SELECT = (
    "SELECT d.id, d.cycle_id, s.code AS set_code, s.name AS set_name, d.destination_unit, "
    "d.surgery_booking_id, b.scheduled_start AS booking_scheduled_start, d.distributed_at, "
    "u.full_name AS distributed_by_name, d.returned_at FROM cssd_distributions d "
    "JOIN sterilization_cycles c ON c.id = d.cycle_id "
    "JOIN instrument_sets s ON s.id = c.instrument_set_id "
    "JOIN staff_users u ON u.id = d.distributed_by "
    "LEFT JOIN surgery_bookings b ON b.id = d.surgery_booking_id"
)


def _load_distribution(conn: Connection, dist_id: uuid.UUID) -> CssdDistributionView:
    row = conn.execute(text(f"{_DIST_SELECT} WHERE d.id = :id"), {"id": dist_id}).mappings()
    return CssdDistributionView(**row.one())


@router.get("/api/v1/cssd/distributions")
def list_distributions(
    staff: Staff,
    conn: Conn,
    open_only: bool = False,
    surgery_booking_id: uuid.UUID | None = None,
) -> list[CssdDistributionView]:
    staff.require_any(*CSSD_READ)
    rows = conn.execute(
        text(
            f"{_DIST_SELECT} WHERE (NOT :open OR d.returned_at IS NULL) "
            "AND (CAST(:b AS uuid) IS NULL OR d.surgery_booking_id = :b) "
            f"ORDER BY d.distributed_at DESC LIMIT {LIST_LIMIT}"
        ),
        {"open": open_only, "b": surgery_booking_id},
    ).mappings()
    return [CssdDistributionView(**r) for r in rows]


@router.post("/api/v1/cssd/distributions", status_code=status.HTTP_201_CREATED)
def distribute(body: CssdDistributionCreate, staff: Staff, conn: Conn) -> CssdDistributionView:
    """Serahkan kemasan steril yang belum kedaluwarsa ke unit/kamar operasi."""
    staff.require_any(DISTRIBUTE)
    cycle = _lock_cycle(conn, body.cycle_id, "sterile")
    at = _at(body.distributed_at, cycle["finished_at"])
    if cycle["expires_at"] <= at:
        raise ApiError(409, "CYCLE_EXPIRED", "Kemasan sudah kedaluwarsa; sterilkan ulang.")
    unit = body.destination_unit
    if body.surgery_booking_id is not None:
        booking = conn.execute(
            text("SELECT status, room_code FROM surgery_bookings WHERE id = :id"),
            {"id": body.surgery_booking_id},
        ).one_or_none()
        if booking is None:
            raise ApiError(404, "BOOKING_NOT_FOUND", "Booking operasi tidak ditemukan.")
        if booking.status not in OPEN_STATUSES:
            raise ApiError(409, "BOOKING_NOT_OPEN", "Booking operasi sudah selesai/dibatalkan.")
        unit = unit or booking.room_code
    if unit is None:
        raise ApiError(422, "DESTINATION_REQUIRED", "Unit tujuan wajib diisi.")
    new_id = conn.execute(
        text(
            "INSERT INTO cssd_distributions (cycle_id, destination_unit, surgery_booking_id, "
            "distributed_at, distributed_by) VALUES (:c, :u, :b, :at, :by) RETURNING id"
        ),
        {
            "c": body.cycle_id,
            "u": unit,
            "b": body.surgery_booking_id,
            "at": at,
            "by": staff.user_id,
        },
    ).scalar_one()
    conn.execute(
        text("UPDATE sterilization_cycles SET status = 'distributed' WHERE id = :id"),
        {"id": body.cycle_id},
    )
    audit.record(conn, staff, "cssd.distribute", ("cssd_distribution", str(new_id)), {})
    return _load_distribution(conn, new_id)


@router.post("/api/v1/cssd/distributions/{distribution_id}/return")
def return_distribution(
    distribution_id: uuid.UUID, body: CssdDistributionReturn, staff: Staff, conn: Conn
) -> CssdDistributionView:
    """Set kotor kembali ke CSSD; siklus ditutup dan set siap dikemas ulang."""
    staff.require_any(DISTRIBUTE)
    row = conn.execute(
        text(
            "SELECT cycle_id, distributed_at, returned_at FROM cssd_distributions "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": distribution_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "DISTRIBUTION_NOT_FOUND", "Distribusi tidak ditemukan.")
    if row.returned_at is not None:
        raise ApiError(409, "DISTRIBUTION_ALREADY_RETURNED", "Set sudah dikembalikan.")
    at = _at(body.returned_at, row.distributed_at)
    conn.execute(
        text("UPDATE cssd_distributions SET returned_at = :at, returned_by = :by WHERE id = :id"),
        {"at": at, "by": staff.user_id, "id": distribution_id},
    )
    conn.execute(
        text("UPDATE sterilization_cycles SET status = 'returned' WHERE id = :id"),
        {"id": row.cycle_id},
    )
    audit.record(conn, staff, "cssd.return", ("cssd_distribution", str(distribution_id)), {})
    return _load_distribution(conn, distribution_id)
