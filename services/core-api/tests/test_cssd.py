"""Domain 09 CSSD (ADR-0022): master set, siklus kemas-sterilisasi, distribusi & pengembalian."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_ok import book, encounter, status  # noqa: F401
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

CYCLE = "cssd.cycle.write"
DIST = "cssd.distribution.write"


def new_set(client: TestClient) -> dict:
    body = {
        "code": f"SET-{uuid.uuid4().hex[:6].upper()}",
        "name": "Set Laparotomi",
        "category": "bedah_umum",
        "instrument_count": 42,
    }
    r = call(client, "POST", "/api/v1/cssd/sets", body, perms=CYCLE)
    assert r.status_code == 201, r.text
    return r.json()


def pack(client: TestClient, set_id: str, **kw):  # noqa: ANN003, ANN201
    body = {"instrument_set_id": set_id, "method": "uap", "sterilizer_code": "autoklaf_1"}
    return call(client, "POST", "/api/v1/cssd/cycles", {**body, "load_no": 7, **kw}, perms=CYCLE)


def sterile(client: TestClient, set_id: str, **finish: object) -> dict:
    cid = pack(client, set_id).json()["id"]
    assert call(client, "POST", f"/api/v1/cssd/cycles/{cid}/start", {}, perms=CYCLE).is_success
    body = {"chemical_pass": True, "biological_pass": True, **finish}
    r = call(client, "POST", f"/api/v1/cssd/cycles/{cid}/finish", body, perms=CYCLE)
    assert r.status_code == 200, r.text
    return r.json()


def test_sets_master(client: TestClient, staff_id: str) -> None:
    s = new_set(client)
    dup = {"code": s["code"], "name": "X", "category": "mata", "instrument_count": 3}
    r = call(client, "POST", "/api/v1/cssd/sets", dup, perms=CYCLE)
    assert r.json()["error"]["code"] == "INSTRUMENT_SET_CODE_TAKEN"
    bad = {**dup, "code": "set kecil"}
    assert call(client, "POST", "/api/v1/cssd/sets", bad, perms=CYCLE).status_code == 422
    assert call(client, "POST", "/api/v1/cssd/sets", dup, perms=DIST).status_code == 403
    assert call(client, "GET", "/api/v1/cssd/sets", perms="patient.read").status_code == 403

    pack(client, s["id"])
    off = call(client, "PATCH", f"/api/v1/cssd/sets/{s['id']}", {"is_active": False}, perms=CYCLE)
    assert off.json()["error"]["code"] == "INSTRUMENT_SET_IN_CYCLE"
    other = new_set(client)
    r = call(client, "PATCH", f"/api/v1/cssd/sets/{other['id']}", {"is_active": False}, perms=CYCLE)
    assert r.status_code == 200 and not r.json()["is_active"]
    assert pack(client, other["id"]).json()["error"]["code"] == "INSTRUMENT_SET_INACTIVE"
    listed = call(client, "GET", "/api/v1/cssd/sets", perms="ok.schedule.manage").json()
    mine = next(x for x in listed if x["id"] == s["id"])
    assert mine["current_status"] == "packed"
    assert all(x["id"] != other["id"] for x in listed)


def test_cycle_flow_and_failure(client: TestClient, conn: Connection, staff_id: str) -> None:
    s = new_set(client)
    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert pack(client, s["id"], packed_at=future).json()["error"]["code"] == "TIME_IN_FUTURE"
    c = pack(client, s["id"]).json()
    assert c["status"] == "packed" and c["set_code"] == s["code"]
    assert pack(client, s["id"]).json()["error"]["code"] == "INSTRUMENT_SET_IN_CYCLE"
    fin = {"chemical_pass": True}
    r = call(client, "POST", f"/api/v1/cssd/cycles/{c['id']}/finish", fin, perms=CYCLE)
    assert r.json()["error"]["code"] == "CYCLE_STATUS_INVALID"
    call(client, "POST", f"/api/v1/cssd/cycles/{c['id']}/start", {}, perms=CYCLE)
    r = call(
        client,
        "POST",
        f"/api/v1/cssd/cycles/{c['id']}/finish",
        {"chemical_pass": True, "biological_pass": False},
        perms=CYCLE,
    )
    assert r.json()["status"] == "failed" and r.json()["expires_at"] is None
    # gagal = siklus tertutup, set bisa dikemas ulang
    ok = sterile(client, s["id"], shelf_life_days=14)
    assert ok["status"] == "sterile" and not ok["is_expired"]
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("UPDATE sterilization_cycles SET chemical_pass = false WHERE id = :i"),
            {"i": ok["id"]},
        )
    listed = call(client, "GET", f"/api/v1/cssd/cycles?instrument_set_id={s['id']}", perms=DIST)
    assert [x["status"] for x in listed.json()] == ["sterile", "failed"]
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'cssd.cycle.finish' ORDER BY id")
    ).scalars()
    assert list(details) == [{"passed": False}, {"passed": True}]


def test_distribution_booking_return_expiry(
    client: TestClient,
    conn: Connection,
    staff_id: str,
    encounter: str,  # noqa: F811
) -> None:
    s = new_set(client)
    c = sterile(client, s["id"])
    body = {"cycle_id": c["id"]}
    r = call(client, "POST", "/api/v1/cssd/distributions", body, perms=DIST)
    assert r.json()["error"]["code"] == "DESTINATION_REQUIRED"
    assert call(client, "POST", "/api/v1/cssd/distributions", body, perms=CYCLE).status_code == 403

    start = datetime.now(UTC) + timedelta(days=2)
    bk = book(client, encounter, staff_id, start, room_code="ok_cssd").json()
    r = call(
        client,
        "POST",
        "/api/v1/cssd/distributions",
        {**body, "surgery_booking_id": bk["id"]},
        perms=DIST,
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["destination_unit"] == "ok_cssd" and d["booking_scheduled_start"] is not None
    again = call(client, "POST", "/api/v1/cssd/distributions", body, perms=DIST)
    assert again.json()["error"]["code"] == "CYCLE_STATUS_INVALID"
    opened = call(
        client, "GET", f"/api/v1/cssd/distributions?surgery_booking_id={bk['id']}", perms=DIST
    ).json()
    assert [x["id"] for x in opened] == [d["id"]]

    ret = call(client, "POST", f"/api/v1/cssd/distributions/{d['id']}/return", {}, perms=DIST)
    assert ret.status_code == 200 and ret.json()["returned_at"]
    twice = call(client, "POST", f"/api/v1/cssd/distributions/{d['id']}/return", {}, perms=DIST)
    assert twice.json()["error"]["code"] == "DISTRIBUTION_ALREADY_RETURNED"

    # booking batal → ditolak
    c2 = sterile(client, s["id"])
    status(client, bk["id"], "cancelled", reason="Ditunda")
    r = call(
        client,
        "POST",
        "/api/v1/cssd/distributions",
        {"cycle_id": c2["id"], "surgery_booking_id": bk["id"]},
        perms=DIST,
    )
    assert r.json()["error"]["code"] == "BOOKING_NOT_OPEN"

    # kedaluwarsa → tidak boleh didistribusi; kemas ulang menutupnya jadi expired
    conn.execute(
        text(
            "UPDATE sterilization_cycles SET finished_at = now() - interval '40 days', "
            "started_at = now() - interval '41 days', packed_at = now() - interval '42 days', "
            "expires_at = now() - interval '10 days' WHERE id = :i"
        ),
        {"i": c2["id"]},
    )
    r = call(
        client,
        "POST",
        "/api/v1/cssd/distributions",
        {"cycle_id": c2["id"], "destination_unit": "igd"},
        perms=DIST,
    )
    assert r.json()["error"]["code"] == "CYCLE_EXPIRED"
    assert pack(client, s["id"]).status_code == 201
    st = conn.execute(
        text("SELECT status FROM sterilization_cycles WHERE id = :i"), {"i": c2["id"]}
    ).scalar_one()
    assert st == "expired"
