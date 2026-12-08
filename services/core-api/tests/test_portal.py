"""Domain 13 Patient Portal (ADR-0026): akun & kartu, booking, check-in, intake, recovery."""

import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

from core_api.config import get_settings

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


def test_medication_reminder_requires_consent_and_queues_generic_message(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    enc = new_encounter(client, "EMER")
    patient_id = conn.execute(
        text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": enc}
    ).scalar_one()
    for st in ("in-progress", "finished"):
        response = call(
            client,
            "POST",
            f"/api/v1/encounters/{enc}/status",
            {"status": st},
            perms=DOC,
        )
        assert response.status_code == 200

    url = f"/api/v1/portal/encounters/{enc}/medication-reminders"
    key = str(uuid.uuid4())
    base_settings = client.app.dependency_overrides[get_settings]
    without_gateway = call(
        client,
        "POST",
        url,
        {"consent_confirmed": True, "idempotency_key": key},
        perms=NURSE,
    )
    assert without_gateway.status_code == 503

    client.app.dependency_overrides[get_settings] = lambda: base_settings().model_copy(
        update={
            "wa_gateway_url": "https://wa.example.test",
            "wa_gateway_token": SecretStr("test-token"),
        }
    )
    no_medicine = call(
        client,
        "POST",
        url,
        {"consent_confirmed": True, "idempotency_key": key},
        perms=NURSE,
    )
    assert no_medicine.status_code == 409
    assert no_medicine.json()["error"]["code"] == "PORTAL_NO_DISPENSED_MEDICATION"

    conn.execute(
        text("UPDATE patients SET phone = '+6281234567890' WHERE id = :id"),
        {"id": patient_id},
    )
    item_id = conn.execute(
        text(
            "INSERT INTO items_catalog (code, name, uom, kind) "
            "VALUES (:code, 'Nama obat uji', 'tablet', 'obat') RETURNING id"
        ),
        {"code": f"OB{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    rx_id = conn.execute(
        text(
            "INSERT INTO prescriptions "
            "(encounter_id, patient_id, prescriber_id, setting, status, reviewed_by, reviewed_at, "
            "dispensed_by, dispensed_at, dispensed_location) "
            "VALUES (:enc, :patient, :by, 'ralan', 'dispensed', :by, now(), :by, now(), "
            "'depo_ralan') RETURNING id"
        ),
        {"enc": enc, "patient": patient_id, "by": staff_id},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO prescription_items (prescription_id, item_id, quantity, signa) "
            "VALUES (:rx, :item, 7, '1 kali sehari')"
        ),
        {"rx": rx_id, "item": item_id},
    )

    missing_consent = call(client, "POST", url, {"idempotency_key": str(uuid.uuid4())}, perms=NURSE)
    assert missing_consent.status_code == 422
    assert (
        call(
            client,
            "POST",
            url,
            {"consent_confirmed": True, "idempotency_key": key},
            perms=READ,
        ).status_code
        == 403
    )

    queued = call(
        client,
        "POST",
        url,
        {"consent_confirmed": True, "idempotency_key": key},
        perms=NURSE,
    )
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "pending"
    assert "+6281234567890" not in queued.text
    assert "Nama obat uji" not in queued.text
    repeated = call(
        client,
        "POST",
        url,
        {"consent_confirmed": True, "idempotency_key": key},
        perms=NURSE,
    )
    assert repeated.status_code == 202 and repeated.json()["id"] == queued.json()["id"]
    stored = conn.execute(
        text("SELECT recipient, message_text FROM wa_message_outbox WHERE id = :id"),
        {"id": queued.json()["id"]},
    ).one()
    assert stored.recipient == "+6281234567890"
    assert "Nama obat uji" not in stored.message_text
    assert "+6281234567890" not in stored.message_text
    audit = conn.execute(
        text(
            "SELECT action, details FROM audit_events "
            "WHERE resource_type = 'wa_message_outbox' AND resource_id = :id"
        ),
        {"id": queued.json()["id"]},
    ).one()
    assert audit.action == "portal.medication_reminder.enqueue"
    assert audit.details == {"encounter_id": enc, "consent_confirmed": True}
