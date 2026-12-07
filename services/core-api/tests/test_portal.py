"""Domain 13 Patient Portal (ADR-0026): akun & kartu, booking, check-in, intake, recovery."""

import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

REG = "patient.register"
QUEUE = "queue.poli.manage"
NURSE = "nursing.care.write"
TRIAGE = "triage.write"
DOC = "rme.soap.write"
READ = "patient.read"
A = "/api/v1/portal/accounts"
B = "/api/v1/portal/appointments"
R = "/api/v1/portal/recovery-checkins"
TODAY = datetime.now(ZoneInfo("Asia/Jakarta")).date()


def schedule(conn: Connection, staff_id: str, quota: int | None = None, day=TODAY) -> str:  # noqa: ANN001
    clinic = conn.execute(
        text("INSERT INTO clinics (code, name) VALUES (:c, 'Poli Uji') RETURNING id"),
        {"c": f"P{uuid.uuid4().hex[:6]}"},
    ).scalar_one()
    emp = conn.execute(
        text(
            "INSERT INTO employees (employee_no, full_name, unit, position, profession, "
            "staff_user_id) VALUES (:n, 'dr. Uji', 'poli_umum', 'Dokter Umum', 'medis', :u) "
            "RETURNING id"
        ),
        {"n": f"E{uuid.uuid4().hex[:8]}", "u": staff_id},
    ).scalar_one()
    return str(
        conn.execute(
            text(
                "INSERT INTO doctor_schedules (employee_id, clinic_id, weekday, start_time, "
                "end_time, quota, valid_from, created_by) "
                "VALUES (:e, :c, :w, '08:00', '12:00', :q, :f, :by) RETURNING id"
            ),
            {
                "e": emp,
                "c": clinic,
                "w": day.isoweekday(),
                "q": quota,
                "f": TODAY,
                "by": staff_id,
            },
        ).scalar_one()
    )


def patient(client: TestClient, conn: Connection) -> str:
    enc = new_encounter(client, "EMER")
    pid = conn.execute(
        text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": enc}
    ).scalar_one()
    return str(pid)


def test_account_card_and_checkin(client: TestClient, conn: Connection, staff_id: str) -> None:
    pid = patient(client, conn)
    assert call(client, "POST", A, {"patient_id": pid}, perms=READ).status_code == 403
    no_phone = call(client, "POST", A, {"patient_id": pid}, perms=REG)
    assert no_phone.json()["error"]["code"] == "PORTAL_PHONE_REQUIRED"
    conn.execute(text("UPDATE patients SET phone = '081200000000' WHERE id = :id"), {"id": pid})
    r = call(client, "POST", A, {"patient_id": pid}, perms=REG)
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["status"] == "active" and len(acc["card_token"]) >= 40
    dup = call(client, "POST", A, {"patient_id": pid}, perms=REG)
    assert dup.json()["error"]["code"] == "PORTAL_ACCOUNT_EXISTS"
    got = call(client, "GET", f"{A}/by-patient/{pid}", perms=REG).json()
    assert got["id"] == acc["id"]

    sid = schedule(conn, staff_id)
    body = {
        "patient_id": pid,
        "doctor_schedule_id": sid,
        "appointment_date": TODAY.isoformat(),
        "channel": "telepon",
        "payer_type": "umum",
    }
    b = call(client, "POST", B, body, perms=REG)
    assert b.status_code == 201, b.text
    appt = b.json()
    assert appt["queue_number"] == 1 and appt["status"] == "booked" and not appt["has_intake"]

    card = {"card_token": acc["card_token"]}
    reissued = call(client, "POST", f"{A}/{acc['id']}/reissue-card", perms=REG).json()
    assert reissued["card_token"] != acc["card_token"]
    stale = call(client, "POST", "/api/v1/portal/check-in", card, perms=REG)
    assert stale.json()["error"]["code"] == "PORTAL_CARD_INVALID"
    card = {"card_token": reissued["card_token"]}
    assert call(client, "POST", f"{A}/{acc['id']}/suspend", perms=REG).json()["suspended_at"]
    frozen = call(client, "POST", "/api/v1/portal/check-in", card, perms=REG)
    assert frozen.status_code == 404
    assert call(client, "POST", f"{A}/{acc['id']}/suspend", perms=REG).status_code == 409
    assert call(client, "POST", f"{A}/{acc['id']}/activate", perms=REG).json()["status"] == (
        "active"
    )

    intake = {"chief_complaint": "Batuk 3 hari", "symptom_days": 3, "allergies": "Amoksisilin"}
    url = f"{B}/{appt['id']}"
    assert call(client, "POST", f"{url}/intake", intake, perms=READ).status_code == 403
    i = call(client, "POST", f"{url}/intake", intake, perms=TRIAGE)
    assert i.status_code == 201, i.text
    again = call(client, "POST", f"{url}/intake", intake, perms=REG)
    assert again.json()["error"]["code"] == "PORTAL_INTAKE_EXISTS"
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("UPDATE previsit_intakes SET chief_complaint = 'x'"))

    done = call(client, "POST", "/api/v1/portal/check-in", card, perms=REG)
    assert done.status_code == 200, done.text
    checked = done.json()
    assert checked["status"] == "checked_in" and checked["has_intake"]
    enc = conn.execute(
        text(
            "SELECT encounter_class, status, clinic_id, practitioner_id FROM encounters "
            "WHERE id = :id"
        ),
        {"id": checked["encounter_id"]},
    ).one()
    assert enc.encounter_class == "AMB" and enc.status == "arrived"
    assert str(enc.practitioner_id) == staff_id and enc.clinic_id is not None
    assert call(client, "POST", f"{url}/check-in", perms=REG).status_code == 409
    seen = call(client, "GET", f"/api/v1/encounters/{checked['encounter_id']}/intake", perms=READ)
    assert seen.json()["chief_complaint"] == "Batuk 3 hari"
    other = new_encounter(client, "EMER")
    assert call(client, "GET", f"/api/v1/encounters/{other}/intake", perms=READ).status_code == 404

    details = json.dumps(
        list(
            conn.execute(
                text("SELECT details FROM audit_events WHERE action LIKE 'portal.%'")
            ).scalars()
        )
    )
    assert reissued["card_token"] not in details and "Batuk" not in details


def test_booking_rules(client: TestClient, conn: Connection, staff_id: str) -> None:
    pid = patient(client, conn)
    sid = schedule(conn, staff_id, quota=1)
    body = {
        "patient_id": pid,
        "doctor_schedule_id": sid,
        "appointment_date": TODAY.isoformat(),
        "channel": "loket",
        "payer_type": "bpjs",
    }
    past = {**body, "appointment_date": (TODAY - timedelta(days=7)).isoformat()}
    assert call(client, "POST", B, past, perms=REG).json()["error"]["code"] == "PORTAL_DATE_PAST"
    wrong_day = {**body, "appointment_date": (TODAY + timedelta(days=1)).isoformat()}
    assert call(client, "POST", B, wrong_day, perms=REG).json()["error"]["code"] == (
        "PORTAL_SCHEDULE_UNAVAILABLE"
    )
    first = call(client, "POST", B, body, perms=REG).json()
    assert call(client, "POST", B, body, perms=REG).json()["error"]["code"] == (
        "PORTAL_DUPLICATE_BOOKING"
    )
    other = call(
        client,
        "POST",
        "/api/v1/patients",
        {"full_name": "Pasien Dua", "birth_date": "1991-01-01", "sex": "male"},
        perms=REG,
    ).json()["id"]
    full = call(client, "POST", B, {**body, "patient_id": other}, perms=REG)
    assert full.json()["error"]["code"] == "PORTAL_QUOTA_FULL"

    week = (TODAY + timedelta(days=7)).isoformat()
    url = f"{B}/{first['id']}"
    moved = call(
        client,
        "POST",
        f"{url}/reschedule",
        {"doctor_schedule_id": sid, "appointment_date": week},
        perms=QUEUE,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["appointment_date"] == week and moved.json()["queue_number"] == 1
    assert call(client, "POST", f"{url}/no-show", perms=QUEUE).json()["error"]["code"] == (
        "PORTAL_NOT_YET_DUE"
    )
    assert call(client, "POST", f"{url}/check-in", perms=REG).json()["error"]["code"] == (
        "PORTAL_NOT_TODAY"
    )
    nb = call(client, "POST", B, {**body, "patient_id": other}, perms=REG)
    assert nb.status_code == 201 and nb.json()["queue_number"] == 1
    assert call(client, "POST", f"{url}/cancel", {"reason": ""}, perms=QUEUE).status_code == 422
    c = call(client, "POST", f"{url}/cancel", {"reason": "Pasien berhalangan"}, perms=QUEUE)
    assert c.json()["status"] == "cancelled"
    assert (
        call(client, "POST", f"{url}/intake", {"chief_complaint": "x"}, perms=REG).json()["error"][
            "code"
        ]
        == "PORTAL_INVALID_STATUS"
    )
    ns = call(client, "POST", f"{B}/{nb.json()['id']}/no-show", perms=QUEUE)
    assert ns.json()["status"] == "no_show"

    lst = call(client, "GET", B, perms=READ).json()
    assert [x["id"] for x in lst if x["doctor_schedule_id"] == sid] == [nb.json()["id"]]
    assert call(client, "GET", f"{B}?status=booked", perms=NURSE).status_code == 403


def test_recovery_checkin(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    body = {
        "encounter_id": enc,
        "condition": "memburuk",
        "pain_score": 7,
        "medication_adherence": "terlewat",
        "channel": "telepon",
    }
    early = call(client, "POST", R, body, perms=NURSE)
    assert early.json()["error"]["code"] == "PORTAL_ENCOUNTER_NOT_FINISHED"
    for st in ("in-progress", "finished"):
        r = call(client, "POST", f"/api/v1/encounters/{enc}/status", {"status": st}, perms=DOC)
        assert r.status_code == 200, r.text
    assert call(client, "POST", R, {**body, "pain_score": 11}, perms=NURSE).status_code == 422
    assert call(client, "POST", R, body, perms=READ).status_code == 403
    bad = call(client, "POST", R, body, perms=NURSE)
    assert bad.status_code == 201, bad.text
    good = call(
        client, "POST", R, {**body, "condition": "membaik", "pain_score": 1}, perms="crm.manage"
    )
    assert good.status_code == 201
    lst = call(client, "GET", f"{R}?encounter_id={enc}", perms=READ).json()
    assert [x["condition"] for x in lst] == ["memburuk", "membaik"]
    only = call(client, "GET", f"{R}?encounter_id={enc}&condition=membaik", perms=READ).json()
    assert len(only) == 1
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("DELETE FROM recovery_checkins WHERE encounter_id = :e"), {"e": enc})
