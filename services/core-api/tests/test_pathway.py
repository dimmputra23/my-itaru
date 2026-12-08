"""Domain 19 Clinical Pathway (ADR-0032): templat beku, catatan langkah append-only."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

TEMPLATE = "pathway.template.manage"
RECORD = "rme.cppt.write"
BASE = "/api/v1/pathways/templates"
STEPS = [
    {"day_no": 1, "category": "asesmen", "activity": "Asesmen awal medis & keperawatan"},
    {"day_no": 1, "category": "laboratorium", "activity": "Darah lengkap"},
    {"day_no": 2, "category": "rencana_pulang", "activity": "Edukasi pulang"},
]


def new_template(client: TestClient, code: str, **kw) -> dict:  # noqa: ANN003
    body = {"code": code, "name": "Pneumonia dewasa", "los_days": 2, "steps": STEPS, **kw}
    r = call(client, "POST", BASE, body, perms=TEMPLATE)
    assert r.status_code == 201, r.text
    return r.json()


def test_templates(client: TestClient, conn: Connection, staff_id: str) -> None:
    body = {"code": "CP-UJI", "name": "x", "los_days": 2, "steps": STEPS}
    assert call(client, "POST", BASE, body, perms=RECORD).status_code == 403
    assert call(client, "POST", BASE, {**body, "los_days": 1}, perms=TEMPLATE).status_code == 422
    assert call(client, "POST", BASE, {**body, "code": "cp uji"}, perms=TEMPLATE).status_code == 422
    unknown = call(client, "POST", BASE, {**body, "icd10_code": "Z99.9"}, perms=TEMPLATE)
    assert unknown.json()["error"]["code"] == "ICD10_UNKNOWN"
    t = new_template(client, "CP-UJI")
    assert t["template"]["step_count"] == 3
    assert [(s["day_no"], s["seq"]) for s in t["steps"]] == [(1, 1), (1, 2), (2, 1)]
    dup = call(client, "POST", BASE, body, perms=TEMPLATE)
    assert dup.json()["error"]["code"] == "PATHWAY_CODE_EXISTS"

    tid = t["template"]["id"]
    off = call(client, "POST", f"{BASE}/{tid}/status", {"is_active": False}, perms=TEMPLATE)
    assert off.json()["is_active"] is False
    active = call(client, "GET", BASE, perms="patient.read").json()
    assert tid not in [x["id"] for x in active]
    every = call(client, "GET", f"{BASE}?active=false", perms=RECORD).json()
    assert tid in [x["id"] for x in every]
    detail = call(client, "GET", f"{BASE}/{tid}", perms=RECORD).json()
    assert len(detail["steps"]) == 3
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'pathway.template.%' ORDER BY id")
    ).scalars()
    assert list(details) == [{"steps": 3}, {"is_active": False}]


def test_encounter_records(client: TestClient, conn: Connection, staff_id: str) -> None:
    t = new_template(client, "CP-REC")
    other = new_template(client, "CP-LAIN")
    s1, s2, s3 = (s["id"] for s in t["steps"])
    enc = new_encounter(client, "EMER")
    url = f"/api/v1/encounters/{enc}/pathway"
    empty = call(client, "GET", url, perms="patient.read").json()
    assert empty["template"] is None and empty["records"] == []

    ok = {"step_id": s1, "outcome": "achieved"}
    assert call(client, "POST", f"{url}/records", ok, perms=TEMPLATE).status_code == 403
    no_reason = {"step_id": s2, "outcome": "variance", "variance_kind": "sistem"}
    assert call(client, "POST", f"{url}/records", no_reason, perms=RECORD).status_code == 422
    r = call(client, "POST", f"{url}/records", ok, perms=RECORD)
    assert r.status_code == 201 and r.json()["template"]["id"] == t["template"]["id"]
    again = call(client, "POST", f"{url}/records", ok, perms=RECORD)
    assert again.json()["error"]["code"] == "PATHWAY_STEP_RECORDED"
    wrong = {"step_id": other["steps"][0]["id"], "outcome": "achieved"}
    mismatch = call(client, "POST", f"{url}/records", wrong, perms=RECORD)
    assert mismatch.json()["error"]["code"] == "PATHWAY_TEMPLATE_MISMATCH"
    var = {**no_reason, "reason": "Reagen habis"}
    view = call(client, "POST", f"{url}/records", var, perms=RECORD).json()
    assert [x["outcome"] for x in view["records"]] == ["achieved", "variance"]
    assert len(view["steps"]) == 3

    # Templat nonaktif tetap bisa diteruskan di kunjungan yang sudah memakainya.
    tid = t["template"]["id"]
    call(client, "POST", f"{BASE}/{tid}/status", {"is_active": False}, perms=TEMPLATE)
    last = call(
        client, "POST", f"{url}/records", {"step_id": s3, "outcome": "achieved"}, perms=RECORD
    )
    assert last.status_code == 201
    enc2 = new_encounter(client, "EMER")
    fresh = call(client, "POST", f"/api/v1/encounters/{enc2}/pathway/records", ok, perms=RECORD)
    assert fresh.json()["error"]["code"] == "PATHWAY_TEMPLATE_INACTIVE"

    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("UPDATE pathway_variances SET reason = 'x' WHERE encounter_id = :e"), {"e": enc}
        )
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO pathway_variances (encounter_id, template_id, step_id, outcome, "
                "recorded_by, recorded_at) VALUES (:e, :t, :s, 'achieved', :by, now())"
            ),
            {"e": enc2, "t": other["template"]["id"], "s": s1, "by": staff_id},
        )

    call(
        client,
        "POST",
        f"/api/v1/encounters/{enc2}/status",
        {"status": "cancelled"},
        perms="patient.register",
    )
    closed = call(client, "POST", f"/api/v1/encounters/{enc2}/pathway/records", ok, perms=RECORD)
    assert closed.json()["error"]["code"] == "ENCOUNTER_NOT_ACTIVE"
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'pathway.step.record' ORDER BY id")
    ).scalars()
    assert list(details) == [
        {"outcome": "achieved", "variance_kind": None},
        {"outcome": "variance", "variance_kind": "sistem"},
        {"outcome": "achieved", "variance_kind": None},
    ]
