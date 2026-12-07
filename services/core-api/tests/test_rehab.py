"""Domain 10 Rehabilitasi Medik (ADR-0023): program, sesi append-only, evaluasi sesi."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

PROGRAM = "rehab.program.write"
SESSION = "rehab.session.write"
BASE = "/api/v1/rehab/programs"


def new_program(client: TestClient, enc: str, **kw) -> dict:  # noqa: ANN003
    body = {
        "encounter_id": enc,
        "therapy_type": "fisioterapi",
        "goals": "Mampu berjalan 10 m dengan walker",
        "planned_sessions": 2,
        "sessions_per_week": 3,
        **kw,
    }
    r = call(client, "POST", BASE, body, perms=PROGRAM)
    assert r.status_code == 201, r.text
    return r.json()


def attended(enc: str) -> dict:
    return {"encounter_id": enc, "attended": True, "duration_min": 45, "interventions": "TENS"}


def test_program_rules(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    body = {"encounter_id": enc, "therapy_type": "fisioterapi", "goals": "x"}
    full = {**body, "planned_sessions": 4, "sessions_per_week": 2}
    assert call(client, "POST", BASE, full, perms=SESSION).status_code == 403
    assert call(client, "POST", BASE, body, perms=PROGRAM).status_code == 422
    p = new_program(client, enc)
    assert p["status"] == "active" and p["sessions_attended"] == 0
    dup = call(client, "POST", BASE, full, perms=PROGRAM)
    assert dup.json()["error"]["code"] == "REHAB_PROGRAM_ACTIVE_EXISTS"
    other = new_program(client, enc, therapy_type="terapi_wicara")

    stop = call(
        client, "POST", f"{BASE}/{other['id']}/close", {"outcome": "stopped"}, perms=PROGRAM
    )
    assert stop.status_code == 422
    body = {"outcome": "stopped", "note": "pasien pindah faskes"}
    r = call(client, "POST", f"{BASE}/{other['id']}/close", body, perms=PROGRAM)
    assert r.status_code == 200 and r.json()["status"] == "stopped"
    again = call(client, "POST", f"{BASE}/{other['id']}/close", body, perms=PROGRAM)
    assert again.json()["error"]["code"] == "REHAB_PROGRAM_CLOSED"

    lst = call(client, "GET", BASE, perms="patient.read").json()
    assert p["id"] in [x["id"] for x in lst] and other["id"] not in [x["id"] for x in lst]
    stopped = call(client, "GET", f"{BASE}?status=stopped", perms=SESSION).json()
    assert other["id"] in [x["id"] for x in stopped]
    by_enc = call(client, "GET", f"/api/v1/encounters/{enc}/rehab", perms=SESSION).json()
    assert [x["id"] for x in by_enc][0] == p["id"] and len(by_enc) == 2
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'rehab.program.%' ORDER BY id")
    ).scalars()
    assert list(details) == [{}, {}, {"outcome": "stopped"}]


def test_sessions_and_evaluations(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    p = new_program(client, enc)
    url = f"{BASE}/{p['id']}/sessions"
    assert call(client, "POST", url, attended(enc), perms=PROGRAM).status_code == 403
    bad = {"encounter_id": enc, "attended": True, "duration_min": 30}
    assert call(client, "POST", url, bad, perms=SESSION).status_code == 422
    miss = {"encounter_id": enc, "attended": False, "missed_reason": "sakit"}
    s0 = call(client, "POST", url, miss, perms=SESSION).json()
    visit2 = new_encounter(client, "EMER")
    s1 = call(client, "POST", url, attended(visit2), perms=SESSION).json()
    s2 = call(client, "POST", url, attended(enc), perms=SESSION).json()
    assert [s0["session_no"], s1["session_no"], s2["session_no"]] == [1, 2, 3]
    over = call(client, "POST", url, attended(enc), perms=SESSION)
    assert over.json()["error"]["code"] == "REHAB_SESSIONS_EXHAUSTED"

    ev_url = f"{BASE}/{p['id']}/evaluations"
    ev = {"session_id": s1["id"], "pain_nrs": 4, "progress": "membaik", "recommendation": "lanjut"}
    r = call(client, "POST", ev_url, ev, perms=SESSION)
    assert r.status_code == 201 and r.json()["pain_nrs"] == 4
    dup = call(client, "POST", ev_url, ev, perms=PROGRAM)
    assert dup.json()["error"]["code"] == "REHAB_SESSION_EVALUATED"
    r = call(client, "POST", ev_url, {**ev, "session_id": s0["id"]}, perms=SESSION)
    assert r.json()["error"]["code"] == "REHAB_SESSION_NOT_ATTENDED"
    final = {"progress": "membaik", "recommendation": "selesai", "pain_nrs": 11}
    assert call(client, "POST", ev_url, final, perms=PROGRAM).status_code == 422
    final["pain_nrs"] = 1
    assert call(client, "POST", ev_url, final, perms=PROGRAM).status_code == 201

    detail = call(client, "GET", f"{BASE}/{p['id']}", perms="patient.read").json()
    assert detail["program"]["sessions_attended"] == 2
    assert detail["program"]["sessions_missed"] == 1
    assert len(detail["sessions"]) == 3 and len(detail["evaluations"]) == 2
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("UPDATE rehab_sessions SET notes = 'x' WHERE id = :i"), {"i": s1["id"]})
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("DELETE FROM therapy_evaluations WHERE program_id = :i"), {"i": p["id"]})

    done = call(client, "POST", f"{BASE}/{p['id']}/close", {"outcome": "completed"}, perms=PROGRAM)
    assert done.json()["status"] == "completed"
    late = call(client, "POST", url, miss, perms=SESSION)
    assert late.json()["error"]["code"] == "REHAB_PROGRAM_CLOSED"
    assert call(client, "POST", ev_url, final, perms=SESSION).status_code == 409
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'rehab.session.record' ORDER BY id")
    ).scalars()
    assert list(details) == [{"attended": False}, {"attended": True}, {"attended": True}]
