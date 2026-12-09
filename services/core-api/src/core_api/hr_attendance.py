"""Presensi, cuti berjenjang, dan rekap kehadiran bulanan (EMP-03/04, ADR-0017).

Tanggal kerja dihitung server dengan zona faskes. Alasan cuti tidak masuk audit details.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import (
    LEAVE_APPROVE,
    MANAGE,
    SettingsDep,
    approver_unit,
    checked,
    month_range,
    my_employee,
    require_unit_scope,
    staff_today,
)
from core_api.models.hr import UNIT_PATTERN
from core_api.patients import Conn

router = APIRouter(tags=["hr"])

Month = Annotated[str, Query(pattern=r"^\d{4}-\d{2}$")]
# Pulang shift malam bisa lewat tengah malam: presensi terbuka maksimal 24 jam.
MAX_SHIFT = timedelta(hours=24)
MAX_LEAVE_DAYS = 90


class AttendanceView(BaseModel):
    id: uuid.UUID
    work_date: date
    clock_in_at: datetime
    clock_out_at: datetime | None


ATT_COLS = "id, work_date, clock_in_at, clock_out_at"


@router.post("/api/v1/hr/me/attendance/clock-in", status_code=status.HTTP_201_CREATED)
def clock_in(staff: Staff, conn: Conn, settings: SettingsDep) -> AttendanceView:
    me = my_employee(conn, staff)
    row = checked(
        conn,
        "INSERT INTO attendance_logs (employee_id, work_date, clock_in_at) "  # noqa: S608 - konstan
        f"VALUES (:e, :d, now()) RETURNING {ATT_COLS}",
        {"e": me["id"], "d": staff_today(conn, staff, settings)},
        "ALREADY_CLOCKED_IN",
        "Presensi masuk hari ini sudah tercatat.",
    )
    audit.record(conn, staff, "hr.attendance.clock_in", ("attendance_log", str(row["id"])))
    return AttendanceView(**dict(row))


@router.post("/api/v1/hr/me/attendance/clock-out")
def clock_out(staff: Staff, conn: Conn) -> AttendanceView:
    me = my_employee(conn, staff)
    row = (
        conn.execute(
            text(
                "UPDATE attendance_logs SET clock_out_at = now() WHERE id = ("  # noqa: S608 - konstan
                " SELECT id FROM attendance_logs WHERE employee_id = :e AND clock_out_at IS NULL"
                " AND clock_in_at > now() - :max ORDER BY clock_in_at DESC LIMIT 1 FOR UPDATE"
                f") RETURNING {ATT_COLS}"
            ),
            {"e": me["id"], "max": MAX_SHIFT},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(409, "NO_OPEN_ATTENDANCE", "Belum ada presensi masuk yang terbuka.")
    audit.record(conn, staff, "hr.attendance.clock_out", ("attendance_log", str(row["id"])))
    return AttendanceView(**dict(row))


@router.get("/api/v1/hr/me/attendance")
def my_attendance(staff: Staff, conn: Conn, month: Month) -> dict[str, list[AttendanceView]]:
    first, last = month_range(month)
    me = my_employee(conn, staff)
    rows = conn.execute(
        text(
            f"SELECT {ATT_COLS} FROM attendance_logs WHERE employee_id = :e "  # noqa: S608 - konstan
            "AND work_date BETWEEN :a AND :b ORDER BY work_date"
        ),
        {"e": me["id"], "a": first, "b": last},
    ).mappings()
    return {"items": [AttendanceView(**dict(r)) for r in rows]}


class RecapRow(BaseModel):
    employee_id: uuid.UUID
    employee_no: str
    full_name: str
    rostered_shifts: int
    days_present: int
    days_complete: int
    leave_days: int


@router.get("/api/v1/hr/attendance/recap")
def attendance_recap(
    staff: Staff,
    conn: Conn,
    month: Month,
    unit: Annotated[str, Query(pattern=UNIT_PATTERN)],
) -> dict[str, list[RecapRow]]:
    """Rekap bulanan per pegawai aktif satu unit (EMP-04). Cuti dihitung hanya yang disetujui."""
    first, last = month_range(month)
    require_unit_scope(conn, staff, unit, LEAVE_APPROVE)
    rows = conn.execute(
        text(
            "SELECT e.id AS employee_id, e.employee_no, e.full_name,"
            " (SELECT count(*) FROM shift_rosters r WHERE r.employee_id = e.id"
            "   AND r.duty_date BETWEEN :a AND :b) AS rostered_shifts,"
            " (SELECT count(*) FROM attendance_logs l WHERE l.employee_id = e.id"
            "   AND l.work_date BETWEEN :a AND :b) AS days_present,"
            " (SELECT count(*) FROM attendance_logs l WHERE l.employee_id = e.id"
            "   AND l.work_date BETWEEN :a AND :b AND l.clock_out_at IS NOT NULL) AS days_complete,"
            " (SELECT coalesce(sum(least(q.end_date, :b) - greatest(q.start_date, :a) + 1), 0)"
            "   FROM leave_requests q WHERE q.employee_id = e.id AND q.status = 'approved'"
            "   AND q.start_date <= :b AND q.end_date >= :a) AS leave_days "
            "FROM employees e WHERE e.unit = :u AND e.is_active ORDER BY e.full_name"
        ),
        {"a": first, "b": last, "u": unit},
    ).mappings()
    return {"items": [RecapRow(**dict(r)) for r in rows]}


# ---------- cuti ----------

LeaveType = Literal["tahunan", "sakit", "izin"]
LeaveStatus = Literal["pending", "unit_approved", "approved", "rejected", "cancelled"]


class LeaveCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: Annotated[str, Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def _range(self) -> "LeaveCreate":
        if self.end_date < self.start_date:
            raise ValueError("tanggal selesai harus setelah tanggal mulai")
        if (self.end_date - self.start_date).days >= MAX_LEAVE_DAYS:
            raise ValueError(f"maksimal {MAX_LEAVE_DAYS} hari per pengajuan")
        if not self.reason.strip():
            raise ValueError("alasan wajib diisi")
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


class LeaveView(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    full_name: str
    unit: str
    leave_type: str
    start_date: date
    end_date: date
    reason: str
    status: str
    unit_approved_at: datetime | None
    decided_at: datetime | None
    created_at: datetime


LEAVE_SELECT = (
    "SELECT q.id, q.employee_id, e.full_name, e.unit, q.leave_type, q.start_date, q.end_date, "
    "q.reason, q.status, q.unit_approved_at, q.decided_at, q.created_at "
    "FROM leave_requests q JOIN employees e ON e.id = q.employee_id"
)


def _leave(conn: Connection, leave_id: uuid.UUID) -> LeaveView:
    row = conn.execute(text(f"{LEAVE_SELECT} WHERE q.id = :id"), {"id": leave_id}).mappings()
    return LeaveView(**dict(row.one()))


def _lock_leave(conn: Connection, leave_id: uuid.UUID) -> RowMapping:
    row = (
        conn.execute(
            text(
                "SELECT q.id, q.employee_id, q.status, e.unit, e.staff_user_id "
                "FROM leave_requests q JOIN employees e ON e.id = q.employee_id "
                "WHERE q.id = :id FOR UPDATE OF q"
            ),
            {"id": leave_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "LEAVE_NOT_FOUND", "Pengajuan cuti tidak ditemukan.")
    return row


@router.post("/api/v1/hr/me/leave-requests", status_code=status.HTTP_201_CREATED)
def create_leave(body: LeaveCreate, staff: Staff, conn: Conn) -> LeaveView:
    me = my_employee(conn, staff)
    # Kunci baris pegawai agar dua pengajuan bersamaan tidak lolos cek tumpang tindih.
    conn.execute(text("SELECT 1 FROM employees WHERE id = :id FOR UPDATE"), {"id": me["id"]})
    if conn.execute(
        text(
            "SELECT 1 FROM leave_requests WHERE employee_id = :e "
            "AND status IN ('pending', 'unit_approved', 'approved') "
            "AND start_date <= :b AND end_date >= :a LIMIT 1"
        ),
        {"e": me["id"], "a": body.start_date, "b": body.end_date},
    ).one_or_none():
        raise ApiError(409, "LEAVE_OVERLAP", "Tanggal bertabrakan dengan pengajuan cuti lain.")
    new_id = conn.execute(
        text(
            "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, reason) "
            "VALUES (:e, :t, :a, :b, :r) RETURNING id"
        ),
        {
            "e": me["id"],
            "t": body.leave_type,
            "a": body.start_date,
            "b": body.end_date,
            "r": body.reason.strip(),
        },
    ).scalar_one()
    audit.record(conn, staff, "hr.leave.create", ("leave_request", str(new_id)))
    return _leave(conn, new_id)


@router.get("/api/v1/hr/me/leave-requests")
def my_leaves(staff: Staff, conn: Conn) -> dict[str, list[LeaveView]]:
    me = my_employee(conn, staff)
    rows = conn.execute(
        text(f"{LEAVE_SELECT} WHERE q.employee_id = :e ORDER BY q.start_date DESC LIMIT 100"),
        {"e": me["id"]},
    ).mappings()
    return {"items": [LeaveView(**dict(r)) for r in rows]}


@router.get("/api/v1/hr/leave-requests")
def list_leaves(
    staff: Staff,
    conn: Conn,
    status_filter: Annotated[LeaveStatus, Query(alias="status")] = "pending",
    unit: Annotated[str | None, Query(pattern=UNIT_PATTERN)] = None,
) -> dict[str, list[LeaveView]]:
    """Daftar persetujuan: SDM semua unit (opsional filter unit), Kepala Unit unitnya sendiri."""
    if MANAGE not in staff.permissions:
        staff.require_any(LEAVE_APPROVE)
        own = approver_unit(conn, staff)
        if own is None or (unit is not None and unit != own):
            raise ApiError(403, "OUT_OF_UNIT", "Hanya untuk pegawai di unit Anda.")
        unit = own
    clauses = ["q.status = :s"]
    params: dict[str, object] = {"s": status_filter}
    if unit is not None:
        clauses.append("e.unit = :u")
        params["u"] = unit
    rows = conn.execute(
        text(f"{LEAVE_SELECT} WHERE {' AND '.join(clauses)} ORDER BY q.start_date LIMIT 100"),
        params,
    ).mappings()
    return {"items": [LeaveView(**dict(r)) for r in rows]}


@router.post("/api/v1/hr/leave-requests/{leave_id}/decide")
def decide_leave(leave_id: uuid.UUID, body: Decision, staff: Staff, conn: Conn) -> LeaveView:
    """Tingkat 1 (`pending`): Kepala Unit unitnya atau SDM. Tingkat 2 (`unit_approved`): SDM."""
    row = _lock_leave(conn, leave_id)
    if row["staff_user_id"] == staff.user_id:
        raise ApiError(403, "SELF_APPROVAL", "Tidak bisa memutus pengajuan cuti sendiri.")
    if row["status"] == "pending":
        require_unit_scope(conn, staff, row["unit"], LEAVE_APPROVE)
        new = "unit_approved" if body.approve else "rejected"
        sql = (
            "UPDATE leave_requests SET status = :s, unit_approved_by = :u, unit_approved_at = now()"
            if body.approve
            else "UPDATE leave_requests SET status = :s, decided_by = :u, decided_at = now()"
        )
    elif row["status"] == "unit_approved":
        staff.require_any(MANAGE)
        new = "approved" if body.approve else "rejected"
        sql = "UPDATE leave_requests SET status = :s, decided_by = :u, decided_at = now()"
    else:
        raise ApiError(409, "LEAVE_CLOSED", "Pengajuan cuti sudah diputus.")
    conn.execute(
        text(f"{sql}, updated_at = now() WHERE id = :id"),
        {"s": new, "u": staff.user_id, "id": leave_id},
    )
    audit.record(conn, staff, "hr.leave.decide", ("leave_request", str(leave_id)), {"status": new})
    return _leave(conn, leave_id)


@router.post("/api/v1/hr/me/leave-requests/{leave_id}/cancel")
def cancel_leave(leave_id: uuid.UUID, staff: Staff, conn: Conn) -> LeaveView:
    me = my_employee(conn, staff)
    row = _lock_leave(conn, leave_id)
    if row["employee_id"] != me["id"]:
        raise ApiError(404, "LEAVE_NOT_FOUND", "Pengajuan cuti tidak ditemukan.")
    if row["status"] not in ("pending", "unit_approved"):
        raise ApiError(409, "LEAVE_CLOSED", "Pengajuan cuti sudah diputus.")
    conn.execute(
        text("UPDATE leave_requests SET status = 'cancelled', updated_at = now() WHERE id = :id"),
        {"id": leave_id},
    )
    audit.record(conn, staff, "hr.leave.cancel", ("leave_request", str(leave_id)))
    return _leave(conn, leave_id)
