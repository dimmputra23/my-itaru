"""Domain 04 SDM (ADR-0017): pegawai, jadwal dokter, roster, tukar shift, presensi, cuti."""

import json
import time
import uuid
from datetime import date, timedelta

import pytest
from conftest import ARGON
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_edge_auth import SECRET, SESSION, canonical, sign
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

M = "hr.employee.manage"
TODAY = date.today()
FUTURE = TODAY + timedelta(days=7)


def as_user(client: TestClient, user: str, method: str, path: str, body=None, perms: str = ""):  # noqa: ANN001, ANN201
    raw = b"" if body is None else json.dumps(body, default=str).encode()
    t = str(int(time.time()))
    headers = {
        "x-myitaru-user": user,
        "x-myitaru-session": SESSION,
        "x-myitaru-permissions": perms,
        "x-myitaru-timestamp": t,
        "x-myitaru-signature": sign(
            SECRET.encode(), canonical(method, path, t, user, SESSION, perms, raw)
        ),
        "content-type": "application/json",
    }
    return client.request(method, path, content=raw, headers=headers)


def new_staff(conn: Connection) -> str:
    role = conn.execute(
        text("INSERT INTO roles (code, name) VALUES (:c, :c) RETURNING id"),
        {"c": f"uji_{uuid.uuid4().hex[:12]}"},
    ).scalar_one()
    return str(
        conn.execute(
            text(
                "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
                "VALUES (:u, 'Staf', :p, :r) RETURNING id"
            ),
            {"u": f"u{uuid.uuid4().hex[:8]}", "p": ARGON, "r": role},
        ).scalar_one()
    )


def employee(client: TestClient, unit: str = "igd", staff_user_id: str | None = None, **kw) -> dict:  # noqa: ANN003
    body = {
        "employee_no": f"P{uuid.uuid4().hex[:8]}",
        "full_name": "Pegawai Uji",
        "unit": unit,
        "position": "Perawat Pelaksana",
        "profession": "keperawatan",
        "staff_user_id": staff_user_id,
        **kw,
    }
    r = call(client, "POST", "/api/v1/hr/employees", body, perms=M)
    assert r.status_code == 201, r.text
    return r.json()


def _audit(conn: Connection, prefix: str) -> list[dict]:
    return list(
        conn.execute(
            text("SELECT details FROM audit_events WHERE action LIKE :a ORDER BY id"),
            {"a": prefix + "%"},
        ).scalars()
    )


def test_employee_crud_directory_and_credentials(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    soon = (TODAY + timedelta(days=30)).isoformat()
    e = employee(client, str_number="STR-RAHASIA-1", str_expires_on=soon, work_phone="0811111")
    assert e["str_number"] == "STR-RAHASIA-1"

    dup = call(
        client,
        "POST",
        "/api/v1/hr/employees",
        {**{k: e[k] for k in ("employee_no", "full_name", "unit", "position", "profession")}},
        perms=M,
    )
    assert dup.status_code == 409
    fresh = {
        **{k: e[k] for k in ("full_name", "unit", "position", "profession")},
        "employee_no": "N1",
    }
    assert call(client, "POST", "/api/v1/hr/employees", fresh).status_code == 403
    bad_unit = call(
        client,
        "POST",
        "/api/v1/hr/employees",
        {
            "employee_no": "Z1",
            "full_name": "A",
            "unit": "IGD Lt 2",
            "position": "x",
            "profession": "medis",
        },
        perms=M,
    )
    assert bad_unit.status_code == 422

    # Direktori: semua staf, tanpa STR/SIP.
    d = call(client, "GET", "/api/v1/hr/employees?unit=igd", perms="")
    assert d.status_code == 200
    item = next(i for i in d.json()["items"] if i["id"] == e["id"])
    assert "str_number" not in item
    assert call(client, "GET", f"/api/v1/hr/employees/{e['id']}", perms="").status_code == 403
    assert call(client, "GET", "/api/v1/hr/employees?include_inactive=true").status_code == 403

    p = call(client, "PATCH", f"/api/v1/hr/employees/{e['id']}", {"is_active": False}, perms=M)
    assert p.status_code == 200 and p.json()["is_active"] is False
    assert call(client, "PATCH", f"/api/v1/hr/employees/{e['id']}", {}, perms=M).status_code == 422
    d = call(client, "GET", "/api/v1/hr/employees?unit=igd")
    assert all(i["id"] != e["id"] for i in d.json()["items"])

    call(client, "PATCH", f"/api/v1/hr/employees/{e['id']}", {"is_active": True}, perms=M)
    c = call(client, "GET", "/api/v1/hr/credentials/expiring?days=60", perms=M)
    assert c.status_code == 200
    alert = next(a for a in c.json()["items"] if a["employee_id"] == e["id"])
    assert alert["document"] == "STR" and alert["expired"] is False

    assert call(client, "GET", "/api/v1/hr/me").status_code == 403  # belum tertaut

    details = json.dumps(_audit(conn, "hr.employee"))
    assert "STR-RAHASIA-1" not in details and "0811111" not in details


def test_doctor_schedule(client: TestClient, conn: Connection, staff_id: str) -> None:
    clinic = conn.execute(
        text("INSERT INTO clinics (code, name) VALUES (:c, 'Poli Uji') RETURNING id"),
        {"c": f"P{uuid.uuid4().hex[:6]}"},
    ).scalar_one()
    nurse = employee(client)
    doc = employee(client, unit="poli_umum", profession="medis", position="Dokter Umum")
    base = {
        "clinic_id": str(clinic),
        "weekday": 1,
        "start_time": "08:00",
        "end_time": "12:00",
        "valid_from": TODAY.isoformat(),
    }
    path = "/api/v1/hr/doctor-schedules"
    assert (
        call(client, "POST", path, {**base, "employee_id": nurse["id"]}, perms=M).status_code == 422
    )
    r = call(client, "POST", path, {**base, "employee_id": doc["id"], "quota": 20}, perms=M)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    overlap = {**base, "employee_id": doc["id"], "start_time": "11:00", "end_time": "13:00"}
    assert call(client, "POST", path, overlap, perms=M).status_code == 409
    later = {**overlap, "start_time": "12:00", "end_time": "14:00"}
    assert call(client, "POST", path, later, perms=M).status_code == 201
    inverted = {**base, "employee_id": doc["id"], "start_time": "12:00", "end_time": "08:00"}
    assert call(client, "POST", path, inverted, perms=M).status_code == 422

    lst = call(client, "GET", f"{path}?employee_id={doc['id']}")
    assert lst.status_code == 200 and len(lst.json()["items"]) == 2
    assert call(client, "DELETE", f"{path}/{sid}").status_code == 403
    assert call(client, "DELETE", f"{path}/{sid}", perms=M).status_code == 204
    assert call(client, "DELETE", f"{path}/{sid}", perms=M).status_code == 404


def _roster(client: TestClient, emp: dict, day: date, shift: str) -> str:
    r = call(
        client,
        "POST",
        "/api/v1/hr/rosters",
        {"employee_id": emp["id"], "duty_date": day.isoformat(), "shift": shift},
        perms=M,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_roster_and_shift_swap_flow(client: TestClient, conn: Connection, staff_id: str) -> None:
    unit = f"u{uuid.uuid4().hex[:8]}"
    b_user, head_user, other_head = new_staff(conn), new_staff(conn), new_staff(conn)
    a = employee(client, unit, staff_id)
    b = employee(client, unit, b_user)
    employee(client, unit, head_user, position="Kepala Ruang")
    employee(client, "lain", other_head, position="Kepala Ruang")
    ra = _roster(client, a, FUTURE, "pagi")
    rb = _roster(client, b, FUTURE, "malam")
    dup = call(
        client,
        "POST",
        "/api/v1/hr/rosters",
        {"employee_id": a["id"], "duty_date": FUTURE.isoformat(), "shift": "pagi"},
        perms=M,
    )
    assert dup.status_code == 409

    # roster unit: Kepala Unit hanya unitnya
    q = f"/api/v1/hr/rosters?unit={unit}&from={TODAY}&to={FUTURE}"
    assert as_user(client, head_user, "GET", q, perms="hr.shift_swap.approve").status_code == 200
    assert as_user(client, other_head, "GET", q, perms="hr.shift_swap.approve").status_code == 403
    assert call(client, "GET", q).status_code == 200  # pegawai unit itu sendiri
    mine = call(client, "GET", f"/api/v1/hr/me/rosters?from={TODAY}&to={FUTURE}")
    assert [x["id"] for x in mine.json()["items"]] == [ra]

    body = {"requester_roster_id": ra, "target_roster_id": rb}
    assert (
        call(
            client,
            "POST",
            "/api/v1/hr/shift-swaps",
            {"requester_roster_id": rb, "target_roster_id": ra},
        ).status_code
        == 403
    )
    s = call(client, "POST", "/api/v1/hr/shift-swaps", body)
    assert s.status_code == 201, s.text
    sid = s.json()["id"]
    assert s.json()["status"] == "pending_peer"
    assert call(client, "POST", "/api/v1/hr/shift-swaps", body).status_code == 409

    # pengaju tidak bisa menanggapi sendiri; Kepala Unit belum bisa memutus
    assert (
        call(client, "POST", f"/api/v1/hr/shift-swaps/{sid}/respond", {"approve": True}).status_code
        == 403
    )
    dec = f"/api/v1/hr/shift-swaps/{sid}/decide"
    perms = "hr.shift_swap.approve"
    assert as_user(client, head_user, "POST", dec, {"approve": True}, perms).status_code == 409

    r = as_user(client, b_user, "POST", f"/api/v1/hr/shift-swaps/{sid}/respond", {"approve": True})
    assert r.status_code == 200 and r.json()["status"] == "pending_approval"
    pend = as_user(
        client, head_user, "GET", f"/api/v1/hr/shift-swaps?scope=approval&unit={unit}", perms=perms
    )
    assert [x["id"] for x in pend.json()["items"]] == [sid]

    assert as_user(client, other_head, "POST", dec, {"approve": True}, perms).status_code == 403
    assert call(client, "POST", dec, {"approve": True}, perms=perms).status_code == 403  # pihak
    ok = as_user(client, head_user, "POST", dec, {"approve": True}, perms)
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    owners = dict(
        conn.execute(
            text("SELECT id::text, employee_id::text FROM shift_rosters WHERE id IN (:a, :b)"),
            {"a": ra, "b": rb},
        ).all()
    )
    assert owners == {ra: b["id"], rb: a["id"]}

    # pengajuan baru lalu dibatalkan
    s2 = call(
        client,
        "POST",
        "/api/v1/hr/shift-swaps",
        {"requester_roster_id": rb, "target_roster_id": ra},
    )
    assert s2.status_code == 201
    c = call(client, "POST", f"/api/v1/hr/shift-swaps/{s2.json()['id']}/cancel")
    assert c.status_code == 200 and c.json()["status"] == "cancelled"
    assert call(client, "DELETE", f"/api/v1/hr/rosters/{ra}", perms=M).status_code == 409
    statuses = list(
        conn.execute(
            text(
                "SELECT details->>'status' FROM audit_events WHERE resource_id = :id "
                "AND details ? 'status' ORDER BY id"
            ),
            {"id": sid},
        ).scalars()
    )
    assert statuses == ["pending_approval", "approved"]


def test_attendance_and_leave_flow(client: TestClient, conn: Connection, staff_id: str) -> None:
    unit = f"u{uuid.uuid4().hex[:8]}"
    head_user, admin_user = new_staff(conn), new_staff(conn)
    me = employee(client, unit, staff_id)
    employee(client, unit, head_user, position="Kepala Unit")

    assert call(client, "POST", "/api/v1/hr/me/attendance/clock-out").status_code == 409
    r = call(client, "POST", "/api/v1/hr/me/attendance/clock-in")
    assert r.status_code == 201
    assert call(client, "POST", "/api/v1/hr/me/attendance/clock-in").status_code == 409
    conn.execute(
        text("UPDATE attendance_logs SET clock_in_at = now() - interval '8 hours' WHERE id = :i"),
        {"i": r.json()["id"]},
    )
    out = call(client, "POST", "/api/v1/hr/me/attendance/clock-out")
    assert out.status_code == 200 and out.json()["clock_out_at"]
    assert call(client, "POST", "/api/v1/hr/me/attendance/clock-out").status_code == 409
    month = r.json()["work_date"][:7]
    assert len(call(client, "GET", f"/api/v1/hr/me/attendance?month={month}").json()["items"]) == 1
    assert call(client, "GET", "/api/v1/hr/me/attendance?month=2026-13").status_code == 422

    start = TODAY.replace(day=1) + timedelta(days=40)
    start = start.replace(day=1)  # bulan depan, tanggal 1
    leave = {
        "leave_type": "tahunan",
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=2)).isoformat(),
        "reason": "Acara keluarga rahasia",
    }
    lr = call(client, "POST", "/api/v1/hr/me/leave-requests", leave)
    assert lr.status_code == 201, lr.text
    lid = lr.json()["id"]
    assert call(client, "POST", "/api/v1/hr/me/leave-requests", leave).status_code == 409
    bad = {**leave, "end_date": (start - timedelta(days=1)).isoformat()}
    assert call(client, "POST", "/api/v1/hr/me/leave-requests", bad).status_code == 422

    dec = f"/api/v1/hr/leave-requests/{lid}/decide"
    ap = "hr.leave.approve"
    assert (
        call(client, "POST", dec, {"approve": True}, perms=f"{ap},{M}").status_code == 403
    )  # diri
    lst = as_user(client, head_user, "GET", "/api/v1/hr/leave-requests", perms=ap)
    assert [x["id"] for x in lst.json()["items"]] == [lid]
    lv1 = as_user(client, head_user, "POST", dec, {"approve": True}, ap)
    assert lv1.status_code == 200 and lv1.json()["status"] == "unit_approved"
    assert as_user(client, head_user, "POST", dec, {"approve": True}, ap).status_code == 403
    lv2 = as_user(client, admin_user, "POST", dec, {"approve": True}, M)
    assert lv2.status_code == 200 and lv2.json()["status"] == "approved"
    assert call(client, "POST", f"/api/v1/hr/me/leave-requests/{lid}/cancel").status_code == 409

    recap = as_user(
        client,
        head_user,
        "GET",
        f"/api/v1/hr/attendance/recap?month={start:%Y-%m}&unit={unit}",
        perms=ap,
    )
    assert recap.status_code == 200
    row = next(x for x in recap.json()["items"] if x["employee_id"] == me["id"])
    assert row["leave_days"] == 3 and row["days_present"] == 0
    assert (
        call(client, "GET", f"/api/v1/hr/attendance/recap?month={month}&unit={unit}").status_code
        == 403
    )

    # cuti kedua dibatalkan pengaju
    l2 = call(
        client,
        "POST",
        "/api/v1/hr/me/leave-requests",
        {
            **leave,
            "start_date": (start + timedelta(days=10)).isoformat(),
            "end_date": (start + timedelta(days=10)).isoformat(),
            "leave_type": "izin",
        },
    )
    c = call(client, "POST", f"/api/v1/hr/me/leave-requests/{l2.json()['id']}/cancel")
    assert c.status_code == 200 and c.json()["status"] == "cancelled"

    assert "rahasia" not in json.dumps(_audit(conn, "hr.leave"))


def test_db_constraints(conn: Connection, staff_id: str) -> None:
    emp = conn.execute(
        text(
            "INSERT INTO employees (employee_no, full_name, unit, position, profession) "
            "VALUES (:n, 'A', 'igd', 'x', 'medis') RETURNING id"
        ),
        {"n": f"C{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    bad = [
        "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, reason, status)"
        " VALUES (:e, 'tahunan', current_date, current_date, 'x', 'approved')",
        "INSERT INTO attendance_logs (employee_id, work_date, clock_in_at, clock_out_at)"
        " VALUES (:e, current_date, now(), now() - interval '1 hour')",
        "UPDATE employees SET str_number = NULL, str_expires_on = current_date WHERE id = :e",
    ]
    for sql in bad:
        with pytest.raises(Exception), conn.begin_nested():  # noqa: B017, PT011
            conn.execute(text(sql), {"e": emp})
