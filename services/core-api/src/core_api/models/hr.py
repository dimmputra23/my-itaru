"""Domain 04 Human Resources / SDM (PRD §7, ADR-0017).

Pegawai terpisah dari akun login; tanpa NIK pegawai. Unit = kode teks sampai hierarki unit ada.
"""

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

UNIT_PATTERN = r"^[a-z0-9_]{1,64}$"
PROFESSIONS = ("medis", "keperawatan", "kebidanan", "farmasi", "penunjang", "non_medis")
SHIFTS = ("pagi", "siang", "malam")
SWAP_STATUSES = ("pending_peer", "pending_approval", "approved", "rejected", "cancelled")
LEAVE_TYPES = ("tahunan", "sakit", "izin")
LEAVE_STATUSES = ("pending", "unit_approved", "approved", "rejected", "cancelled")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _employee_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("employees.id", ondelete="RESTRICT"))


def _staff_fk(nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=nullable)


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(f"unit ~ '{UNIT_PATTERN}'", name="unit_format"),
        CheckConstraint(_in("profession", PROFESSIONS), name="profession_valid"),
        CheckConstraint("length(btrim(full_name)) > 0", name="full_name_required"),
        CheckConstraint("length(btrim(employee_no)) > 0", name="employee_no_required"),
        CheckConstraint("str_expires_on IS NULL OR str_number IS NOT NULL", name="str_pair"),
        CheckConstraint("sip_expires_on IS NULL OR sip_number IS NOT NULL", name="sip_pair"),
        Index("ix_employees_unit", "unit"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT"), unique=True
    )
    # ADR-0033: NULL = berlaku semua cabang.
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    employee_no: Mapped[str] = mapped_column(String(32), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(64))
    position: Mapped[str] = mapped_column(String(128))
    profession: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    hired_on: Mapped[date | None] = mapped_column(Date)
    work_phone: Mapped[str | None] = mapped_column(String(32))
    work_email: Mapped[str | None] = mapped_column(String(254))
    str_number: Mapped[str | None] = mapped_column(String(64))
    str_expires_on: Mapped[date | None] = mapped_column(Date)
    sip_number: Mapped[str | None] = mapped_column(String(64))
    sip_expires_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class DoctorSchedule(Base):
    __tablename__ = "doctor_schedules"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="weekday_iso"),
        CheckConstraint("end_time > start_time", name="time_order"),
        CheckConstraint("quota IS NULL OR quota > 0", name="quota_positive"),
        CheckConstraint("valid_until IS NULL OR valid_until >= valid_from", name="valid_order"),
        Index("ix_doctor_schedules_employee_weekday", "employee_id", "weekday"),
        Index("ix_doctor_schedules_clinic_id", "clinic_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    employee_id: Mapped[uuid.UUID] = _employee_fk()
    clinic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clinics.id", ondelete="RESTRICT"))
    weekday: Mapped[int] = mapped_column(SmallInteger)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    quota: Mapped[int | None] = mapped_column(Integer)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class ShiftRoster(Base):
    __tablename__ = "shift_rosters"
    __table_args__ = (
        CheckConstraint(_in("shift", SHIFTS), name="shift_valid"),
        CheckConstraint(f"unit ~ '{UNIT_PATTERN}'", name="unit_format"),
        Index(
            "uq_shift_rosters_employee_date_shift",
            "employee_id",
            "duty_date",
            "shift",
            unique=True,
        ),
        Index("ix_shift_rosters_unit_date", "unit", "duty_date"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    employee_id: Mapped[uuid.UUID] = _employee_fk()
    unit: Mapped[str] = mapped_column(String(64))
    duty_date: Mapped[date] = mapped_column(Date)
    shift: Mapped[str] = mapped_column(String(8))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


_OPEN_SWAP = text("status IN ('pending_peer', 'pending_approval')")


class ShiftSwapRequest(Base):
    __tablename__ = "shift_swap_requests"
    __table_args__ = (
        CheckConstraint(_in("status", SWAP_STATUSES), name="status_valid"),
        CheckConstraint("requester_roster_id <> target_roster_id", name="distinct_rosters"),
        CheckConstraint(
            "(decided_by IS NULL) = (status IN ('pending_peer', 'pending_approval', 'cancelled'))",
            name="decided_pair",
        ),
        Index(
            "uq_shift_swap_open_requester",
            "requester_roster_id",
            unique=True,
            postgresql_where=_OPEN_SWAP,
        ),
        Index(
            "uq_shift_swap_open_target",
            "target_roster_id",
            unique=True,
            postgresql_where=_OPEN_SWAP,
        ),
        Index("ix_shift_swap_requests_target_employee", "target_employee_id"),
        Index("ix_shift_swap_requests_requester_employee", "requester_employee_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    requester_roster_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shift_rosters.id", ondelete="RESTRICT")
    )
    target_roster_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shift_rosters.id", ondelete="RESTRICT")
    )
    requester_employee_id: Mapped[uuid.UUID] = _employee_fk()
    target_employee_id: Mapped[uuid.UUID] = _employee_fk()
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending_peer'"))
    decided_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class AttendanceLog(Base):
    __tablename__ = "attendance_logs"
    __table_args__ = (
        CheckConstraint(
            "clock_out_at IS NULL OR clock_out_at > clock_in_at", name="clock_out_after_in"
        ),
        Index("uq_attendance_logs_employee_date", "employee_id", "work_date", unique=True),
        Index("ix_attendance_logs_work_date", "work_date"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    employee_id: Mapped[uuid.UUID] = _employee_fk()
    work_date: Mapped[date] = mapped_column(Date)
    clock_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        CheckConstraint(_in("leave_type", LEAVE_TYPES), name="leave_type_valid"),
        CheckConstraint(_in("status", LEAVE_STATUSES), name="status_valid"),
        CheckConstraint("end_date >= start_date", name="date_order"),
        CheckConstraint("length(btrim(reason)) > 0", name="reason_required"),
        CheckConstraint(
            "(unit_approved_by IS NULL) = (unit_approved_at IS NULL)", name="unit_approval_pair"
        ),
        CheckConstraint(
            "status NOT IN ('unit_approved', 'approved') OR unit_approved_by IS NOT NULL",
            name="unit_approval_required",
        ),
        CheckConstraint(
            "(decided_by IS NULL) = (status IN ('pending', 'unit_approved', 'cancelled'))",
            name="decided_pair",
        ),
        Index("ix_leave_requests_employee_dates", "employee_id", "start_date"),
        Index("ix_leave_requests_status", "status"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    employee_id: Mapped[uuid.UUID] = _employee_fk()
    leave_type: Mapped[str] = mapped_column(String(16))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    unit_approved_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    unit_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()
