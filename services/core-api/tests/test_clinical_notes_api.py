"""SOAP, addendum, dan diagnosis (ADR-0014) lewat identitas gateway. Butuh TEST_DATABASE_URL."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

REG = "patient.register"
DOC = "rme.soap.write,rme.icd.write,patient.read"
NURSE = "rme.cppt.write,patient.read"
SOAP = {"subjective": "Keluhan uji", "assessment": "Penilaian uji"}


@pytest.fixture
def encounter(client: TestClient, staff_id: str) -> str:
    pid = call(client, "POST", "/api/v1/patients", NEW, perms=REG).json()["id"]
    body = {"patient_id": pid, "encounter_class": "EMER", "payer_type": "umum"}
    eid = call(client, "POST", "/api/v1/encounters", body, perms=REG).json()["id"]
    r = call(
        client, "POST", f"/api/v1/encounters/{eid}/status", {"status": "in-progress"}, perms=DOC
    )
    assert r.status_code == 200
    return eid


@pytest.fixture
def icd(conn: Connection) -> None:
    conn.execute(
        text(
            "INSERT INTO icd10_codes (code, display, source_version) VALUES "
            "('U01', 'Uji satu', 'uji'), ('U02', 'Uji dua', 'uji'), ('U03', 'Uji tiga', 'uji') "
            "ON CONFLICT (code) DO UPDATE SET is_active = true"
        )
    )
    conn.execute(text("UPDATE icd10_codes SET is_active = false WHERE code = 'U03'"))


def _finish(client: TestClient, eid: str) -> None:
    r = call(client, "POST", f"/api/v1/encounters/{eid}/status", {"status": "finished"}, perms=DOC)
    assert r.status_code == 200


def test_soap_draft_lock_addendum(client: TestClient, conn: Connection, encounter: str) -> None:
    r = call(client, "POST", f"/api/v1/encounters/{encounter}/soap", SOAP, perms=DOC)
    assert r.status_code == 201
    note = r.json()
    assert note["locked_at"] is None
    path = f"/api/v1/soap-notes/{note['id']}"

    r = call(client, "PUT", path, {**SOAP, "plan": "Rencana uji"}, perms=DOC)
    assert r.json()["plan"] == "Rencana uji"
    # Addendum untuk draf ditolak.
    r = call(client, "POST", f"{path}/addenda", {"plan": "x"}, perms=DOC)
    assert r.json()["error"]["code"] == "SOAP_NOT_LOCKED"

    assert call(client, "POST", f"{path}/lock", perms=DOC).json()["locked_at"] is not None
    r = call(client, "PUT", path, SOAP, perms=DOC)
    assert r.status_code == 409 and r.json()["error"]["code"] == "SOAP_LOCKED"

    r = call(client, "POST", f"{path}/addenda", {"plan": "Tambahan"}, perms=DOC)
    assert r.status_code == 201
    add = r.json()
    assert add["amends_id"] == note["id"] and add["locked_at"] is not None
    # Addendum atas addendum menunjuk ke akar.
    r = call(client, "POST", f"/api/v1/soap-notes/{add['id']}/addenda", {"plan": "Lagi"}, perms=DOC)
    assert r.json()["amends_id"] == note["id"]

    r = call(client, "GET", f"/api/v1/encounters/{encounter}/soap", perms=NURSE)
    assert len(r.json()["soap_notes"]) == 3
    # Pendaftaran tidak boleh membaca SOAP.
    assert call(client, "GET", f"/api/v1/encounters/{encounter}/soap", perms=REG).status_code == 403

    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'soap.%'")
    ).scalars()
    dump = json.dumps(list(details))
    assert "Keluhan uji" not in dump and "Tambahan" not in dump


def test_finishing_encounter_locks_drafts(client: TestClient, encounter: str) -> None:
    note = call(client, "POST", f"/api/v1/encounters/{encounter}/soap", SOAP, perms=DOC).json()
    _finish(client, encounter)
    r = call(client, "PUT", f"/api/v1/soap-notes/{note['id']}", SOAP, perms=DOC)
    assert r.json()["error"]["code"] == "SOAP_LOCKED"
    # Kunjungan selesai: tidak bisa tambah draf, tapi addendum tetap bisa.
    r = call(client, "POST", f"/api/v1/encounters/{encounter}/soap", SOAP, perms=DOC)
    assert r.json()["error"]["code"] == "ENCOUNTER_NOT_ACTIVE"
    r = call(client, "POST", f"/api/v1/soap-notes/{note['id']}/addenda", {"plan": "x"}, perms=DOC)
    assert r.status_code == 201


def test_only_author_edits_draft(client: TestClient, conn: Connection, encounter: str) -> None:
    # Draf milik staf lain (dibuat langsung di DB) tidak boleh diubah atau dikunci pemanggil.
    other = conn.execute(
        text(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
            "SELECT 'lain.' || substr(md5(random()::text), 1, 8), 'Staf Lain', password_hash, "
            "role_id FROM staff_users LIMIT 1 RETURNING id"
        )
    ).scalar_one()
    note = conn.execute(
        text(
            "INSERT INTO soap_notes (encounter_id, author_id, plan) "
            "VALUES (:e, :a, 'milik lain') RETURNING id"
        ),
        {"e": encounter, "a": other},
    ).scalar_one()
    path = f"/api/v1/soap-notes/{note}"
    assert call(client, "PUT", path, SOAP, perms=DOC).json()["error"]["code"] == "NOT_AUTHOR"
    assert call(client, "POST", f"{path}/lock", perms=DOC).json()["error"]["code"] == "NOT_AUTHOR"
    assert call(client, "PUT", path, SOAP, perms="patient.read").status_code == 403


def test_soap_validation(client: TestClient, encounter: str) -> None:
    r = call(client, "POST", f"/api/v1/encounters/{encounter}/soap", {"plan": "  "}, perms=DOC)
    assert r.status_code == 422
    big = {"plan": "x" * 20_001}
    assert (
        call(client, "POST", f"/api/v1/encounters/{encounter}/soap", big, perms=DOC).status_code
        == 422
    )


def test_diagnoses(client: TestClient, conn: Connection, encounter: str, icd: None) -> None:
    base = f"/api/v1/encounters/{encounter}/diagnoses"
    r = call(client, "POST", base, {"icd10_code": "u01", "rank": "primary"}, perms=DOC)
    assert r.status_code == 201 and r.json()["icd10_code"] == "U01"
    dx = r.json()["id"]
    cases = [
        ({"icd10_code": "U02", "rank": "primary"}, 409, "PRIMARY_EXISTS"),
        ({"icd10_code": "U01", "rank": "secondary"}, 409, "DIAGNOSIS_EXISTS"),
        ({"icd10_code": "U03", "rank": "secondary"}, 422, "UNKNOWN_ICD10"),
        ({"icd10_code": "Z98", "rank": "secondary"}, 422, "UNKNOWN_ICD10"),
    ]
    for body, status, code in cases:
        r = call(client, "POST", base, body, perms=DOC)
        assert (r.status_code, r.json()["error"]["code"]) == (status, code), body
    assert (
        call(
            client, "POST", base, {"icd10_code": "U02", "rank": "secondary"}, perms=NURSE
        ).status_code
        == 403
    )

    r = call(client, "GET", base, perms=NURSE)
    assert [(d["icd10_code"], d["display"]) for d in r.json()["diagnoses"]] == [("U01", "Uji satu")]
    assert call(client, "GET", base, perms=REG).status_code == 403

    assert call(client, "DELETE", f"/api/v1/diagnoses/{dx}", perms=DOC).status_code == 204
    call(client, "POST", base, {"icd10_code": "U02", "rank": "primary"}, perms=DOC)
    _finish(client, encounter)
    r = call(client, "POST", base, {"icd10_code": "U01", "rank": "secondary"}, perms=DOC)
    assert r.json()["error"]["code"] == "ENCOUNTER_NOT_ACTIVE"

    dump = json.dumps(
        list(
            conn.execute(
                text("SELECT details FROM audit_events WHERE action LIKE 'diagnosis.%'")
            ).scalars()
        )
    )
    assert "U01" not in dump and "U02" not in dump
