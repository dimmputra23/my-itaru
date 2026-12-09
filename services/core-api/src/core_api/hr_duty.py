"""Roster shift dan tukar shift (EMP-02, ADR-0017).

Tukar shift: pengaju → rekan setuju → Kepala Unit memutus; saat disetujui pegawai kedua baris
roster ditukar dalam transaksi yang sama.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import (
    MANAGE,
    SWAP_APPROVE,
    SettingsDep,
    checked,
    my_employee,
    require_unit_scope,
    staff_today,
)
from core_api.models.hr import UNIT_PATTERN
from core_api.patients import Conn

router = APIRouter(tags=["hr"])

Shift = Literal["pagi", "siang", "malam"]
MAX_RANGE_DAYS = 62
LIST_LIMIT = 500


class RosterCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    duty_date: date
    shift: Shift


class RosterView(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    full_name: str
    unit: str
    duty_date: date
    shift: str


ROSTER_SELECT = (
    "SELECT r.id, r.employee_id, e.full_name, r.unit, r.duty_date, r.shift "
    "FROM shift_rosters r JOIN employees e ON e.id = r.employee_id"
)
SHIFT_ORDER = "CASE r.shift WHEN 'pagi' THEN 1 WHEN 'siang' THEN 2 ELSE 3 END"


def _range(start: date, end: date) -> None:
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise ApiError(422, "INVALID_RANGE", f"Rentang tanggal 0–{MAX_RANGE_DAYS} hari.")


@router.post("/api/v1/hr/rosters", status_code=status.HTTP_201_CREATED)
def create_roster(body: RosterCreate, staff: Staff, conn: Conn) -> RosterView:
    staff.require_any(MANAGE)
    emp = conn.execute(
        text("SELECT unit, is_active FROM employees WHERE id = :id"), {"id": body.employee_id}
    ).one_or_none()
    if emp is None:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Pegawai tidak ditemukan.")
    if not emp.is_active:
        raise ApiError(422, "EMPLOYEE_INACTIVE", "Pegawai nonaktif tidak bisa dijadwalkan.")
    row = checked(
        conn,
        "INSERT INTO shift_rosters (employee_id, unit, duty_date, shift, created_by) "
        "VALUES (:e, :u, :d, :s, :by) RETURNING id",
        {
            "e": body.employee_id,
            "u": emp.unit,
            "d": body.duty_date,
            "s": body.shift,
            "by": staff.user_id,
        },
        "ROSTER_EXISTS",
        "Pegawai sudah dijadwalkan pada tanggal dan shift ini.",
    )
    audit.record(conn, staff, "hr.roster.create", ("shift_roster", str(row["id"])))
    return _roster(conn, row["id"])


def _roster(conn: Connection, roster_id: uuid.UUID) -> RosterView:
    row = (
        conn.execute(text(f"{ROSTER_SELECT} WHERE r.id = :id"), {"id": roster_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "ROSTER_NOT_FOUND", "Jadwal shift tidak ditemukan.")
    return RosterView(**dict(row))


@router.get("/api/v1/hr/rosters")
def list_rosters(
    staff: Staff,
    conn: Conn,
    unit: Annotated[str, Query(pattern=UNIT_PATTERN)],
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
) -> dict[str, list[RosterView]]:
    """Roster satu unit (EMP-02): SDM semua unit; pegawai lain hanya unitnya sendiri."""
    _range(start, end)
    if MANAGE not in staff.permissions and my_employee(conn, staff)["unit"] != unit:
        raise ApiError(403, "OUT_OF_UNIT", "Hanya roster unit Anda.")
    rows = conn.execute(
        text(
            f"{ROSTER_SELECT} WHERE r.unit = :u AND r.duty_date BETWEEN :a AND :b "
            f"ORDER BY r.duty_date, {SHIFT_ORDER}, e.full_name LIMIT :n"
        ),
        {"u": unit, "a": start, "b": end, "n": LIST_LIMIT},
    ).mappings()
    return {"items": [RosterView(**dict(r)) for r in rows]}


@router.get("/api/v1/hr/me/rosters")
def my_rosters(
    staff: Staff,
    conn: Conn,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
) -> dict[str, list[RosterView]]:
    _range(start, end)
    me = my_employee(conn, staff)
    rows = conn.execute(
        text(
            f"{ROSTER_SELECT} WHERE r.employee_id = :e AND r.duty_date BETWEEN :a AND :b "
            f"ORDER BY r.duty_date, {SHIFT_ORDER}"
        ),
        {"e": me["id"], "a": start, "b": end},
    ).mappings()
    return {"items": [RosterView(**dict(r)) for r in rows]}


@router.delete("/api/v1/hr/rosters/{roster_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_roster(roster_id: uuid.UUID, staff: Staff, conn: Conn) -> Response:
    staff.require_any(MANAGE)
    _roster(conn, roster_id)
    if conn.execute(
        text(
            "SELECT 1 FROM shift_swap_requests WHERE requester_roster_id = :id "
            "OR target_roster_id = :id LIMIT 1"
        ),
        {"id": roster_id},
    ).one_or_none():
        raise ApiError(409, "ROSTER_HAS_SWAP", "Jadwal ini punya riwayat tukar shift.")
    conn.execute(text("DELETE FROM shift_rosters WHERE id = :id"), {"id": roster_id})
    audit.record(conn, staff, "hr.roster.delete", ("shift_roster", str(roster_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- tukar shift ----------


class SwapCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requester_roster_id: uuid.UUID
    target_roster_id: uuid.UUID

    @model_validator(mode="after")
    def _distinct(self) -> "SwapCreate":
        if self.requester_roster_id == self.target_roster_id:
            raise ValueError("jadwal pengaju dan rekan harus berbeda")
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approve: bool


class SwapView(BaseModel):
    id: uuid.UUID
    status: str
    requester_employee_id: uuid.UUID
    requester_name: str
    requester_roster: RosterView
    target_employee_id: uuid.UUID
    target_name: str
    target_roster: RosterView
    decided_at: datetime | None
    created_at: datetime


SWAP_COLS = (
    "id, status, requester_employee_id, target_employee_id, requester_roster_id, "
    "target_roster_id, decided_at, created_at"
)


def _swap_view(conn: Connection, row: RowMapping) -> SwapView:
    mine = _roster(conn, row["requester_roster_id"])
    theirs = _roster(conn, row["target_roster_id"])
    names = dict(
        conn.execute(
            text("SELECT id, full_name FROM employees WHERE id IN (:a, :b)"),
            {"a": row["requester_employee_id"], "b": row["target_employee_id"]},
        ).all()
    )
    return SwapView(
        id=row["id"],
        status=row["status"],
        requester_employee_id=row["requester_employee_id"],
        requester_name=names[row["requester_employee_id"]],
        requester_roster=mine,
        target_employee_id=row["target_employee_id"],
        target_name=names[row["target_employee_id"]],
        target_roster=theirs,
        decided_at=row["decided_at"],
        created_at=row["created_at"],
    )


def _lock_swap(conn: Connection, swap_id: uuid.UUID) -> RowMapping:
    row = (
        conn.execute(
            text(f"SELECT {SWAP_COLS} FROM shift_swap_requests WHERE id = :id FOR UPDATE"),  # noqa: S608 - konstan
            {"id": swap_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "SWAP_NOT_FOUND", "Pengajuan tukar shift tidak ditemukan.")
    return row


def _set_status(
    conn: Connection, swap_id: uuid.UUID, new: str, decided_by: uuid.UUID | None
) -> RowMapping:
    return (
        conn.execute(
            text(
                "UPDATE shift_swap_requests SET status = :s, decided_by = :by, "  # noqa: S608 - konstan
                "decided_at = CASE WHEN :decided THEN now() END, updated_at = now() "
                f"WHERE id = :id RETURNING {SWAP_COLS}"
            ),
            {"s": new, "by": decided_by, "decided": decided_by is not None, "id": swap_id},
        )
        .mappings()
        .one()
    )


@router.post("/api/v1/hr/shift-swaps", status_code=status.HTTP_201_CREATED)
def create_swap(body: SwapCreate, staff: Staff, conn: Conn, settings: SettingsDep) -> SwapView:
    me = my_employee(conn, staff)
    rows = {
        r.id: r
        for r in conn.execute(
            text(
                "SELECT r.id, r.employee_id, r.unit, r.duty_date, r.shift, e.is_active "
                "FROM shift_rosters r JOIN employees e ON e.id = r.employee_id "
                "WHERE r.id IN (:a, :b)"
            ),
            {"a": body.requester_roster_id, "b": body.target_roster_id},
        )
    }
    mine, theirs = rows.get(body.requester_roster_id), rows.get(body.target_roster_id)
    if mine is None or theirs is None:
        raise ApiError(404, "ROSTER_NOT_FOUND", "Jadwal shift tidak ditemukan.")
    if mine.employee_id != me["id"]:
        raise ApiError(403, "NOT_YOUR_ROSTER", "Jadwal pengaju harus milik Anda.")
    if theirs.employee_id == me["id"] or not theirs.is_active:
        raise ApiError(422, "INVALID_PEER", "Rekan harus pegawai aktif lain.")
    if mine.unit != theirs.unit:
        raise ApiError(422, "DIFFERENT_UNIT", "Tukar shift hanya dalam satu unit.")
    if (mine.duty_date, mine.shift) == (theirs.duty_date, theirs.shift):
        raise ApiError(422, "SAME_SHIFT", "Kedua jadwal sudah di tanggal dan shift yang sama.")
    if min(mine.duty_date, theirs.duty_date) < staff_today(conn, staff, settings):
        raise ApiError(422, "PAST_SHIFT", "Shift yang sudah lewat tidak bisa ditukar.")
    row = checked(
        conn,
        "INSERT INTO shift_swap_requests (requester_roster_id, target_roster_id, "  # noqa: S608 - konstan
        "requester_employee_id, target_employee_id) VALUES (:a, :b, :ea, :eb) "
        f"RETURNING {SWAP_COLS}",
        {"a": mine.id, "b": theirs.id, "ea": mine.employee_id, "eb": theirs.employee_id},
        "SWAP_PENDING",
        "Salah satu jadwal sudah ada di pengajuan tukar shift yang terbuka.",
    )
    audit.record(conn, staff, "hr.shift_swap.create", ("shift_swap", str(row["id"])))
    return _swap_view(conn, row)


@router.get("/api/v1/hr/shift-swaps")
def list_swaps(
    staff: Staff,
    conn: Conn,
    scope: Literal["mine", "approval"] = "mine",
    unit: Annotated[str | None, Query(pattern=UNIT_PATTERN)] = None,
) -> dict[str, list[SwapView]]:
    """`mine`: pengajuan saya (pengaju/rekan). `approval`: menunggu Kepala Unit di `unit`."""
    if scope == "mine":
        me = my_employee(conn, staff)
        sql = (
            f"SELECT {SWAP_COLS} FROM shift_swap_requests WHERE requester_employee_id = :e "  # noqa: S608 - konstan
            "OR target_employee_id = :e ORDER BY created_at DESC LIMIT 100"
        )
        params: dict[str, object] = {"e": me["id"]}
    else:
        if unit is None:
            raise ApiError(422, "UNIT_REQUIRED", "Parameter unit wajib untuk daftar persetujuan.")
        require_unit_scope(conn, staff, unit, SWAP_APPROVE)
        sql = (
            "SELECT s.id, s.status, s.requester_employee_id, s.target_employee_id, "
            "s.requester_roster_id, s.target_roster_id, s.decided_at, s.created_at "
            "FROM shift_swap_requests s JOIN shift_rosters r ON r.id = s.requester_roster_id "
            "WHERE s.status = 'pending_approval' AND r.unit = :u ORDER BY s.created_at LIMIT 100"
        )
        params = {"u": unit}
    rows = conn.execute(text(sql), params).mappings().all()
    return {"items": [_swap_view(conn, r) for r in rows]}


@router.post("/api/v1/hr/shift-swaps/{swap_id}/respond")
def respond_swap(swap_id: uuid.UUID, body: Decision, staff: Staff, conn: Conn) -> SwapView:
    """Rekan menerima (lanjut ke Kepala Unit) atau menolak."""
    me = my_employee(conn, staff)
    row = _lock_swap(conn, swap_id)
    if row["target_employee_id"] != me["id"]:
        raise ApiError(403, "NOT_SWAP_PEER", "Hanya rekan yang diajak yang bisa menanggapi.")
    if row["status"] != "pending_peer":
        raise ApiError(409, "SWAP_NOT_PENDING_PEER", "Pengajuan tidak menunggu tanggapan rekan.")
    new = "pending_approval" if body.approve else "rejected"
    row = _set_status(conn, swap_id, new, None if body.approve else staff.user_id)
    audit.record(
        conn, staff, "hr.shift_swap.respond", ("shift_swap", str(swap_id)), {"status": new}
    )
    return _swap_view(conn, row)


@router.post("/api/v1/hr/shift-swaps/{swap_id}/decide")
def decide_swap(swap_id: uuid.UUID, body: Decision, staff: Staff, conn: Conn) -> SwapView:
    row = _lock_swap(conn, swap_id)
    if row["status"] != "pending_approval":
        raise ApiError(409, "SWAP_NOT_PENDING_APPROVAL", "Pengajuan tidak menunggu persetujuan.")
    rosters = {
        r.id: r
        for r in conn.execute(
            text("SELECT id, employee_id, unit FROM shift_rosters WHERE id IN (:a, :b) FOR UPDATE"),
            {"a": row["requester_roster_id"], "b": row["target_roster_id"]},
        )
    }
    mine, theirs = rosters[row["requester_roster_id"]], rosters[row["target_roster_id"]]
    require_unit_scope(conn, staff, mine.unit, SWAP_APPROVE)
    parties = conn.execute(
        text("SELECT 1 FROM employees WHERE id IN (:a, :b) AND staff_user_id = :u"),
        {"a": row["requester_employee_id"], "b": row["target_employee_id"], "u": staff.user_id},
    ).one_or_none()
    if parties is not None:
        raise ApiError(403, "SELF_APPROVAL", "Pihak yang bertukar tidak bisa menyetujui sendiri.")
    if body.approve:
        if (mine.employee_id, theirs.employee_id) != (
            row["requester_employee_id"],
            row["target_employee_id"],
        ):
            raise ApiError(409, "ROSTER_CHANGED", "Jadwal sudah berubah sejak diajukan.")
        checked(
            conn,
            "WITH u AS (UPDATE shift_rosters "
            "SET employee_id = CASE id WHEN :a THEN :eb ELSE :ea END "
            "WHERE id IN (:a, :b) RETURNING 1) SELECT count(*) AS n FROM u",
            {"a": mine.id, "b": theirs.id, "ea": mine.employee_id, "eb": theirs.employee_id},
            "ROSTER_CONFLICT",
            "Salah satu pegawai sudah punya jadwal pada shift tujuan.",
        )
    new = "approved" if body.approve else "rejected"
    row = _set_status(conn, swap_id, new, staff.user_id)
    audit.record(conn, staff, "hr.shift_swap.decide", ("shift_swap", str(swap_id)), {"status": new})
    return _swap_view(conn, row)


@router.post("/api/v1/hr/shift-swaps/{swap_id}/cancel")
def cancel_swap(swap_id: uuid.UUID, staff: Staff, conn: Conn) -> SwapView:
    me = my_employee(conn, staff)
    row = _lock_swap(conn, swap_id)
    if row["requester_employee_id"] != me["id"]:
        raise ApiError(403, "NOT_SWAP_REQUESTER", "Hanya pengaju yang bisa membatalkan.")
    if row["status"] not in ("pending_peer", "pending_approval"):
        raise ApiError(409, "SWAP_CLOSED", "Pengajuan sudah diputus.")
    row = _set_status(conn, swap_id, "cancelled", None)
    audit.record(conn, staff, "hr.shift_swap.cancel", ("shift_swap", str(swap_id)))
    return _swap_view(conn, row)
