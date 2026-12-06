"""Endpoint kunjungan lewat identitas gateway. Butuh TEST_DATABASE_URL; di-rollback."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

REG = "patient.register"
DOC = "rme.soap.write,patient.read"


@pytest.fixture
def patient(client: TestClient, staff_id: str) -> str:
    r = call(client, "POST", "/api/v1/patients", NEW, perms=REG)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def clinic(conn: Connection) -> str:
    return str(
        conn.execute(
            text("INSERT INTO clinics (code, name) VALUES (:c, 'Poli Uji') RETURNING id"),
            {"c": f"U{uuid.uuid4().hex[:8]}"},
        ).scalar_one()
    )


def _create(client: TestClient, patient: str, perms: str = REG, **over: object):  # noqa: ANN202
    body = {"patient_id": patient, "encounter_class": "EMER", "payer_type": "umum", **over}
    return call(client, "POST", "/api/v1/encounters", body, perms=perms)


def _actions(conn: Connection) -> list[tuple[str, dict]]:
    return [
        (a, d)
        for a, d in conn.execute(
            text(
                "SELECT action, details FROM audit_events WHERE action LIKE 'encounter.%' "
                "ORDER BY id"
            )
        ).all()
    ]


def test_outpatient_lifecycle(
    client: TestClient, conn: Connection, patient: str, clinic: str, staff_id: str
) -> None:
    r = _create(client, patient, encounter_class="AMB", clinic_id=clinic, practitioner_id=staff_id)
    assert r.status_code == 201, r.text
    enc = r.json()
    assert (enc["status"], enc["clinic_id"], enc["ended_at"]) == ("arrived", clinic, None)
    path = f"/api/v1/encounters/{enc['id']}/status"

    # Pendaftaran tidak boleh memulai pemeriksaan; dokter boleh.
    assert call(client, "POST", path, {"status": "in-progress"}, perms=REG).status_code == 403
    r = call(client, "POST", path, {"status": "in-progress"}, perms=DOC)
    assert r.json()["status"] == "in-progress"
    r = call(client, "POST", path, {"status": "finished"}, perms=DOC)
    assert r.json()["status"] == "finished" and r.json()["ended_at"] is not None
    # Selesai bersifat final.
    r = call(client, "POST", path, {"status": "cancelled"}, perms=REG)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "INVALID_TRANSITION"

    r = call(client, "GET", f"/api/v1/encounters/{enc['id']}", perms="patient.read")
    assert r.status_code == 200
    r = call(client, "GET", f"/api/v1/patients/{patient}/encounters", perms="patient.read")
    assert [e["id"] for e in r.json()["encounters"]] == [enc["id"]]

    actions = _actions(conn)
    assert [a for a, _ in actions] == [
        "encounter.create",
        "encounter.status",
        "encounter.status",
        "encounter.read",
        "encounter.list",
    ]
    assert actions[1][1] == {"from": "arrived", "to": "in-progress"}


def test_emergency_by_triage_nurse_and_cancel(client: TestClient, patient: str) -> None:
    r = _create(client, patient, perms="triage.write")
    assert r.status_code == 201
    # Perawat triase hanya boleh IGD.
    assert _create(client, patient, perms="triage.write", encounter_class="IMP").status_code == 403
    path = f"/api/v1/encounters/{r.json()['id']}/status"
    r = call(client, "POST", path, {"status": "cancelled"}, perms="triage.write")
    assert r.json()["status"] == "cancelled" and r.json()["ended_at"] is not None


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"encounter_class": "AMB"}, "CLINIC_REQUIRED"),
        ({"clinic_id": str(uuid.uuid4())}, "UNKNOWN_CLINIC"),
        ({"practitioner_id": str(uuid.uuid4())}, "UNKNOWN_PRACTITIONER"),
        ({"payer_type": "jamkesda"}, "VALIDATION_ERROR"),
    ],
)
def test_create_validation(client: TestClient, patient: str, over: dict, code: str) -> None:
    r = _create(client, patient, **over)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == code


def test_unknown_or_inactive_patient(client: TestClient, conn: Connection, patient: str) -> None:
    assert _create(client, str(uuid.uuid4())).json()["error"]["code"] == "UNKNOWN_PATIENT"
    conn.execute(text("UPDATE patients SET is_active = false WHERE id = :p"), {"p": patient})
    assert _create(client, patient).json()["error"]["code"] == "UNKNOWN_PATIENT"


def test_not_found_and_read_permission(client: TestClient, patient: str) -> None:
    missing = uuid.uuid4()
    assert call(client, "GET", f"/api/v1/encounters/{missing}", perms=REG).status_code == 404
    r = call(
        client, "POST", f"/api/v1/encounters/{missing}/status", {"status": "cancelled"}, perms=REG
    )
    assert r.status_code == 404
    r = call(client, "GET", f"/api/v1/patients/{uuid.uuid4()}/encounters", perms=REG)
    assert r.status_code == 404
    r = call(client, "GET", f"/api/v1/patients/{patient}/encounters", perms="vitals.write")
    assert r.status_code == 403
