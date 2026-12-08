"""Domain 14 Multi-Branch (ADR-0027): cabang, konfigurasi, transfer antar cabang."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_branch_scope import _place
from test_icu import new_encounter
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ADMIN = "admin.branches.manage"
REG = "patient.register"
B = "/api/v1/branches"
T = "/api/v1/branch-transfers"


def _branch(client: TestClient, code: str, main: bool = False) -> dict:
    body = {"code": code, "name": f"Cabang {code}", "kind": "klinik", "is_main": main}
    r = call(client, "POST", B, body, perms=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()


def test_branch_admin_and_configs(client: TestClient, conn: Connection, staff_id: str) -> None:
    body = {"code": "ZZ01", "name": "Induk", "kind": "rumah_sakit", "is_main": True}
    assert call(client, "POST", B, body, perms=REG).status_code == 403
    assert call(client, "POST", B, {**body, "code": "zz"}, perms=ADMIN).status_code == 422
    main = _branch(client, "ZZ01", main=True)
    assert call(client, "POST", B, body, perms=ADMIN).json()["error"]["code"] == (
        "BRANCH_CODE_TAKEN"
    )
    other = _branch(client, "ZZ02", main=True)
    assert call(client, "GET", B, perms=REG).json()[0]["id"] == other["id"]
    old = call(client, "PATCH", f"{B}/{main['id']}", {"status": "inactive"}, perms=ADMIN)
    assert old.json()["status"] == "inactive" and not old.json()["is_main"]
    off = call(client, "PATCH", f"{B}/{other['id']}", {"status": "inactive"}, perms=ADMIN)
    assert off.json()["error"]["code"] == "BRANCH_MAIN_INACTIVE"
    assert (
        call(client, "PATCH", f"{B}/{other['id']}", {"name": None}, perms=ADMIN).status_code == 422
    )
    ids = [b["id"] for b in call(client, "GET", B, perms=REG).json()]
    assert main["id"] not in ids
    assert main["id"] in [
        b["id"] for b in call(client, "GET", f"{B}?include_inactive=true", perms=REG).json()
    ]

    cfg = f"{B}/{other['id']}/configs"
    assert (
        call(client, "PUT", f"{cfg}/timezone", {"value": "Mars/X"}, perms=ADMIN).status_code == 422
    )
    assert call(client, "PUT", f"{cfg}/api_secret", {"value": "x"}, perms=ADMIN).status_code == 422
    r = call(client, "PUT", f"{cfg}/timezone", {"value": "Asia/Makassar"}, perms=ADMIN)
    assert r.status_code == 200 and r.json()[0]["value"] == "Asia/Makassar"
    r = call(client, "PUT", f"{cfg}/timezone", {"value": "Asia/Jayapura"}, perms=ADMIN)
    assert len(r.json()) == 1 and r.json()[0]["value"] == "Asia/Jayapura"
    assert call(client, "GET", cfg, perms=REG).status_code == 403
    assert call(client, "DELETE", f"{cfg}/timezone", perms=ADMIN).json() == []
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("UPDATE branches SET is_main = true WHERE id = :id"), {"id": main["id"]})


def test_cross_branch_transfer_lifecycle(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    a, b = _branch(client, "ZZ11"), _branch(client, "ZZ12")
    enc = new_encounter(client, "EMER")
    body = {
        "encounter_id": enc,
        "from_branch_id": a["id"],
        "to_branch_id": b["id"],
        "reason": "Butuh CT",
    }
    assert call(client, "POST", T, {**body, "to_branch_id": a["id"]}, perms=REG).status_code == 422
    assert call(client, "POST", T, {**body, "encounter_id": None}, perms=REG).status_code == 422
    assert call(client, "POST", T, body, perms="patient.read").status_code == 403
    r = call(client, "POST", T, body, perms=REG)
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["status"] == "requested" and t["patient_id"] and t["to_branch_name"] == "Cabang ZZ12"
    url = f"{T}/{t['id']}"
    assert call(client, "POST", f"{url}/complete", perms=REG).json()["error"]["code"] == (
        "BRANCH_TRANSFER_INVALID_STATUS"
    )
    assert call(client, "POST", f"{url}/accept", perms=REG).json()["status"] == "accepted"
    done = call(client, "POST", f"{url}/complete", perms=REG).json()
    assert done["status"] == "completed" and done["completed_at"] and done["decided_by_name"]
    arrival = conn.execute(
        text(
            "SELECT patient_id, branch_id, encounter_class, status, payer_type, clinic_id "
            "FROM encounters WHERE id = :id"
        ),
        {"id": done["destination_encounter_id"]},
    ).one()
    assert str(arrival.patient_id) == t["patient_id"] and str(arrival.branch_id) == b["id"]
    assert (arrival.encounter_class, arrival.status, arrival.clinic_id) == ("EMER", "arrived", None)
    listed = call(client, "GET", f"{T}?status=completed&branch_id={b['id']}", perms="patient.read")
    assert [x["id"] for x in listed.json()] == [t["id"]]

    t2 = call(client, "POST", T, {**body, "patient_id": t["patient_id"]}, perms=REG).json()
    assert (
        call(client, "POST", f"{T}/{t2['id']}/reject", {"note": ""}, perms=REG).status_code == 422
    )
    rej = call(client, "POST", f"{T}/{t2['id']}/reject", {"note": "Penuh"}, perms=REG).json()
    assert rej["status"] == "rejected" and rej["decision_note"] == "Penuh"
    call(client, "PATCH", f"{B}/{b['id']}", {"status": "inactive"}, perms=ADMIN)
    assert call(client, "POST", T, body, perms=REG).json()["error"]["code"] == "BRANCH_INACTIVE"
    actions = (
        conn.execute(text("SELECT action FROM audit_events WHERE action LIKE 'branch.transfer.%'"))
        .scalars()
        .all()
    )
    assert {
        "branch.transfer.create",
        "branch.transfer.completed",
        "branch.transfer.rejected",
    } <= set(actions)


def test_transfer_complete_scoped_to_destination(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    a, b = _branch(client, "ZZ21"), _branch(client, "ZZ22")
    enc = new_encounter(client, "IMP")
    body = {"encounter_id": enc, "from_branch_id": a["id"], "to_branch_id": b["id"], "reason": "x"}
    url = f"{T}/{call(client, 'POST', T, body, perms=REG).json()['id']}"
    call(client, "POST", f"{url}/accept", perms=REG)
    _place(conn, staff_id, a["id"])
    r = call(client, "POST", f"{url}/complete", perms=REG)
    assert r.status_code == 403 and r.json()["error"]["code"] == "BRANCH_FORBIDDEN"
    _place(conn, staff_id, b["id"])
    done = call(client, "POST", f"{url}/complete", perms=REG).json()
    cls = conn.execute(
        text("SELECT encounter_class FROM encounters WHERE id = :id"),
        {"id": done["destination_encounter_id"]},
    ).scalar_one()
    assert cls == "IMP"
