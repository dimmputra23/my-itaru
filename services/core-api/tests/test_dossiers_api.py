"""Endpoint dossier + trigger kunci (ADR-0015) di Postgres nyata. Butuh TEST_DATABASE_URL."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_cppt_procedures_api import REG, _status
from test_dossier_forms import MORSE_MAX
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

NURSE = "nursing.care.write,patient.read"
DOC = "rme.soap.write,patient.read"


@pytest.fixture
def encounter(client: TestClient, staff_id: str) -> str:
    pid = call(client, "POST", "/api/v1/patients", NEW, perms=REG).json()["id"]
    body = {"patient_id": pid, "encounter_class": "EMER", "payer_type": "umum"}
    return call(client, "POST", "/api/v1/encounters", body, perms=REG).json()["id"]


def _create(client: TestClient, eid: str, form: str, data: dict, perms: str = NURSE):  # noqa: ANN202
    body = {"form_code": form, "data": data}
    return call(client, "POST", f"/api/v1/encounters/{eid}/dossiers", body, perms=perms)


def _audit(conn: Connection, prefix: str) -> list[dict]:
    return list(
        conn.execute(
            text("SELECT details FROM audit_events WHERE action LIKE :a ORDER BY id"),
            {"a": prefix + "%"},
        ).scalars()
    )


def test_draft_update_finalize_addendum(
    client: TestClient, conn: Connection, encounter: str
) -> None:
    r = _create(client, encounter, "risiko_jatuh_morse", {"riwayat_jatuh": "ya"})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["score"] is None and d["finalized_at"] is None
    assert "status_mental" in d["missing_required"]
    did = d["id"]

    r = call(client, "POST", f"/api/v1/dossiers/{did}/finalize", perms=NURSE)
    assert r.status_code == 422 and r.json()["error"]["code"] == "DOSSIER_INCOMPLETE"

    r = call(client, "PUT", f"/api/v1/dossiers/{did}", {"data": MORSE_MAX}, perms=NURSE)
    assert r.status_code == 200, r.text
    assert (r.json()["score"], r.json()["score_band"]) == (125.0, "tinggi")
    assert r.json()["score_label"] == "Risiko tinggi" and r.json()["missing_required"] == []

    r = call(client, "POST", f"/api/v1/dossiers/{did}/finalize", perms=NURSE)
    assert r.status_code == 200 and r.json()["finalized_at"]
    r = call(client, "PUT", f"/api/v1/dossiers/{did}", {"data": MORSE_MAX}, perms=NURSE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "DOSSIER_FINAL"

    fixed = {**MORSE_MAX, "status_mental": "sadar"}
    r = call(client, "POST", f"/api/v1/dossiers/{did}/addenda", {"data": fixed}, perms=NURSE)
    assert r.status_code == 201, r.text
    add = r.json()
    assert add["amends_id"] == did and add["score"] == 110.0 and add["finalized_at"]
    # Addendum atas addendum tetap merujuk akar.
    r = call(client, "POST", f"/api/v1/dossiers/{add['id']}/addenda", {"data": fixed}, perms=NURSE)
    assert r.json()["amends_id"] == did
    r = call(client, "POST", f"/api/v1/dossiers/{did}/addenda", {"data": {}}, perms=NURSE)
    assert r.status_code == 422 and r.json()["error"]["code"] == "DOSSIER_INCOMPLETE"

    base = f"/api/v1/encounters/{encounter}/dossiers"
    r = call(client, "GET", base + "?form_code=risiko_jatuh_morse", perms=DOC)
    listed = r.json()["dossiers"]
    assert len(listed) == 3 and did in {x["id"] for x in listed}
    assert call(client, "GET", base + "?form_code=dnr", perms=DOC).json()["dossiers"] == []
    assert call(client, "GET", f"/api/v1/dossiers/{did}", perms=DOC).status_code == 200

    details = _audit(conn, "dossier.")
    assert {"form_code": "risiko_jatuh_morse"} in details
    blob = json.dumps(details)
    assert all(k not in blob for k in ("riwayat_jatuh", "score", "tinggi", "furnitur"))


def test_permissions_and_authorship(client: TestClient, conn: Connection, encounter: str) -> None:
    # Perawat tidak boleh menulis DNR; dokter tidak boleh menulis fluid balance.
    assert _create(client, encounter, "dnr", {}, perms=NURSE).status_code == 403
    assert _create(client, encounter, "fluid_balance", {}, perms=DOC).status_code == 403
    r = _create(client, encounter, "tidak_ada", {})
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_FORM"
    other = conn.execute(
        text(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
            "SELECT 'lain.' || substr(md5(random()::text), 1, 8), 'Staf Lain', password_hash, "
            "role_id FROM staff_users LIMIT 1 RETURNING id"
        )
    ).scalar_one()
    did = conn.execute(
        text(
            "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, data, "
            "author_id) VALUES (:e, 'risiko_jatuh_morse', 1, '{}', :o) RETURNING id"
        ),
        {"e": encounter, "o": other},
    ).scalar_one()
    r = call(client, "PUT", f"/api/v1/dossiers/{did}", {"data": {}}, perms=NURSE)
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_AUTHOR"
    assert call(client, "GET", f"/api/v1/dossiers/{did}", perms=NURSE).status_code == 200
    assert (
        call(client, "GET", f"/api/v1/dossiers/{did}", perms="nursing.care.write").status_code
        == 403
    )


def test_validation_does_not_echo(client: TestClient, encounter: str) -> None:
    r = _create(client, encounter, "general_consent", {"Budi Santoso": "x"})
    assert r.status_code == 422 and "Budi" not in r.text
    r = _create(client, encounter, "general_consent", {"saksi_nama": 3})
    assert r.status_code == 422 and "saksi_nama" in r.json()["error"]["message"]


def test_closing_encounter_finalizes_drafts(
    client: TestClient, conn: Connection, encounter: str
) -> None:
    did = _create(client, encounter, "risiko_jatuh_morse", {"riwayat_jatuh": "ya"}).json()["id"]
    _status(client, encounter, "cancelled", perms=REG)
    d = call(client, "GET", f"/api/v1/dossiers/{did}", perms=DOC).json()
    assert d["finalized_at"] and "status_mental" in d["missing_required"]
    r = _create(client, encounter, "risiko_jatuh_morse", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ENCOUNTER_NOT_ACTIVE"
    # Addendum tetap bisa setelah kunjungan ditutup.
    r = call(client, "POST", f"/api/v1/dossiers/{did}/addenda", {"data": MORSE_MAX}, perms=NURSE)
    assert r.status_code == 201


def _fails(conn: Connection, sql: str, params: dict) -> None:
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text(sql), params)
    sp.rollback()


def test_triggers(client: TestClient, conn: Connection, encounter: str) -> None:
    did = _create(client, encounter, "risiko_jatuh_morse", MORSE_MAX).json()["id"]
    draft = _create(client, encounter, "risiko_jatuh_morse", {}).json()["id"]
    _fails(conn, "UPDATE clinical_dossiers SET form_code = 'dnr' WHERE id = :id", {"id": draft})
    # Addendum ke draf ditolak (CHECK + trigger).
    _fails(
        conn,
        "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, data, "
        "author_id, amends_id, finalized_at) SELECT encounter_id, form_code, 1, '{}', author_id, "
        "id, now() FROM clinical_dossiers WHERE id = :id",
        {"id": draft},
    )
    call(client, "POST", f"/api/v1/dossiers/{did}/finalize", perms=NURSE)
    _fails(conn, "UPDATE clinical_dossiers SET data = '{}' WHERE id = :id", {"id": did})
    _fails(conn, "DELETE FROM clinical_dossiers WHERE id = :id", {"id": did})
    _fails(conn, "TRUNCATE clinical_dossiers", {})
    # Addendum ke form lain ditolak.
    _fails(
        conn,
        "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, data, "
        "author_id, amends_id, finalized_at) SELECT encounter_id, 'dnr', 1, '{}', author_id, "
        "id, now() FROM clinical_dossiers WHERE id = :id",
        {"id": did},
    )
    _fails(
        conn,
        "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, data, "
        "author_id) SELECT encounter_id, form_code, 1, '[]', author_id "
        "FROM clinical_dossiers WHERE id = :id",
        {"id": did},
    )
    # Draf masih boleh dihapus (belum final).
    conn.execute(text("DELETE FROM clinical_dossiers WHERE id = :id"), {"id": draft})


def test_forms_catalog(client: TestClient) -> None:
    r = call(client, "GET", "/api/v1/dossier-forms", perms="")
    assert r.status_code == 200
    forms = {f["code"]: f for f in r.json()["forms"]}
    assert len(forms) == 24 and forms["barthel_index"]["score"]["bands"][-1]["code"] == "mandiri"
