"""CPPT dan tindakan ICD-9 (ADR-0014) lewat identitas gateway. Butuh TEST_DATABASE_URL."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

REG = "patient.register"
DOC = "rme.soap.write,rme.icd.write,rme.cppt.write,patient.read"
NURSE = "rme.cppt.write,patient.read"
ENTRY = {"profession": "perawat", "subjective": "Keluhan uji", "instruction": "Instruksi uji"}


@pytest.fixture
def encounter(client: TestClient, staff_id: str) -> str:
    pid = call(client, "POST", "/api/v1/patients", NEW, perms=REG).json()["id"]
    body = {"patient_id": pid, "encounter_class": "EMER", "payer_type": "umum"}
    return call(client, "POST", "/api/v1/encounters", body, perms=REG).json()["id"]


@pytest.fixture
def other_staff(conn: Connection, staff_id: str) -> str:
    return str(
        conn.execute(
            text(
                "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
                "SELECT 'lain.' || substr(md5(random()::text), 1, 8), 'Staf Lain', "
                "password_hash, role_id FROM staff_users WHERE id = :s RETURNING id"
            ),
            {"s": staff_id},
        ).scalar_one()
    )


def _entry_by(conn: Connection, encounter: str, author: str) -> str:
    return str(
        conn.execute(
            text(
                "INSERT INTO cppt_entries (encounter_id, author_id, profession, subjective) "
                "VALUES (:e, :a, 'perawat', 'uji') RETURNING id"
            ),
            {"e": encounter, "a": author},
        ).scalar_one()
    )


def _status(client: TestClient, eid: str, s: str, perms: str = DOC) -> None:
    r = call(client, "POST", f"/api/v1/encounters/{eid}/status", {"status": s}, perms=perms)
    assert r.status_code == 200, r.text


def test_cppt_create_addendum_list(client: TestClient, conn: Connection, encounter: str) -> None:
    base = f"/api/v1/encounters/{encounter}/cppt"
    r = call(client, "POST", base, ENTRY, perms=NURSE)  # kunjungan masih `arrived`
    assert r.status_code == 201
    entry = r.json()
    assert (entry["profession"], entry["verified_by"]) == ("perawat", None)

    r = call(client, "POST", f"/api/v1/cppt/{entry['id']}/addenda", ENTRY, perms=NURSE)
    add = r.json()
    assert r.status_code == 201 and add["amends_id"] == entry["id"]
    r = call(client, "POST", f"/api/v1/cppt/{add['id']}/addenda", ENTRY, perms=NURSE)
    assert r.json()["amends_id"] == entry["id"]

    assert len(call(client, "GET", base, perms=NURSE).json()["cppt_entries"]) == 3
    assert call(client, "GET", base, perms=REG).status_code == 403
    assert call(client, "POST", base, ENTRY, perms=REG).status_code == 403
    assert (
        call(client, "POST", base, {**ENTRY, "profession": "kasir"}, perms=NURSE).status_code == 422
    )
    assert call(client, "POST", base, {"profession": "perawat"}, perms=NURSE).status_code == 422

    _status(client, encounter, "cancelled", perms=REG)
    r = call(client, "POST", base, ENTRY, perms=NURSE)
    assert r.json()["error"]["code"] == "ENCOUNTER_NOT_ACTIVE"
    # Addendum tetap bisa setelah kunjungan ditutup.
    r = call(client, "POST", f"/api/v1/cppt/{entry['id']}/addenda", ENTRY, perms=NURSE)
    assert r.status_code == 201

    dump = json.dumps(
        list(
            conn.execute(
                text("SELECT details FROM audit_events WHERE action LIKE 'cppt.%'")
            ).scalars()
        )
    )
    assert "Keluhan uji" not in dump and "Instruksi uji" not in dump


def test_cppt_verification_rules(
    client: TestClient, conn: Connection, encounter: str, other_staff: str, staff_id: str
) -> None:
    own = call(client, "POST", f"/api/v1/encounters/{encounter}/cppt", ENTRY, perms=DOC).json()
    r = call(client, "POST", f"/api/v1/cppt/{own['id']}/verify", perms=DOC)
    assert r.json()["error"]["code"] == "SELF_VERIFY"

    theirs = _entry_by(conn, encounter, other_staff)
    path = f"/api/v1/cppt/{theirs}/verify"
    assert call(client, "POST", path, perms=NURSE).status_code == 403  # perawat bukan dokter

    # DPJP tercatat = staf lain → pemanggil ditolak.
    conn.execute(
        text("UPDATE encounters SET practitioner_id = :o WHERE id = :e"),
        {"o": other_staff, "e": encounter},
    )
    assert call(client, "POST", path, perms=DOC).json()["error"]["code"] == "NOT_DPJP"
    conn.execute(
        text("UPDATE encounters SET practitioner_id = :s WHERE id = :e"),
        {"s": staff_id, "e": encounter},
    )
    r = call(client, "POST", path, perms=DOC)
    assert r.status_code == 200 and r.json()["verified_by"] == staff_id
    assert call(client, "POST", path, perms=DOC).json()["error"]["code"] == "ALREADY_VERIFIED"
    missing = "/api/v1/cppt/00000000-0000-0000-0000-000000000000/verify"
    assert call(client, "POST", missing, perms=DOC).status_code == 404


@pytest.fixture
def icd9(conn: Connection) -> None:
    conn.execute(
        text(
            "INSERT INTO icd9cm_codes (code, display, source_version, is_active) VALUES "
            "('99.01', 'Uji tindakan', 'uji', true), ('99.02', 'Uji nonaktif', 'uji', false) "
            "ON CONFLICT (code) DO UPDATE SET is_active = EXCLUDED.is_active"
        )
    )


def test_procedures(client: TestClient, conn: Connection, encounter: str, icd9: None) -> None:
    base = f"/api/v1/encounters/{encounter}/procedures"
    body = {"icd9cm_code": "99.01"}
    assert (
        call(client, "POST", base, body, perms=DOC).json()["error"]["code"]
        == "ENCOUNTER_NOT_ACTIVE"
    )
    _status(client, encounter, "in-progress")

    r = call(client, "POST", base, body, perms=DOC)
    assert r.status_code == 201 and r.json()["display"] == "Uji tindakan"
    proc = r.json()["id"]
    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    cases = [
        ({"icd9cm_code": "99.02"}, "UNKNOWN_ICD9CM"),
        ({"icd9cm_code": "88.88"}, "UNKNOWN_ICD9CM"),
        ({**body, "performed_at": future}, "INVALID_PERFORMED_AT"),
        ({**body, "performed_at": "2000-01-01T00:00:00+00:00"}, "INVALID_PERFORMED_AT"),
        ({**body, "performed_at": "2026-12-06T10:00:00"}, "INVALID_PERFORMED_AT"),
    ]
    for b, code in cases:
        r = call(client, "POST", base, b, perms=DOC)
        assert (r.status_code, r.json()["error"]["code"]) == (422, code), b
    assert call(client, "POST", base, body, perms=NURSE).status_code == 403

    assert len(call(client, "GET", base, perms=NURSE).json()["procedures"]) == 1
    assert call(client, "GET", base, perms=REG).status_code == 403
    assert call(client, "DELETE", f"/api/v1/procedures/{proc}", perms=DOC).status_code == 204
    assert call(client, "DELETE", f"/api/v1/procedures/{proc}", perms=DOC).status_code == 404

    call(client, "POST", base, body, perms=DOC)
    _status(client, encounter, "finished")
    assert (
        call(client, "POST", base, body, perms=DOC).json()["error"]["code"]
        == "ENCOUNTER_NOT_ACTIVE"
    )
    dump = json.dumps(
        list(
            conn.execute(
                text("SELECT details FROM audit_events WHERE action LIKE 'procedure.%'")
            ).scalars()
        )
    )
    assert "99.01" not in dump
