"""Domain 07 Kamar Operasi (ADR-0020): paket, booking + status intra-operasi, BMHP, laporan.

Bentrok kamar dicek di bawah advisory lock per kamar. BMHP memotong stok FEFO lewat
`pharmacy.move_stock` (kartu stok `surgery_use`/`surgery_return`). Narkotika lewat e-resep.
Audit hanya id, status, dan jumlah; nama tindakan, komplikasi, alasan batal tidak diaudit.
"""

import json
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit, branch_scope
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import SettingsDep, facility_today
from core_api.models.pharmacy import LOCATION_PATTERN
from core_api.models.surgery import OPEN_STATUSES, PACKAGE_CODE_PATTERN, ROOM_PATTERN
from core_api.patients import READ, Conn
from core_api.pharmacy import lock_batch, move_stock

ORDER = "order.ok.create"
SCHEDULE = "ok.schedule.manage"
PACKAGE = "ok.package.manage"
OK_READ = (READ, ORDER, SCHEDULE, PACKAGE)
LIST_LIMIT = 200
CLOCK_SKEW = timedelta(minutes=5)
CONSUMING = ("pre_op", "in_surgery", "recovery")

router = APIRouter(tags=["surgery"])

Anesthesia = Literal["umum", "regional", "lokal", "sedasi"]
Urgency = Literal["elektif", "cito"]
WoundClass = Literal["bersih", "bersih_terkontaminasi", "terkontaminasi", "kotor"]
Room = Annotated[str, Field(pattern=ROOM_PATTERN)]
Duration = Annotated[int, Field(ge=5, le=1440)]
Icd9 = Annotated[str, Field(min_length=1, max_length=8)]

# status tujuan → (status asal yang sah, kolom waktu)
TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "pre_op": (("scheduled",), "arrived_at"),
    "in_surgery": (("pre_op",), "incision_at"),
    "recovery": (("in_surgery",), "closure_at"),
    "completed": (("recovery",), "completed_at"),
    "cancelled": (("scheduled", "pre_op"), "cancelled_at"),
}
STEP_ORDER = ("arrived_at", "incision_at", "closure_at", "completed_at")


def _now() -> datetime:
    return datetime.now(UTC)


def _not_future(at: datetime) -> None:
    if at > _now() + CLOCK_SKEW:
        raise ApiError(422, "TIME_IN_FUTURE", "Waktu tidak boleh di masa depan.")


def _icd9_active(conn: Connection, code: str | None) -> None:
    if code is None:
        return
    ok = conn.execute(
        text("SELECT is_active FROM icd9cm_codes WHERE code = :c"), {"c": code}
    ).scalar_one_or_none()
    if not ok:
        raise ApiError(422, "ICD9_INVALID", "Kode ICD-9-CM tidak dikenal atau nonaktif.")


def _controlled() -> ApiError:
    return ApiError(409, "CONTROLLED_VIA_RX", "Narkotika/psikotropika diberikan lewat e-resep.")


# ---------- paket ----------


class PackageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: int = Field(ge=1, le=1000)


PackageItems = Annotated[list[PackageItem], Field(max_length=50)]


class PackageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(pattern=PACKAGE_CODE_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    icd9_code: Icd9 | None = None
    est_duration_min: Duration
    default_items: PackageItems = []


class PackageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    icd9_code: Icd9 | None = None
    est_duration_min: Duration | None = None
    default_items: PackageItems | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "PackageUpdate":
        if not self.model_fields_set:
            raise ValueError("tidak ada perubahan")
        for f in ("name", "est_duration_min", "default_items", "is_active"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} tidak boleh kosong")
        return self


class PackageItemView(BaseModel):
    item_id: uuid.UUID
    quantity: int
    code: str
    name: str
    uom: str


class PackageView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    icd9_code: str | None
    est_duration_min: int
    default_items: list[PackageItemView]
    is_active: bool


def _check_items(conn: Connection, items: list[PackageItem]) -> str:
    """Validasi BMHP bawaan paket; kembalikan JSON untuk kolom JSONB."""
    ids = [i.item_id for i in items]
    if len(ids) != len(set(ids)):
        raise ApiError(422, "DUPLICATE_ITEM", "Item yang sama tidak boleh dua kali.")
    rows = {
        r["id"]: r
        for r in conn.execute(
            text("SELECT id, is_active, controlled_class FROM items_catalog WHERE id = ANY(:ids)"),
            {"ids": ids},
        ).mappings()
    }
    for i in ids:
        r = rows.get(i)
        if r is None or not r["is_active"]:
            raise ApiError(422, "ITEM_INVALID", "Item tidak ditemukan atau nonaktif.")
        if r["controlled_class"] != "none":
            raise _controlled()
    return json.dumps([{"item_id": str(i.item_id), "quantity": i.quantity} for i in items])


_PACKAGE_SELECT = (
    "SELECT id, code, name, icd9_code, est_duration_min, default_items, is_active "
    "FROM surgery_packages"
)


def _package_views(conn: Connection, rows: list[RowMapping]) -> list[PackageView]:
    ids = list({uuid.UUID(i["item_id"]) for r in rows for i in r["default_items"]})
    info = {
        r["id"]: r
        for r in conn.execute(
            text("SELECT id, code, name, uom FROM items_catalog WHERE id = ANY(:ids)"),
            {"ids": ids},
        ).mappings()
    }
    out = []
    for r in rows:
        items = [
            PackageItemView(
                item_id=info[uuid.UUID(i["item_id"])]["id"],
                quantity=i["quantity"],
                code=info[uuid.UUID(i["item_id"])]["code"],
                name=info[uuid.UUID(i["item_id"])]["name"],
                uom=info[uuid.UUID(i["item_id"])]["uom"],
            )
            for i in r["default_items"]
        ]
        out.append(PackageView(**{**dict(r), "default_items": items}))
    return out


def _load_package(conn: Connection, package_id: uuid.UUID) -> PackageView:
    sql = f"{_PACKAGE_SELECT} WHERE id = :id"  # noqa: S608 - konstan
    rows = list(conn.execute(text(sql), {"id": package_id}).mappings())
    if not rows:
        raise ApiError(404, "PACKAGE_NOT_FOUND", "Paket operasi tidak ditemukan.")
    return _package_views(conn, rows)[0]


@router.post("/api/v1/ok/packages", status_code=status.HTTP_201_CREATED)
def create_package(body: PackageCreate, staff: Staff, conn: Conn) -> PackageView:
    staff.require_any(PACKAGE)
    _icd9_active(conn, body.icd9_code)
    items = _check_items(conn, body.default_items)
    taken = conn.execute(
        text("SELECT 1 FROM surgery_packages WHERE code = :c"), {"c": body.code}
    ).scalar_one_or_none()
    if taken:
        raise ApiError(409, "PACKAGE_CODE_TAKEN", "Kode paket sudah dipakai.")
    pid = conn.execute(
        text(
            "INSERT INTO surgery_packages (code, name, icd9_code, est_duration_min, default_items) "
            "VALUES (:c, :n, :icd, :d, CAST(:items AS jsonb)) RETURNING id"
        ),
        {
            "c": body.code,
            "n": body.name,
            "icd": body.icd9_code,
            "d": body.est_duration_min,
            "items": items,
        },
    ).scalar_one()
    audit.record(conn, staff, "ok.package.create", ("surgery_package", str(pid)), {})
    return _load_package(conn, pid)


@router.patch("/api/v1/ok/packages/{package_id}")
def update_package(
    package_id: uuid.UUID, body: PackageUpdate, staff: Staff, conn: Conn
) -> PackageView:
    staff.require_any(PACKAGE)
    _load_package(conn, package_id)
    changes = body.model_dump(include=body.model_fields_set)
    if "icd9_code" in changes:
        _icd9_active(conn, changes["icd9_code"])
    if "default_items" in changes:
        changes["default_items"] = _check_items(conn, body.default_items or [])
    sets = ", ".join(
        f"{k} = CAST(:{k} AS jsonb)" if k == "default_items" else f"{k} = :{k}" for k in changes
    )
    sql = f"UPDATE surgery_packages SET {sets} WHERE id = :id"  # noqa: S608 - kolom dari model
    conn.execute(text(sql), {**changes, "id": package_id})
    audit.record(
        conn,
        staff,
        "ok.package.update",
        ("surgery_package", str(package_id)),
        {"fields": sorted(changes)},
    )
    return _load_package(conn, package_id)


@router.get("/api/v1/ok/packages")
def list_packages(
    staff: Staff, conn: Conn, include_inactive: bool = False
) -> dict[str, list[PackageView]]:
    staff.require_any(*OK_READ)
    if include_inactive:
        staff.require_any(PACKAGE)
    sql = f"{_PACKAGE_SELECT} WHERE is_active OR :all ORDER BY name LIMIT :n"  # noqa: S608 - konstan
    rows = list(conn.execute(text(sql), {"all": include_inactive, "n": LIST_LIMIT}).mappings())
    return {"items": _package_views(conn, rows)}


# ---------- booking ----------


class BookingView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    package_id: uuid.UUID | None
    package_code: str | None
    procedure_name: str
    room_code: str
    scheduled_start: datetime
    duration_min: int
    surgeon_id: uuid.UUID
    surgeon_name: str
    anesthetist_id: uuid.UUID | None
    anesthetist_name: str | None
    anesthesia_type: str
    urgency: str
    status: str
    arrived_at: datetime | None
    incision_at: datetime | None
    closure_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_by: uuid.UUID
    has_report: bool


_BOOKING_SELECT = (
    "SELECT b.id, b.encounter_id, b.patient_id, pt.full_name AS patient_name, pt.mrn, "
    "b.package_id, pk.code AS package_code, b.procedure_name, b.room_code, b.scheduled_start, "
    "b.duration_min, b.surgeon_id, s.full_name AS surgeon_name, b.anesthetist_id, "
    "an.full_name AS anesthetist_name, b.anesthesia_type, b.urgency, b.status, b.arrived_at, "
    "b.incision_at, b.closure_at, b.completed_at, b.cancelled_at, b.cancel_reason, b.created_by, "
    "EXISTS (SELECT 1 FROM surgery_reports r WHERE r.booking_id = b.id) AS has_report "
    "FROM surgery_bookings b JOIN patients pt ON pt.id = b.patient_id "
    "JOIN staff_users s ON s.id = b.surgeon_id "
    "LEFT JOIN staff_users an ON an.id = b.anesthetist_id "
    "LEFT JOIN surgery_packages pk ON pk.id = b.package_id"
)


def load_booking(conn: Connection, booking_id: uuid.UUID) -> BookingView:
    sql = f"{_BOOKING_SELECT} WHERE b.id = :id"  # noqa: S608 - konstan
    row = conn.execute(text(sql), {"id": booking_id}).mappings().one_or_none()
    if row is None:
        raise ApiError(404, "BOOKING_NOT_FOUND", "Booking operasi tidak ditemukan.")
    return BookingView(**dict(row))


def _lock_booking(conn: Connection, booking_id: uuid.UUID) -> RowMapping:
    row = (
        conn.execute(
            text("SELECT * FROM surgery_bookings WHERE id = :id FOR UPDATE"), {"id": booking_id}
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "BOOKING_NOT_FOUND", "Booking operasi tidak ditemukan.")
    return row


def _active_staff(conn: Connection, staff_id: uuid.UUID | None, label: str) -> None:
    if staff_id is None:
        return
    ok = conn.execute(
        text("SELECT is_active FROM staff_users WHERE id = :id"), {"id": staff_id}
    ).scalar_one_or_none()
    if not ok:
        raise ApiError(422, "STAFF_INVALID", f"{label} tidak ditemukan atau nonaktif.")


def _room_free(
    conn: Connection, room: str, start: datetime, duration: int, exclude: uuid.UUID | None = None
) -> None:
    # Serialisasi per kamar: dua booking bersamaan tidak bisa sama-sama lolos cek bentrok.
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('ok_room:' || :r))"), {"r": room})
    clash = conn.execute(
        text(
            "SELECT 1 FROM surgery_bookings WHERE room_code = :r AND status = ANY(:open) "
            "AND (CAST(:ex AS uuid) IS NULL OR id <> :ex) AND scheduled_start < :end "
            "AND scheduled_start + make_interval(mins => duration_min) > :start LIMIT 1"
        ),
        {
            "r": room,
            "open": list(OPEN_STATUSES),
            "ex": exclude,
            "start": start,
            "end": start + timedelta(minutes=duration),
        },
    ).scalar_one_or_none()
    if clash:
        raise ApiError(409, "ROOM_CONFLICT", "Kamar operasi sudah terpakai pada rentang itu.")


def _require_actor(staff: Staff, b: RowMapping, *people: str) -> None:
    if SCHEDULE in staff.permissions or any(b[p] == staff.user_id for p in people):
        return
    raise ApiError(403, "FORBIDDEN", "Hanya petugas OK atau dokter terkait yang boleh mengubah.")


class BookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    package_id: uuid.UUID | None = None
    procedure_name: str | None = Field(default=None, min_length=1, max_length=200)
    room_code: Room
    scheduled_start: AwareDatetime
    duration_min: Duration | None = None
    surgeon_id: uuid.UUID
    anesthetist_id: uuid.UUID | None = None
    anesthesia_type: Anesthesia
    urgency: Urgency = "elektif"

    @model_validator(mode="after")
    def rules(self) -> "BookingCreate":
        if self.anesthetist_id is not None and self.anesthetist_id == self.surgeon_id:
            raise ValueError("dokter anestesi harus berbeda dari operator")
        if self.package_id is None and (self.procedure_name is None or self.duration_min is None):
            raise ValueError("tanpa paket, nama tindakan dan durasi wajib diisi")
        return self


@router.post("/api/v1/ok/bookings", status_code=status.HTTP_201_CREATED)
def create_booking(body: BookingCreate, staff: Staff, conn: Conn) -> BookingView:
    """Booking kamar operasi untuk kunjungan aktif; bentrok kamar → 409 ROOM_CONFLICT."""
    staff.require_any(ORDER, SCHEDULE)
    if encounter_status(conn, body.encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    procedure, duration = body.procedure_name, body.duration_min
    if body.package_id is not None:
        pkg = _load_package(conn, body.package_id)
        if not pkg.is_active:
            raise ApiError(409, "PACKAGE_INACTIVE", "Paket operasi nonaktif.")
        procedure = procedure or pkg.name
        duration = duration or pkg.est_duration_min
    _active_staff(conn, body.surgeon_id, "Operator")
    _active_staff(conn, body.anesthetist_id, "Dokter anestesi")
    _room_free(conn, body.room_code, body.scheduled_start, duration)
    patient_id = conn.execute(
        text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": body.encounter_id}
    ).scalar_one()
    bid = conn.execute(
        text(
            "INSERT INTO surgery_bookings (encounter_id, patient_id, package_id, procedure_name, "
            "room_code, scheduled_start, duration_min, surgeon_id, anesthetist_id, "
            "anesthesia_type, urgency, created_by) VALUES (:e, :p, :pk, :proc, :r, :start, :d, "
            ":s, :an, :at, :u, :by) RETURNING id"
        ),
        {
            "e": body.encounter_id,
            "p": patient_id,
            "pk": body.package_id,
            "proc": procedure,
            "r": body.room_code,
            "start": body.scheduled_start,
            "d": duration,
            "s": body.surgeon_id,
            "an": body.anesthetist_id,
            "at": body.anesthesia_type,
            "u": body.urgency,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "ok.booking.create", ("surgery_booking", str(bid)), {})
    return load_booking(conn, bid)


@router.get("/api/v1/ok/bookings")
def list_bookings(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    on: Annotated[date | None, Query(description="Tanggal jadwal (zona faskes)")] = None,
    room: Annotated[str | None, Query(pattern=ROOM_PATTERN)] = None,
) -> dict[str, list[BookingView]]:
    """Jadwal OK per hari (default hari ini), urut kamar dan jam; termasuk yang dibatalkan."""
    staff.require_any(*OK_READ)
    start = datetime.combine(
        on or facility_today(settings), time(0), ZoneInfo(settings.facility_timezone)
    )
    sql = (
        f"{_BOOKING_SELECT} WHERE b.scheduled_start >= :s AND b.scheduled_start < :e "  # noqa: S608 - konstan
        "AND (CAST(:r AS text) IS NULL OR b.room_code = :r) "
        "ORDER BY b.room_code, b.scheduled_start LIMIT :n"
    )
    rows = conn.execute(
        text(sql), {"s": start, "e": start + timedelta(days=1), "r": room, "n": LIST_LIMIT}
    ).mappings()
    return {"items": [BookingView(**dict(r)) for r in rows]}


@router.get("/api/v1/encounters/{encounter_id}/surgery-bookings")
def encounter_bookings(
    encounter_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[BookingView]]:
    staff.require_any(*OK_READ)
    encounter_status(conn, encounter_id)
    sql = f"{_BOOKING_SELECT} WHERE b.encounter_id = :e ORDER BY b.scheduled_start DESC"  # noqa: S608 - konstan
    rows = conn.execute(text(sql), {"e": encounter_id}).mappings()
    return {"items": [BookingView(**dict(r)) for r in rows]}


@router.get("/api/v1/ok/bookings/{booking_id}")
def get_booking(booking_id: uuid.UUID, staff: Staff, conn: Conn) -> BookingView:
    staff.require_any(*OK_READ)
    return load_booking(conn, booking_id)


class Reschedule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_code: Room | None = None
    scheduled_start: AwareDatetime | None = None
    duration_min: Duration | None = None
    anesthetist_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "Reschedule":
        if not self.model_fields_set:
            raise ValueError("tidak ada perubahan")
        for f in ("room_code", "scheduled_start", "duration_min"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} tidak boleh kosong")
        return self


@router.patch("/api/v1/ok/bookings/{booking_id}")
def reschedule(booking_id: uuid.UUID, body: Reschedule, staff: Staff, conn: Conn) -> BookingView:
    """Jadwal ulang/ganti kamar/anestesi selama masih `scheduled`."""
    staff.require_any(ORDER, SCHEDULE)
    b = _lock_booking(conn, booking_id)
    _require_actor(staff, b, "created_by", "surgeon_id")
    if b["status"] != "scheduled":
        raise ApiError(409, "BOOKING_STATE", "Booking hanya bisa dijadwal ulang saat terjadwal.")
    changes = body.model_dump(include=body.model_fields_set)
    if changes.get("anesthetist_id") is not None and changes["anesthetist_id"] == b["surgeon_id"]:
        raise ApiError(422, "ANESTHETIST_IS_SURGEON", "Dokter anestesi harus beda dari operator.")
    _active_staff(conn, changes.get("anesthetist_id"), "Dokter anestesi")
    merged = {**dict(b), **changes}
    _room_free(
        conn, merged["room_code"], merged["scheduled_start"], merged["duration_min"], booking_id
    )
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    sql = f"UPDATE surgery_bookings SET {sets} WHERE id = :id"  # noqa: S608 - kolom dari model
    conn.execute(text(sql), {**changes, "id": booking_id})
    audit.record(
        conn,
        staff,
        "ok.booking.reschedule",
        ("surgery_booking", str(booking_id)),
        {"fields": sorted(changes)},
    )
    return load_booking(conn, booking_id)


class BookingStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["pre_op", "in_surgery", "recovery", "completed", "cancelled"]
    at: AwareDatetime | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def reason_on_cancel(self) -> "BookingStatusChange":
        if (self.status == "cancelled") != (self.reason is not None):
            raise ValueError("alasan wajib (dan hanya) untuk pembatalan")
        return self


@router.post("/api/v1/ok/bookings/{booking_id}/status")
def change_status(
    booking_id: uuid.UUID, body: BookingStatusChange, staff: Staff, conn: Conn
) -> BookingView:
    """Status intra-operasi; `completed` wajib laporan operasi + Surgical Safety Checklist final."""
    staff.require_any(ORDER, SCHEDULE)
    b = _lock_booking(conn, booking_id)
    _require_actor(staff, b, "surgeon_id")
    allowed, column = TRANSITIONS[body.status]
    if b["status"] not in allowed:
        raise ApiError(409, "BOOKING_STATE", "Perubahan status tidak sah dari status saat ini.")
    at = body.at or _now()
    _not_future(at)
    previous = [b[c] for c in STEP_ORDER if b[c] is not None]
    if previous and at < max(previous):
        raise ApiError(422, "TIME_ORDER", "Waktu harus setelah tahap sebelumnya.")
    if body.status == "completed":
        report = conn.execute(
            text("SELECT 1 FROM surgery_reports WHERE booking_id = :id"), {"id": booking_id}
        ).scalar_one_or_none()
        if not report:
            raise ApiError(409, "REPORT_REQUIRED", "Laporan operasi belum dibuat.")
        checklist = conn.execute(
            text(
                "SELECT 1 FROM clinical_dossiers WHERE encounter_id = :e "
                "AND form_code = 'surgical_safety_checklist' AND finalized_at IS NOT NULL "
                "AND finalized_at >= :since LIMIT 1"
            ),
            {"e": b["encounter_id"], "since": b["arrived_at"]},
        ).scalar_one_or_none()
        if not checklist:
            raise ApiError(
                409, "CHECKLIST_REQUIRED", "Surgical Safety Checklist final operasi ini belum ada."
            )
    sql = (
        f"UPDATE surgery_bookings SET status = :s, {column} = :at, "  # noqa: S608 - kolom dari TRANSITIONS
        "cancel_reason = COALESCE(:reason, cancel_reason) WHERE id = :id"
    )
    conn.execute(text(sql), {"s": body.status, "at": at, "reason": body.reason, "id": booking_id})
    audit.record(
        conn,
        staff,
        "ok.booking.status",
        ("surgery_booking", str(booking_id)),
        {"from": b["status"], "to": body.status},
    )
    return load_booking(conn, booking_id)


# ---------- BMHP ----------


class ConsumableView(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    code: str
    name: str
    uom: str
    batch_id: uuid.UUID
    batch_no: str
    expires_on: date
    location: str
    kind: str
    quantity: int
    returned: int
    returns_id: uuid.UUID | None
    recorded_by_name: str
    created_at: datetime


_CONSUMABLE_SELECT = (
    "SELECT c.id, c.item_id, i.code, i.name, i.uom, c.batch_id, bt.batch_no, bt.expires_on, "
    "bt.location, c.kind, c.quantity, c.returns_id, u.full_name AS recorded_by_name, "
    "c.created_at, COALESCE((SELECT sum(r.quantity) FROM surgery_consumables r "
    "WHERE r.returns_id = c.id), 0) AS returned "
    "FROM surgery_consumables c JOIN items_catalog i ON i.id = c.item_id "
    "JOIN item_batches bt ON bt.id = c.batch_id JOIN staff_users u ON u.id = c.recorded_by"
)


def _consumables(conn: Connection, where: str, params: dict[str, object]) -> list[ConsumableView]:
    sql = f"{_CONSUMABLE_SELECT} WHERE {where} ORDER BY c.created_at, bt.expires_on, c.id"  # noqa: S608 - konstan
    return [ConsumableView(**dict(r)) for r in conn.execute(text(sql), params).mappings()]


def _consuming(conn: Connection, booking_id: uuid.UUID) -> None:
    b = _lock_booking(conn, booking_id)
    if b["status"] not in CONSUMING:
        raise ApiError(409, "BOOKING_STATE", "BMHP dicatat saat pasien di OK atau ruang pulih.")


class ConsumableUse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: int = Field(ge=1, le=10_000)
    location: str = Field(pattern=LOCATION_PATTERN)


@router.post("/api/v1/ok/bookings/{booking_id}/consumables", status_code=status.HTTP_201_CREATED)
def use_consumable(
    booking_id: uuid.UUID, body: ConsumableUse, staff: Staff, conn: Conn, settings: SettingsDep
) -> dict[str, list[ConsumableView]]:
    """Pakai obat/BMHP dari depo dengan FEFO (satu baris per batch); narkotika → 409."""
    staff.require_any(SCHEDULE)
    _consuming(conn, booking_id)
    item = conn.execute(
        text("SELECT name, is_active, controlled_class FROM items_catalog WHERE id = :id"),
        {"id": body.item_id},
    ).one_or_none()
    if item is None or not item.is_active:
        raise ApiError(422, "ITEM_INVALID", "Item tidak ditemukan atau nonaktif.")
    if item.controlled_class != "none":
        raise _controlled()
    batches = (
        conn.execute(
            text(
                "SELECT id, item_id, location, batch_no, expires_on, qty_on_hand "  # noqa: S608 - konstan
                "FROM item_batches WHERE item_id = :i AND location = :l AND qty_on_hand > 0 "
                f"AND {branch_scope.clause('branch_id')} "
                "AND expires_on > :today ORDER BY expires_on, batch_no FOR UPDATE"
            ),
            {
                "i": body.item_id,
                "l": body.location,
                "today": facility_today(settings),
                "scope_branch": branch_scope.staff_branch(conn, staff),
            },
        )
        .mappings()
        .all()
    )
    if sum(b["qty_on_hand"] for b in batches) < body.quantity:
        raise ApiError(
            409, "INSUFFICIENT_STOCK", f"Stok {item.name} di {body.location} tidak mencukupi."
        )
    remaining, created = body.quantity, []
    for batch in batches:
        if remaining == 0:
            break
        take = min(remaining, batch["qty_on_hand"])
        cid = conn.execute(
            text(
                "INSERT INTO surgery_consumables (booking_id, item_id, batch_id, kind, quantity, "
                "recorded_by) VALUES (:b, :i, :bt, 'use', :q, :by) RETURNING id"
            ),
            {"b": booking_id, "i": body.item_id, "bt": batch["id"], "q": take, "by": staff.user_id},
        ).scalar_one()
        move_stock(conn, batch, -take, "surgery_use", staff, surgery_consumable_id=cid)
        created.append(cid)
        remaining -= take
    audit.record(
        conn,
        staff,
        "ok.consumable.use",
        ("surgery_booking", str(booking_id)),
        {"rows": len(created), "quantity": body.quantity},
    )
    return {"items": _consumables(conn, "c.id = ANY(:ids)", {"ids": created})}


class ConsumableReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=10_000)


@router.post(
    "/api/v1/ok/bookings/{booking_id}/consumables/{consumable_id}/return",
    status_code=status.HTTP_201_CREATED,
)
def return_consumable(
    booking_id: uuid.UUID,
    consumable_id: uuid.UUID,
    body: ConsumableReturn,
    staff: Staff,
    conn: Conn,
) -> ConsumableView:
    """Kembalikan BMHP tak terpakai ke batch asalnya (maks sisa yang belum dikembalikan)."""
    staff.require_any(SCHEDULE)
    _consuming(conn, booking_id)
    use = conn.execute(
        text(
            "SELECT id, item_id, batch_id, quantity FROM surgery_consumables "
            "WHERE id = :id AND booking_id = :b AND kind = 'use' FOR UPDATE"
        ),
        {"id": consumable_id, "b": booking_id},
    ).one_or_none()
    if use is None:
        raise ApiError(404, "CONSUMABLE_NOT_FOUND", "Pemakaian BMHP tidak ditemukan.")
    returned = conn.execute(
        text("SELECT COALESCE(sum(quantity), 0) FROM surgery_consumables WHERE returns_id = :id"),
        {"id": consumable_id},
    ).scalar_one()
    if body.quantity > use.quantity - returned:
        raise ApiError(409, "RETURN_EXCEEDS_USE", "Jumlah kembali melebihi sisa pemakaian.")
    batch = lock_batch(conn, use.batch_id)
    cid = conn.execute(
        text(
            "INSERT INTO surgery_consumables (booking_id, item_id, batch_id, kind, quantity, "
            "returns_id, recorded_by) VALUES (:b, :i, :bt, 'return', :q, :r, :by) RETURNING id"
        ),
        {
            "b": booking_id,
            "i": use.item_id,
            "bt": use.batch_id,
            "q": body.quantity,
            "r": consumable_id,
            "by": staff.user_id,
        },
    ).scalar_one()
    move_stock(conn, batch, body.quantity, "surgery_return", staff, surgery_consumable_id=cid)
    audit.record(
        conn,
        staff,
        "ok.consumable.return",
        ("surgery_booking", str(booking_id)),
        {"quantity": body.quantity},
    )
    return _consumables(conn, "c.id = :id", {"id": cid})[0]


@router.get("/api/v1/ok/bookings/{booking_id}/consumables")
def list_consumables(
    booking_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[ConsumableView]]:
    staff.require_any(*OK_READ)
    load_booking(conn, booking_id)
    return {"items": _consumables(conn, "c.booking_id = :b", {"b": booking_id})}


# ---------- laporan ----------


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    procedure_icd9: Icd9
    wound_class: WoundClass
    blood_loss_ml: int = Field(ge=0, le=50_000)
    specimen_pa: bool
    complications: str | None = Field(default=None, max_length=1000)
    report_dossier_id: uuid.UUID


class ReportView(BaseModel):
    id: uuid.UUID
    booking_id: uuid.UUID
    procedure_icd9: str
    procedure_display: str
    wound_class: str
    blood_loss_ml: int
    specimen_pa: bool
    complications: str | None
    report_dossier_id: uuid.UUID
    author_name: str
    created_at: datetime


def _load_report(conn: Connection, booking_id: uuid.UUID) -> ReportView:
    row = (
        conn.execute(
            text(
                "SELECT r.id, r.booking_id, r.procedure_icd9, c.display AS procedure_display, "
                "r.wound_class, r.blood_loss_ml, r.specimen_pa, r.complications, "
                "r.report_dossier_id, u.full_name AS author_name, r.created_at "
                "FROM surgery_reports r JOIN icd9cm_codes c ON c.code = r.procedure_icd9 "
                "JOIN staff_users u ON u.id = r.author_id WHERE r.booking_id = :b"
            ),
            {"b": booking_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "REPORT_NOT_FOUND", "Laporan operasi belum dibuat.")
    return ReportView(**dict(row))


@router.post("/api/v1/ok/bookings/{booking_id}/report", status_code=status.HTTP_201_CREATED)
def create_report(
    booking_id: uuid.UUID, body: ReportCreate, staff: Staff, conn: Conn
) -> ReportView:
    """Laporan operasi terstruktur oleh operator; narasi = dossier `laporan_operasi` final."""
    staff.require_any(ORDER)
    b = _lock_booking(conn, booking_id)
    if b["surgeon_id"] != staff.user_id:
        raise ApiError(403, "NOT_SURGEON", "Laporan operasi hanya oleh operator booking ini.")
    if b["status"] not in ("in_surgery", "recovery"):
        raise ApiError(409, "BOOKING_STATE", "Laporan dibuat saat operasi atau di ruang pulih.")
    exists = conn.execute(
        text("SELECT 1 FROM surgery_reports WHERE booking_id = :b"), {"b": booking_id}
    ).scalar_one_or_none()
    if exists:
        raise ApiError(409, "REPORT_EXISTS", "Laporan operasi sudah ada; koreksi lewat addendum.")
    _icd9_active(conn, body.procedure_icd9)
    dossier = conn.execute(
        text(
            "SELECT encounter_id, form_code, finalized_at, "
            "EXISTS (SELECT 1 FROM surgery_reports r WHERE r.report_dossier_id = d.id) AS used "
            "FROM clinical_dossiers d WHERE id = :id"
        ),
        {"id": body.report_dossier_id},
    ).one_or_none()
    if (
        dossier is None
        or dossier.encounter_id != b["encounter_id"]
        or dossier.form_code != "laporan_operasi"
        or dossier.finalized_at is None
        or dossier.used
    ):
        raise ApiError(
            409,
            "REPORT_DOSSIER_INVALID",
            "Rujuk form Laporan Operasi final di kunjungan ini yang belum dipakai.",
        )
    rid = conn.execute(
        text(
            "INSERT INTO surgery_reports (booking_id, procedure_icd9, wound_class, blood_loss_ml, "
            "specimen_pa, complications, report_dossier_id, author_id) VALUES (:b, :c, :w, :bl, "
            ":pa, :comp, :d, :by) RETURNING id"
        ),
        {
            "b": booking_id,
            "c": body.procedure_icd9,
            "w": body.wound_class,
            "bl": body.blood_loss_ml,
            "pa": body.specimen_pa,
            "comp": body.complications,
            "d": body.report_dossier_id,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "ok.report.create", ("surgery_report", str(rid)), {})
    return _load_report(conn, booking_id)


@router.get("/api/v1/ok/bookings/{booking_id}/report")
def get_report(booking_id: uuid.UUID, staff: Staff, conn: Conn) -> ReportView:
    staff.require_any(*OK_READ)
    load_booking(conn, booking_id)
    return _load_report(conn, booking_id)
