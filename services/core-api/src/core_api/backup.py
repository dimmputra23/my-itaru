"""Domain 18 Disaster Recovery (ADR-0031): jadwal backup, arsip, verifikasi restore.

Semua endpoint `admin.backup.manage` (Super Admin / IT RS). core-api hanya mencatat: job backup
eksternal (pg_dump terenkripsi) melapor mulai/selesai lewat API dengan identitas staf ADR-0013;
tidak ada endpoint yang berpura-pura menjalankan backup. Arsip `completed` wajib terenkripsi
dan ber-checksum. Semua tulis diaudit (volume rendah); details tanpa nilai bebas.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import Conn

MANAGE = "admin.backup.manage"
CODE = r"^[A-Z0-9_]{1,64}$"

router = APIRouter(tags=["disaster-recovery"])

Scope = Literal["database", "files", "full"]
Frequency = Literal["hourly", "daily", "weekly"]
ArchiveStatus = Literal["running", "completed", "failed"]


class _DrIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BackupScheduleView(BaseModel):
    id: uuid.UUID
    code: str
    scope: str
    frequency: str
    run_minute: int
    run_hour: int | None
    weekday: int | None
    retention_days: int
    target_code: str
    is_active: bool
    last_status: str | None
    last_completed_at: datetime | None
    last_verified_at: datetime | None
    is_overdue: bool


class BackupScheduleCreate(_DrIn):
    code: str = Field(pattern=CODE)
    scope: Scope
    frequency: Frequency
    run_minute: int = Field(ge=0, le=59)
    run_hour: int | None = Field(default=None, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=1, le=7)
    retention_days: int = Field(ge=1, le=3650)
    target_code: str = Field(pattern=CODE)


class BackupScheduleUpdate(_DrIn):
    run_minute: int | None = Field(default=None, ge=0, le=59)
    run_hour: int | None = Field(default=None, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=1, le=7)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    target_code: str | None = Field(default=None, pattern=CODE)
    is_active: bool | None = None


class BackupArchiveView(BaseModel):
    id: uuid.UUID
    schedule_id: uuid.UUID | None
    target_code: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    size_bytes: int | None
    checksum_sha256: str | None
    is_encrypted: bool
    error_code: str | None
    expires_at: datetime | None
    last_restore_result: str | None


class BackupArchiveStart(_DrIn):
    schedule_id: uuid.UUID | None = None
    target_code: str | None = Field(default=None, pattern=CODE)


class BackupArchiveFinish(_DrIn):
    status: Literal["completed", "failed"]
    size_bytes: int | None = Field(default=None, gt=0)
    checksum_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    is_encrypted: bool = False
    error_code: str | None = Field(default=None, pattern=CODE)


class RestoreVerificationView(BaseModel):
    id: uuid.UUID
    archive_id: uuid.UUID
    result: str
    checksum_match: bool
    duration_seconds: int | None
    error_code: str | None
    verified_at: datetime


class RestoreVerificationCreate(_DrIn):
    result: Literal["passed", "failed"]
    checksum_match: bool
    duration_seconds: int | None = Field(default=None, ge=0, le=7 * 86400)
    error_code: str | None = Field(default=None, pattern=CODE)


# Terlambat = belum ada backup sukses dalam 2× interval jadwal (sejak dibuat bila belum pernah).
_S_SQL = """
SELECT s.id, s.code, s.scope, s.frequency, s.run_minute, s.run_hour, s.weekday,
       s.retention_days, s.target_code, s.is_active,
       (SELECT a.status FROM backup_archives a WHERE a.schedule_id = s.id
         ORDER BY a.started_at DESC LIMIT 1) AS last_status,
       lc.finished_at AS last_completed_at,
       (SELECT max(v.verified_at) FROM restore_verification_logs v
         JOIN backup_archives a ON a.id = v.archive_id
         WHERE a.schedule_id = s.id AND v.result = 'passed') AS last_verified_at,
       s.is_active AND COALESCE(lc.finished_at, s.created_at) < now() - 2 * CASE s.frequency
         WHEN 'hourly' THEN interval '1 hour' WHEN 'daily' THEN interval '1 day'
         ELSE interval '7 days' END AS is_overdue
FROM backup_schedules s
LEFT JOIN LATERAL (SELECT max(a.finished_at) AS finished_at FROM backup_archives a
  WHERE a.schedule_id = s.id AND a.status = 'completed') lc ON true
"""
_A_SQL = """
SELECT a.id, a.schedule_id, a.target_code, a.status, a.started_at, a.finished_at, a.size_bytes,
       a.checksum_sha256, a.is_encrypted, a.error_code, a.expires_at,
       (SELECT v.result FROM restore_verification_logs v WHERE v.archive_id = a.id
         ORDER BY v.verified_at DESC LIMIT 1) AS last_restore_result
FROM backup_archives a
"""
_V_COLS = "id, archive_id, result, checksum_match, duration_seconds, error_code, verified_at"


def _check_timing(frequency: str, run_hour: int | None, weekday: int | None) -> None:
    ok = {
        "hourly": run_hour is None and weekday is None,
        "daily": run_hour is not None and weekday is None,
        "weekly": run_hour is not None and weekday is not None,
    }[frequency]
    if not ok:
        raise ApiError(
            422,
            "BACKUP_TIMING_INVALID",
            "hourly tanpa jam/hari; daily wajib jam; weekly wajib jam dan hari.",
        )


def _schedule(conn: Conn, schedule_id: uuid.UUID) -> BackupScheduleView:
    row = conn.execute(text(f"{_S_SQL} WHERE s.id = :id"), {"id": schedule_id}).mappings()  # noqa: S608 - konstan
    found = row.one_or_none()
    if found is None:
        raise ApiError(404, "BACKUP_SCHEDULE_NOT_FOUND", "Jadwal backup tidak ditemukan.")
    return BackupScheduleView(**dict(found))


def _archive(conn: Conn, archive_id: uuid.UUID) -> BackupArchiveView:
    row = conn.execute(text(f"{_A_SQL} WHERE a.id = :id"), {"id": archive_id}).mappings()  # noqa: S608 - konstan
    found = row.one_or_none()
    if found is None:
        raise ApiError(404, "BACKUP_ARCHIVE_NOT_FOUND", "Arsip backup tidak ditemukan.")
    return BackupArchiveView(**dict(found))


@router.get("/api/v1/backup/schedules")
def list_schedules(staff: Staff, conn: Conn) -> list[BackupScheduleView]:
    staff.require_any(MANAGE)
    rows = conn.execute(text(f"{_S_SQL} ORDER BY s.is_active DESC, s.code")).mappings()  # noqa: S608 - konstan
    return [BackupScheduleView(**dict(r)) for r in rows]


@router.post("/api/v1/backup/schedules", status_code=status.HTTP_201_CREATED)
def create_schedule(body: BackupScheduleCreate, staff: Staff, conn: Conn) -> BackupScheduleView:
    staff.require_any(MANAGE)
    _check_timing(body.frequency, body.run_hour, body.weekday)
    new_id = conn.execute(
        text(
            "INSERT INTO backup_schedules (code, scope, frequency, run_minute, run_hour, weekday, "
            "retention_days, target_code, created_by) VALUES (:code, :scope, :frequency, "
            ":run_minute, :run_hour, :weekday, :retention_days, :target_code, :by) "
            "ON CONFLICT (code) DO NOTHING RETURNING id"
        ),
        {**body.model_dump(), "by": staff.user_id},
    ).scalar_one_or_none()
    if new_id is None:
        raise ApiError(409, "BACKUP_SCHEDULE_CODE_TAKEN", "Kode jadwal sudah dipakai.")
    audit.record(conn, staff, "backup.schedule.create", ("backup_schedule", str(new_id)), {})
    return _schedule(conn, new_id)


@router.patch("/api/v1/backup/schedules/{schedule_id}")
def update_schedule(
    schedule_id: uuid.UUID, body: BackupScheduleUpdate, staff: Staff, conn: Conn
) -> BackupScheduleView:
    staff.require_any(MANAGE)
    changes = body.model_dump(exclude_unset=True)
    current = (
        conn.execute(
            text(
                "SELECT frequency, run_hour, weekday FROM backup_schedules "
                "WHERE id = :id FOR UPDATE"
            ),
            {"id": schedule_id},
        )
        .mappings()
        .one_or_none()
    )
    if current is None:
        raise ApiError(404, "BACKUP_SCHEDULE_NOT_FOUND", "Jadwal backup tidak ditemukan.")
    if not changes:
        return _schedule(conn, schedule_id)
    merged = {**dict(current), **changes}
    _check_timing(merged["frequency"], merged["run_hour"], merged["weekday"])
    # Kolom dari model Pydantic tertutup (extra="forbid"), bukan input bebas.
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    conn.execute(
        text(f"UPDATE backup_schedules SET {sets}, updated_at = now() WHERE id = :id"),  # noqa: S608 - kolom tertutup
        {**changes, "id": schedule_id},
    )
    audit.record(
        conn,
        staff,
        "backup.schedule.update",
        ("backup_schedule", str(schedule_id)),
        {"fields": sorted(changes)},
    )
    return _schedule(conn, schedule_id)


@router.get("/api/v1/backup/archives")
def list_archives(
    staff: Staff,
    conn: Conn,
    schedule_id: Annotated[uuid.UUID | None, Query()] = None,
    archive_status: Annotated[ArchiveStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[BackupArchiveView]:
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            f"{_A_SQL} WHERE (CAST(:sid AS uuid) IS NULL OR a.schedule_id = :sid) "  # noqa: S608 - konstan
            "AND (CAST(:st AS text) IS NULL OR a.status = :st) "
            "ORDER BY a.started_at DESC LIMIT :n"
        ),
        {"sid": schedule_id, "st": archive_status, "n": limit},
    ).mappings()
    return [BackupArchiveView(**dict(r)) for r in rows]


@router.post("/api/v1/backup/archives", status_code=status.HTTP_201_CREATED)
def start_archive(body: BackupArchiveStart, staff: Staff, conn: Conn) -> BackupArchiveView:
    """Job backup melapor mulai. Terjadwal: target & masa simpan dari jadwal aktif;
    manual (tanpa jadwal): wajib `target_code`, tanpa kedaluwarsa otomatis."""
    staff.require_any(MANAGE)
    retention: int | None = None
    target = body.target_code
    if body.schedule_id is not None:
        sched = (
            conn.execute(
                text(
                    "SELECT target_code, retention_days, is_active FROM backup_schedules "
                    "WHERE id = :id FOR SHARE"
                ),
                {"id": body.schedule_id},
            )
            .mappings()
            .one_or_none()
        )
        if sched is None:
            raise ApiError(404, "BACKUP_SCHEDULE_NOT_FOUND", "Jadwal backup tidak ditemukan.")
        if not sched["is_active"]:
            raise ApiError(409, "BACKUP_SCHEDULE_INACTIVE", "Jadwal backup nonaktif.")
        if target is not None and target != sched["target_code"]:
            raise ApiError(422, "BACKUP_TARGET_MISMATCH", "Target berbeda dari jadwal.")
        target, retention = sched["target_code"], sched["retention_days"]
    elif target is None:
        raise ApiError(422, "BACKUP_TARGET_REQUIRED", "Backup manual wajib kode target.")
    new_id = conn.execute(
        text(
            "INSERT INTO backup_archives (schedule_id, target_code, expires_at, reported_by) "
            "VALUES (:sid, :t, CASE WHEN CAST(:r AS int) IS NULL THEN NULL "
            "ELSE now() + make_interval(days => CAST(:r AS int)) END, :by) RETURNING id"
        ),
        {"sid": body.schedule_id, "t": target, "r": retention, "by": staff.user_id},
    ).scalar_one()
    audit.record(conn, staff, "backup.archive.start", ("backup_archive", str(new_id)), {})
    return _archive(conn, new_id)


@router.post("/api/v1/backup/archives/{archive_id}/finish")
def finish_archive(
    archive_id: uuid.UUID, body: BackupArchiveFinish, staff: Staff, conn: Conn
) -> BackupArchiveView:
    """Tutup arsip sekali. `completed` wajib terenkripsi, ukuran, dan checksum SHA-256."""
    staff.require_any(MANAGE)
    if body.status == "completed":
        if not body.is_encrypted:
            raise ApiError(422, "BACKUP_NOT_ENCRYPTED", "Arsip wajib terenkripsi.")
        if body.size_bytes is None or body.checksum_sha256 is None or body.error_code:
            raise ApiError(
                422, "BACKUP_COMPLETION_INCOMPLETE", "Arsip selesai wajib ukuran dan checksum."
            )
    elif body.error_code is None:
        raise ApiError(422, "BACKUP_ERROR_CODE_REQUIRED", "Backup gagal wajib kode error.")
    current = conn.execute(
        text("SELECT status FROM backup_archives WHERE id = :id FOR UPDATE"), {"id": archive_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "BACKUP_ARCHIVE_NOT_FOUND", "Arsip backup tidak ditemukan.")
    if current != "running":
        raise ApiError(409, "BACKUP_ARCHIVE_CLOSED", "Arsip sudah ditutup.")
    conn.execute(
        text(
            "UPDATE backup_archives SET status = :st, finished_at = greatest(now(), started_at), "
            "size_bytes = :sz, checksum_sha256 = :ck, is_encrypted = :enc, error_code = :e "
            "WHERE id = :id"
        ),
        {
            "st": body.status,
            "sz": body.size_bytes,
            "ck": body.checksum_sha256,
            "enc": body.is_encrypted,
            "e": body.error_code,
            "id": archive_id,
        },
    )
    audit.record(
        conn,
        staff,
        "backup.archive.finish",
        ("backup_archive", str(archive_id)),
        {"status": body.status},
    )
    return _archive(conn, archive_id)


@router.get("/api/v1/backup/archives/{archive_id}/verifications")
def list_verifications(
    archive_id: uuid.UUID, staff: Staff, conn: Conn
) -> list[RestoreVerificationView]:
    staff.require_any(MANAGE)
    _archive(conn, archive_id)
    rows = conn.execute(
        text(
            f"SELECT {_V_COLS} FROM restore_verification_logs "  # noqa: S608 - konstan
            "WHERE archive_id = :id ORDER BY verified_at DESC"
        ),
        {"id": archive_id},
    ).mappings()
    return [RestoreVerificationView(**dict(r)) for r in rows]


@router.post(
    "/api/v1/backup/archives/{archive_id}/verifications", status_code=status.HTTP_201_CREATED
)
def record_verification(
    archive_id: uuid.UUID, body: RestoreVerificationCreate, staff: Staff, conn: Conn
) -> RestoreVerificationView:
    """Catat hasil uji restore (append-only). Hanya arsip `completed`."""
    staff.require_any(MANAGE)
    if body.result == "passed" and (not body.checksum_match or body.error_code):
        raise ApiError(
            422, "RESTORE_RESULT_INCONSISTENT", "Lulus wajib checksum cocok tanpa kode error."
        )
    if body.result == "failed" and body.error_code is None:
        raise ApiError(422, "RESTORE_ERROR_CODE_REQUIRED", "Restore gagal wajib kode error.")
    current = conn.execute(
        text("SELECT status FROM backup_archives WHERE id = :id FOR SHARE"), {"id": archive_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "BACKUP_ARCHIVE_NOT_FOUND", "Arsip backup tidak ditemukan.")
    if current != "completed":
        raise ApiError(409, "BACKUP_ARCHIVE_NOT_COMPLETED", "Hanya arsip selesai yang diuji.")
    row = (
        conn.execute(
            text(
                "INSERT INTO restore_verification_logs (archive_id, result, checksum_match, "  # noqa: S608 - konstan
                "duration_seconds, error_code, verified_by) VALUES (:a, :r, :c, :d, :e, :by) "
                f"RETURNING {_V_COLS}"
            ),
            {
                "a": archive_id,
                "r": body.result,
                "c": body.checksum_match,
                "d": body.duration_seconds,
                "e": body.error_code,
                "by": staff.user_id,
            },
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        staff,
        "backup.restore.verify",
        ("backup_archive", str(archive_id)),
        {"result": body.result},
    )
    return RestoreVerificationView(**dict(row))
