"""Pelingkupan akses per cabang (ADR-0033).

Cabang staf = `employees.branch_id` miliknya. Staf tanpa cabang (faskes tunggal) dan pemegang
izin pusat melihat semua cabang. Baris ber-`branch_id` NULL berlaku untuk semua cabang.
"""

import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, text

from core_api.config import Settings
from core_api.edge_auth import StaffContext
from core_api.errors import ApiError

CROSS_BRANCH = ("admin.branches.manage", "dashboard.executive.read")


def staff_branch(conn: Connection, staff: StaffContext) -> uuid.UUID | None:
    """Cabang staf; None = boleh lintas cabang."""
    if staff.permissions.intersection(CROSS_BRANCH):
        return None
    return conn.execute(
        text("SELECT branch_id FROM employees WHERE staff_user_id = :u AND is_active"),
        {"u": staff.user_id},
    ).scalar_one_or_none()


def zone(conn: Connection, settings: Settings, branch_id: uuid.UUID | None) -> ZoneInfo:
    """Zona cabang (`branch_configs.timezone`, ADR-0034); tanpa konfigurasi: FACILITY_TIMEZONE."""
    name = None
    if branch_id is not None:
        name = conn.execute(
            text("SELECT value FROM branch_configs WHERE branch_id = :b AND key = 'timezone'"),
            {"b": branch_id},
        ).scalar_one_or_none()
    return ZoneInfo(name or settings.facility_timezone)


def staff_zone(conn: Connection, staff: StaffContext, settings: Settings) -> ZoneInfo:
    """Zona cabang tempat pegawai bertugas (`employees.branch_id`), juga untuk staf pusat."""
    branch = conn.execute(
        text("SELECT branch_id FROM employees WHERE staff_user_id = :u AND is_active"),
        {"u": staff.user_id},
    ).scalar_one_or_none()
    return zone(conn, settings, branch)


def clause(column: str) -> str:
    """Klausa SQL terlingkup; isi parameter `scope_branch` dengan `staff_branch(...)`."""
    return (
        f"(CAST(:scope_branch AS uuid) IS NULL OR {column} IS NULL "
        f"OR {column} = CAST(:scope_branch AS uuid))"
    )


def visible(scope: uuid.UUID | None, row_branch: uuid.UUID | None) -> bool:
    return scope is None or row_branch is None or row_branch == scope


def assign(
    conn: Connection, scope: uuid.UUID | None, requested: uuid.UUID | None
) -> uuid.UUID | None:
    """Cabang untuk baris baru/ubahan: yang diminta (aktif, dalam lingkup) atau cabang staf."""
    if requested is None:
        return scope
    if scope is not None and requested != scope:
        raise ApiError(403, "BRANCH_FORBIDDEN", "Anda hanya dapat mengelola data cabang Anda.")
    found = conn.execute(
        text("SELECT 1 FROM branches WHERE id = :id AND status = 'active'"), {"id": requested}
    ).one_or_none()
    if found is None:
        raise ApiError(422, "UNKNOWN_BRANCH", "Cabang tidak ditemukan atau nonaktif.")
    return requested
