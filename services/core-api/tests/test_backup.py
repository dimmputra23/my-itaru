"""Domain 18 Disaster Recovery (ADR-0031): jadwal backup, arsip, verifikasi restore."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

M = "admin.backup.manage"
S = "/api/v1/backup/schedules"
A = "/api/v1/backup/archives"
CK = "a" * 64


def _code(r) -> str:  # noqa: ANN001
    return r.json()["error"]["code"]


def _schedule(client: TestClient, code: str = "DB_HARIAN", **kw: object) -> dict:
    body = {
        "code": code,
        "scope": "database",
        "frequency": "daily",
        "run_minute": 30,
        "run_hour": 1,
        "retention_days": 30,
        "target_code": "NAS_RS",
        **kw,
    }
    r = call(client, "POST", S, body, perms=M)
    assert r.status_code == 201, r.text
    return r.json()


def test_schedule_crud_and_validation(client: TestClient, conn: Connection, staff_id: str) -> None:
    body = {"code": "X", "scope": "full", "frequency": "hourly", "run_minute": 0}
    body |= {"retention_days": 7, "target_code": "NAS_RS"}
    assert call(client, "POST", S, body, perms="admin.settings.manage").status_code == 403
    assert call(client, "GET", S, perms="command_center.read").status_code == 403

    s = _schedule(client)
    assert s["is_overdue"] is False and s["last_status"] is None
    assert _code(call(client, "POST", S, {**body, "code": "DB_HARIAN"}, perms=M)) == (
        "BACKUP_SCHEDULE_CODE_TAKEN"
    )
    # Target hanya kode, bukan URL/kredensial.
    bad = {**body, "code": "Y", "target_code": "s3://key:secret@bucket"}
    assert _code(call(client, "POST", S, bad, perms=M)) == "VALIDATION_ERROR"
    weekly = {**body, "code": "Z", "frequency": "weekly", "run_hour": 2}
    assert _code(call(client, "POST", S, weekly, perms=M)) == "BACKUP_TIMING_INVALID"

    u = call(client, "PATCH", f"{S}/{s['id']}", {"retention_days": 90}, perms=M)
    assert u.status_code == 200 and u.json()["retention_days"] == 90, u.text
    assert _code(call(client, "PATCH", f"{S}/{s['id']}", {"run_hour": None}, perms=M)) == (
        "BACKUP_TIMING_INVALID"
    )
    actions = conn.execute(
        text("SELECT action FROM audit_events WHERE resource_id = :id ORDER BY occurred_at"),
        {"id": s["id"]},
    ).scalars()
    assert list(actions) == ["backup.schedule.create", "backup.schedule.update"]

    # Belum pernah sukses dalam 2× interval → terlambat; nonaktif → tidak.
    conn.execute(
        text("UPDATE backup_schedules SET created_at = now() - interval '3 days' WHERE id = :id"),
        {"id": s["id"]},
    )
    listed = {x["code"]: x for x in call(client, "GET", S, perms=M).json()}
    assert listed["DB_HARIAN"]["is_overdue"] is True
    off = call(client, "PATCH", f"{S}/{s['id']}", {"is_active": False}, perms=M).json()
    assert off["is_overdue"] is False


def test_archive_lifecycle_and_restore(client: TestClient, conn: Connection, staff_id: str) -> None:
    s = _schedule(client, "FULL_MINGGUAN", scope="full", frequency="weekly", weekday=7)
    a = call(client, "POST", A, {"schedule_id": s["id"]}, perms=M)
    assert a.status_code == 201, a.text
    arch = a.json()
    assert arch["status"] == "running" and arch["target_code"] == "NAS_RS"
    assert arch["expires_at"] is not None

    fin = f"{A}/{arch['id']}/finish"
    plain = {"status": "completed", "size_bytes": 1024, "checksum_sha256": CK}
    assert _code(call(client, "POST", fin, plain, perms=M)) == "BACKUP_NOT_ENCRYPTED"
    nock = {"status": "completed", "is_encrypted": True, "size_bytes": 1024}
    assert _code(call(client, "POST", fin, nock, perms=M)) == "BACKUP_COMPLETION_INCOMPLETE"
    ver = f"{A}/{arch['id']}/verifications"
    passed = {"result": "passed", "checksum_match": True, "duration_seconds": 120}
    assert _code(call(client, "POST", ver, passed, perms=M)) == "BACKUP_ARCHIVE_NOT_COMPLETED"

    done = call(client, "POST", fin, {**plain, "is_encrypted": True}, perms=M)
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    assert _code(call(client, "POST", fin, {**plain, "is_encrypted": True}, perms=M)) == (
        "BACKUP_ARCHIVE_CLOSED"
    )

    bad = {"result": "passed", "checksum_match": False}
    assert _code(call(client, "POST", ver, bad, perms=M)) == "RESTORE_RESULT_INCONSISTENT"
    assert _code(
        call(client, "POST", ver, {"result": "failed", "checksum_match": False}, perms=M)
    ) == ("RESTORE_ERROR_CODE_REQUIRED")
    assert call(client, "POST", ver, passed, perms=M).status_code == 201
    assert len(call(client, "GET", ver, perms=M).json()) == 1

    listed = {x["code"]: x for x in call(client, "GET", S, perms=M).json()}
    assert listed["FULL_MINGGUAN"]["last_status"] == "completed"
    assert listed["FULL_MINGGUAN"]["last_verified_at"] is not None
    rows = call(client, "GET", f"{A}?schedule_id={s['id']}&status=completed", perms=M).json()
    assert [r["last_restore_result"] for r in rows] == ["passed"]


def test_manual_and_failed_archive(client: TestClient, staff_id: str) -> None:
    assert _code(call(client, "POST", A, {}, perms=M)) == "BACKUP_TARGET_REQUIRED"
    a = call(client, "POST", A, {"target_code": "USB_DARURAT"}, perms=M).json()
    assert a["schedule_id"] is None and a["expires_at"] is None
    fin = f"{A}/{a['id']}/finish"
    assert _code(call(client, "POST", fin, {"status": "failed"}, perms=M)) == (
        "BACKUP_ERROR_CODE_REQUIRED"
    )
    free = {"status": "failed", "error_code": "disk penuh pasien Budi"}
    assert _code(call(client, "POST", fin, free, perms=M)) == "VALIDATION_ERROR"
    r = call(client, "POST", fin, {"status": "failed", "error_code": "DISK_FULL"}, perms=M)
    assert r.json()["status"] == "failed" and r.json()["error_code"] == "DISK_FULL"

    s = _schedule(client, "FILES_JAM", scope="files", frequency="hourly", run_hour=None)
    call(client, "PATCH", f"{S}/{s['id']}", {"is_active": False}, perms=M)
    assert _code(call(client, "POST", A, {"schedule_id": s["id"]}, perms=M)) == (
        "BACKUP_SCHEDULE_INACTIVE"
    )


def test_db_rejects_unencrypted_completed(conn: Connection, staff_id: str) -> None:
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO backup_archives (target_code, status, finished_at, size_bytes, "
                "checksum_sha256, is_encrypted, reported_by) "
                "VALUES ('NAS', 'completed', now(), 10, :ck, false, :by)"
            ),
            {"ck": CK, "by": staff_id},
        )
