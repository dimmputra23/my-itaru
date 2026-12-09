"""SDM domain 04 (ADR-0017): pegawai, direktori, STR/SIP, jadwal praktik dokter.

Audit hanya id/status; kontak, nomor STR/SIP, dan alasan cuti tidak masuk audit details.
"""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from core_api import audit, branch_scope
from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff, StaffContext
from core_api.errors import ApiError
from core_api.models.hr import UNIT_PATTERN
from core_api.patients import Conn

router = APIRouter(tags=["hr"])

MANAGE = "hr.employee.manage"
LEAVE_APPROVE = "hr.leave.approve"
SWAP_APPROVE = "hr.shift_swap.approve"
LIST_LIMIT = 100
SettingsDep = Annotated[Settings, Depends(get_settings)]

Profession = Literal["medis", "keperawatan", "kebidanan", "farmasi", "penunjang", "non_medis"]
Unit = Annotated[str, Field(pattern=UNIT_PATTERN)]
Short = Annotated[str, Field(min_length=1, max_length=128)]
DocNo = Annotated[str, Field(min_length=1, max_length=64)]


# ---------- helper bersama (dipakai hr_duty, hr_attendance) ----------


def facility_today(settings: Settings) -> date:
    """Tanggal kalender di zona faskes (ADR-0017), bukan zona server/DB."""
    return datetime.now(ZoneInfo(settings.facility_timezone)).date()


def staff_today(conn: Connection, staff: StaffContext, settings: Settings) -> date:
    """Tanggal kalender di zona cabang staf (ADR-0034); faskes tunggal = FACILITY_TIMEZONE."""
    return datetime.now(branch_scope.staff_zone(conn, staff, settings)).date()


def my_employee(conn: Connection, staff: StaffContext) -> RowMapping:
    """Pegawai aktif milik akun staf ini; 403 bila akun belum ditautkan."""
    row = (
        conn.execute(
            text("SELECT id, unit FROM employees WHERE staff_user_id = :u AND is_active"),
            {"u": staff.user_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(403, "EMPLOYEE_NOT_LINKED", "Akun ini belum tertaut ke data pegawai aktif.")
    return row


def approver_unit(conn: Connection, staff: StaffContext) -> str | None:
    """Unit pegawai milik approver (lingkup Kepala Unit, ADR-0008)."""
    return conn.execute(
        text("SELECT unit FROM employees WHERE staff_user_id = :u AND is_active"),
        {"u": staff.user_id},
    ).scalar_one_or_none()


def require_unit_scope(conn: Connection, staff: StaffContext, unit: str, perm: str) -> None:
    """`hr.employee.manage` semua unit; `perm` (Kepala Unit) hanya unitnya sendiri."""
    if MANAGE in staff.permissions:
        return
    staff.require_any(perm)
    if approver_unit(conn, staff) != unit:
        raise ApiError(403, "OUT_OF_UNIT", "Hanya untuk pegawai di unit Anda.")


def checked(conn: Connection, sql: str, params: dict, code: str, message: str) -> RowMapping:
    """Tulis dalam savepoint; pelanggaran unik/constraint jadi 409 tanpa membocorkan input."""
    try:
        with conn.begin_nested():
            return conn.execute(text(sql), params).mappings().one()
    except IntegrityError as exc:
        raise ApiError(409, code, message) from exc


# ---------- pegawai ----------

EMPLOYEE_COLS = (
    "id, staff_user_id, branch_id, employee_no, full_name, unit, position, profession, "
    "is_active, hired_on, work_phone, work_email, str_number, str_expires_on, sip_number, "
    "sip_expires_on"
)
EMPLOYEE_BY_ID = f"SELECT {EMPLOYEE_COLS} FROM employees WHERE id = :id"  # noqa: S608 - konstan
DIRECTORY_COLS = (
    "id, employee_no, full_name, unit, position, profession, is_active, work_phone, work_email, "
    "staff_user_id, branch_id"
)


class EmployeeBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    unit: Unit | None = None
    position: Short | None = None
    profession: Profession | None = None
    is_active: bool | None = None
    hired_on: date | None = None
    work_phone: Annotated[str, Field(pattern=r"^\+?[0-9]{6,20}$")] | None = None
    work_email: (
        Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)] | None
    ) = None
    str_number: DocNo | None = None
    str_expires_on: date | None = None
    sip_number: DocNo | None = None
    sip_expires_on: date | None = None
    staff_user_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class EmployeeCreate(EmployeeBase):
    employee_no: Annotated[str, Field(pattern=r"^[A-Za-z0-9./-]{1,32}$")]
    full_name: Annotated[str, Field(min_length=1, max_length=200)]
    unit: Unit
    position: Short
    profession: Profession


class EmployeeUpdate(EmployeeBase):
    @model_validator(mode="after")
    def _not_empty(self) -> "EmployeeUpdate":
        if not self.model_fields_set:
            raise ValueError("minimal satu kolom diubah")
        required = {"full_name", "unit", "position", "profession", "is_active"}
        if any(getattr(self, f) is None for f in required & self.model_fields_set):
            raise ValueError("kolom wajib tidak boleh dikosongkan")
        return self


class DirectoryEntry(BaseModel):
    id: uuid.UUID
    employee_no: str
    full_name: str
    unit: str
    position: str
    profession: str
    is_active: bool
    work_phone: str | None
    work_email: str | None
    staff_user_id: uuid.UUID | None
    branch_id: uuid.UUID | None


class EmployeeView(DirectoryEntry):
    staff_user_id: uuid.UUID | None
    hired_on: date | None
    str_number: str | None
    str_expires_on: date | None
    sip_number: str | None
    sip_expires_on: date | None


class CredentialAlert(BaseModel):
    employee_id: uuid.UUID
    full_name: str
    unit: str
    document: Literal["STR", "SIP"]
    expires_on: date
    expired: bool


def _employee(
    conn: Connection, employee_id: uuid.UUID, scope: uuid.UUID | None = None
) -> EmployeeView:
    row = conn.execute(text(EMPLOYEE_BY_ID), {"id": employee_id}).mappings().one_or_none()
    if row is None or not branch_scope.visible(scope, row["branch_id"]):
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Pegawai tidak ditemukan.")
    return EmployeeView(**dict(row))


def _check_staff(conn: Connection, staff_user_id: uuid.UUID | None) -> None:
    if staff_user_id is not None and (
        conn.execute(
            text("SELECT 1 FROM staff_users WHERE id = :id"), {"id": staff_user_id}
        ).one_or_none()
        is None
    ):
        raise ApiError(404, "STAFF_NOT_FOUND", "Akun staf tidak ditemukan.")


_DUP = ("EMPLOYEE_CONFLICT", "Nomor pegawai atau akun staf sudah dipakai, atau data tidak valid.")


@router.post("/api/v1/hr/employees", status_code=status.HTTP_201_CREATED)
def create_employee(body: EmployeeCreate, staff: Staff, conn: Conn) -> EmployeeView:
    staff.require_any(MANAGE)
    _check_staff(conn, body.staff_user_id)
    values = body.model_dump(exclude_none=True)
    branch = branch_scope.assign(conn, branch_scope.staff_branch(conn, staff), body.branch_id)
    if branch is not None:
        values["branch_id"] = branch
    cols = ", ".join(values)
    row = checked(
        conn,
        f"INSERT INTO employees ({cols}) VALUES ({', '.join(':' + c for c in values)}) "  # noqa: S608 - nama kolom dari model
        f"RETURNING {EMPLOYEE_COLS}",
        values,
        *_DUP,
    )
    audit.record(conn, staff, "hr.employee.create", ("employee", str(row["id"])))
    return EmployeeView(**dict(row))


@router.patch("/api/v1/hr/employees/{employee_id}")
def update_employee(
    employee_id: uuid.UUID, body: EmployeeUpdate, staff: Staff, conn: Conn
) -> EmployeeView:
    staff.require_any(MANAGE)
    scope = branch_scope.staff_branch(conn, staff)
    _employee(conn, employee_id, scope)
    values = body.model_dump(include=body.model_fields_set)
    if "branch_id" in values:
        if values["branch_id"] is None and scope is not None:
            raise ApiError(403, "BRANCH_FORBIDDEN", "Anda hanya dapat mengelola data cabang Anda.")
        values["branch_id"] = branch_scope.assign(conn, scope, values["branch_id"])
    if "staff_user_id" in values:
        _check_staff(conn, values["staff_user_id"])
    sets = ", ".join(f"{c} = :{c}" for c in values)
    row = checked(
        conn,
        f"UPDATE employees SET {sets}, updated_at = now() WHERE id = :id RETURNING {EMPLOYEE_COLS}",  # noqa: S608 - nama kolom dari model
        {**values, "id": employee_id},
        *_DUP,
    )
    audit.record(
        conn,
        staff,
        "hr.employee.update",
        ("employee", str(employee_id)),
        {"fields": sorted(values)},
    )
    return EmployeeView(**dict(row))


@router.get("/api/v1/hr/employees")
def employee_directory(
    staff: Staff,
    conn: Conn,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    unit: Annotated[str | None, Query(pattern=UNIT_PATTERN)] = None,
    include_inactive: bool = False,
) -> dict[str, list[DirectoryEntry]]:
    """Direktori internal (EMP-04): semua staf terautentikasi, tanpa STR/SIP."""
    if include_inactive:
        staff.require_any(MANAGE)
    clauses = ["(:all OR is_active)", branch_scope.clause("branch_id")]
    params: dict[str, object] = {
        "all": include_inactive,
        "n": LIST_LIMIT,
        "scope_branch": branch_scope.staff_branch(conn, staff),
    }
    if q:
        clauses.append("(full_name ILIKE :q OR employee_no ILIKE :q OR position ILIKE :q)")
        params["q"] = "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    if unit:
        clauses.append("unit = :unit")
        params["unit"] = unit
    rows = conn.execute(
        text(
            f"SELECT {DIRECTORY_COLS} FROM employees WHERE {' AND '.join(clauses)} "  # noqa: S608 - klausa konstan
            "ORDER BY full_name LIMIT :n"
        ),
        params,
    ).mappings()
    return {"items": [DirectoryEntry(**dict(r)) for r in rows]}


@router.get("/api/v1/hr/employees/{employee_id}")
def read_employee(employee_id: uuid.UUID, staff: Staff, conn: Conn) -> EmployeeView:
    staff.require_any(MANAGE)
    return _employee(conn, employee_id, branch_scope.staff_branch(conn, staff))


@router.get("/api/v1/hr/me")
def read_me(staff: Staff, conn: Conn) -> EmployeeView:
    return _employee(conn, my_employee(conn, staff)["id"])


@router.get("/api/v1/hr/credentials/expiring")
def expiring_credentials(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    days: Annotated[int, Query(ge=1, le=365)] = 90,
) -> dict[str, list[CredentialAlert]]:
    """STR/SIP pegawai aktif yang sudah atau akan kedaluwarsa dalam `days` hari (EMP-04)."""
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            "SELECT employee_id, full_name, unit, document, expires_on, "
            "expires_on < :today AS expired FROM ("
            " SELECT id AS employee_id, full_name, unit, 'STR' AS document, "
            "  str_expires_on AS expires_on FROM employees WHERE is_active"
            " UNION ALL"
            " SELECT id, full_name, unit, 'SIP', sip_expires_on FROM employees WHERE is_active"
            ") d WHERE expires_on IS NOT NULL AND expires_on <= :until "
            "ORDER BY expires_on LIMIT :n"
        ),
        {
            "today": (t := staff_today(conn, staff, settings)),
            "until": t + timedelta(days=days),
            "n": LIST_LIMIT,
        },
    ).mappings()
    return {"items": [CredentialAlert(**dict(r)) for r in rows]}


# ---------- jadwal praktik dokter ----------


class ScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    clinic_id: uuid.UUID
    weekday: Annotated[int, Field(ge=1, le=7)]
    start_time: time
    end_time: time
    quota: Annotated[int, Field(ge=1, le=500)] | None = None
    valid_from: date
    valid_until: date | None = None

    @model_validator(mode="after")
    def _order(self) -> "ScheduleCreate":
        if self.end_time <= self.start_time:
            raise ValueError("jam selesai harus setelah jam mulai")
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise ValueError("berlaku sampai harus setelah berlaku dari")
        return self


class ScheduleView(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    doctor_name: str
    clinic_id: uuid.UUID
    clinic_name: str
    weekday: int
    start_time: time
    end_time: time
    quota: int | None
    valid_from: date
    valid_until: date | None


SCHEDULE_SELECT = (
    "SELECT s.id, s.employee_id, e.full_name AS doctor_name, s.clinic_id, c.name AS clinic_name, "
    "s.weekday, s.start_time, s.end_time, s.quota, s.valid_from, s.valid_until "
    "FROM doctor_schedules s JOIN employees e ON e.id = s.employee_id "
    "JOIN clinics c ON c.id = s.clinic_id"
)


@router.post("/api/v1/hr/doctor-schedules", status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleCreate, staff: Staff, conn: Conn) -> ScheduleView:
    staff.require_any(MANAGE)
    doctor = conn.execute(
        text("SELECT profession, is_active FROM employees WHERE id = :id"),
        {"id": body.employee_id},
    ).one_or_none()
    if doctor is None:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Pegawai tidak ditemukan.")
    if doctor.profession != "medis" or not doctor.is_active:
        raise ApiError(422, "NOT_A_DOCTOR", "Jadwal praktik hanya untuk tenaga medis aktif.")
    if (
        conn.execute(
            text("SELECT 1 FROM clinics WHERE id = :id"), {"id": body.clinic_id}
        ).one_or_none()
        is None
    ):
        raise ApiError(404, "CLINIC_NOT_FOUND", "Poli tidak ditemukan.")
    # Kunci baris pegawai agar dua permintaan bersamaan tidak lolos cek tumpang tindih.
    conn.execute(
        text("SELECT 1 FROM employees WHERE id = :id FOR UPDATE"), {"id": body.employee_id}
    )
    overlap = conn.execute(
        text(
            "SELECT 1 FROM doctor_schedules WHERE employee_id = :e AND weekday = :w "
            "AND start_time < :end AND end_time > :start "
            "AND daterange(valid_from, valid_until, '[]') && daterange(:vf, :vu, '[]') LIMIT 1"
        ),
        {
            "e": body.employee_id,
            "w": body.weekday,
            "start": body.start_time,
            "end": body.end_time,
            "vf": body.valid_from,
            "vu": body.valid_until,
        },
    ).one_or_none()
    if overlap is not None:
        raise ApiError(409, "SCHEDULE_OVERLAP", "Jadwal dokter bertabrakan dengan jadwal lain.")
    new_id = conn.execute(
        text(
            "INSERT INTO doctor_schedules (employee_id, clinic_id, weekday, start_time, end_time, "
            "quota, valid_from, valid_until, created_by) VALUES (:employee_id, :clinic_id, "
            ":weekday, :start_time, :end_time, :quota, :valid_from, :valid_until, :by) RETURNING id"
        ),
        {**body.model_dump(), "by": staff.user_id},
    ).scalar_one()
    audit.record(conn, staff, "hr.doctor_schedule.create", ("doctor_schedule", str(new_id)))
    row = conn.execute(text(f"{SCHEDULE_SELECT} WHERE s.id = :id"), {"id": new_id}).mappings()
    return ScheduleView(**dict(row.one()))


@router.get("/api/v1/hr/doctor-schedules")
def list_schedules(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    clinic_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    on: Annotated[date | None, Query(description="Tanggal acuan; default hari ini")] = None,
) -> dict[str, list[ScheduleView]]:
    """Jadwal yang berlaku pada tanggal `on`; semua staf terautentikasi."""
    clauses = ["s.valid_from <= :on", "(s.valid_until IS NULL OR s.valid_until >= :on)"]
    params: dict[str, object] = {
        "on": on or staff_today(conn, staff, settings),
        "n": LIST_LIMIT * 5,
    }
    if clinic_id:
        clauses.append("s.clinic_id = :c")
        params["c"] = clinic_id
    if employee_id:
        clauses.append("s.employee_id = :e")
        params["e"] = employee_id
    rows = conn.execute(
        text(
            f"{SCHEDULE_SELECT} WHERE {' AND '.join(clauses)} "
            "ORDER BY s.weekday, s.start_time, e.full_name LIMIT :n"
        ),
        params,
    ).mappings()
    return {"items": [ScheduleView(**dict(r)) for r in rows]}


@router.delete("/api/v1/hr/doctor-schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(schedule_id: uuid.UUID, staff: Staff, conn: Conn) -> Response:
    staff.require_any(MANAGE)
    if not conn.execute(
        text("DELETE FROM doctor_schedules WHERE id = :id"), {"id": schedule_id}
    ).rowcount:
        raise ApiError(404, "SCHEDULE_NOT_FOUND", "Jadwal tidak ditemukan.")
    audit.record(conn, staff, "hr.doctor_schedule.delete", ("doctor_schedule", str(schedule_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def month_range(month: str) -> tuple[date, date]:
    """'YYYY-MM' → (hari pertama, hari terakhir)."""
    try:
        first = datetime.strptime(month, "%Y-%m").date()
    except ValueError as exc:
        raise ApiError(422, "INVALID_MONTH", "Format bulan harus YYYY-MM.") from exc
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first, nxt - timedelta(days=1)
