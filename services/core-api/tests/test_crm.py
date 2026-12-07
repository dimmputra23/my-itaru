"""Domain 12 CRM (ADR-0025): keluhan, tindak lanjut, survei kepuasan append-only, ringkasan."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

CRM = "crm.manage"
EXEC = "dashboard.executive.read"
DOC = "rme.soap.write"
C = "/api/v1/crm/complaints"
F = "/api/v1/crm/followups"
S = "/api/v1/crm/surveys"


def test_complaint_followup_lifecycle(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    body = {
        "encounter_id": enc,
        "channel": "telepon",
        "category": "biaya",
        "severity": "tinggi",
        "description": "Tagihan tidak sesuai",
    }
    assert call(client, "POST", C, body, perms=EXEC).status_code == 403
    r = call(client, "POST", C, body, perms=CRM)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "open" and c["patient_id"] and c["received_by_name"]
    anon = {**body, "encounter_id": None, "channel": "kotak_saran", "severity": "rendah"}
    a = call(client, "POST", C, anon, perms=CRM).json()
    assert a["patient_id"] is None
    mismatch = {**body, "patient_id": a["id"]}
    assert call(client, "POST", C, mismatch, perms=CRM).status_code == 422

    url = f"{C}/{c['id']}"
    assert call(client, "POST", f"{url}/close", perms=CRM).json()["error"]["code"] == (
        "CRM_INVALID_STATUS"
    )
    assert call(client, "POST", f"{url}/start", perms=CRM).json()["status"] == "in_progress"
    bad = {
        "complaint_id": c["id"],
        "purpose": "kontrol",
        "method": "telepon",
        "due_date": "2026-12-10",
    }
    assert call(client, "POST", F, bad, perms=CRM).status_code == 422
    fu = call(client, "POST", F, {**bad, "purpose": "keluhan"}, perms=CRM)
    assert fu.status_code == 201, fu.text
    assert fu.json()["patient_id"] == c["patient_id"]
    assert call(client, "POST", f"{url}/resolve", {"resolution": ""}, perms=CRM).status_code == 422
    res = call(client, "POST", f"{url}/resolve", {"resolution": "Tagihan dikoreksi"}, perms=CRM)
    assert res.json()["status"] == "resolved" and res.json()["resolved_at"]
    pending = call(client, "POST", f"{url}/close", perms=CRM)
    assert pending.json()["error"]["code"] == "CRM_FOLLOWUP_PENDING"
    fid = fu.json()["id"]
    done = call(client, "POST", f"{F}/{fid}/complete", {"outcome": "tercapai"}, perms=CRM).json()
    assert done["status"] == "done"
    again = call(client, "POST", f"{F}/{fid}/cancel", {"reason": "x"}, perms=CRM)
    assert again.status_code == 409
    assert call(client, "POST", f"{url}/close", perms=CRM).json()["status"] == "closed"
    late = call(client, "POST", F, {**bad, "purpose": "keluhan"}, perms=CRM)
    assert late.json()["error"]["code"] == "CRM_INVALID_STATUS"

    open_ids = [x["id"] for x in call(client, "GET", C, perms=EXEC).json()]
    assert a["id"] in open_ids and c["id"] not in open_ids
    detail = call(client, "GET", url, perms=EXEC).json()
    assert len(detail["followups"]) == 1

    post = {
        "encounter_id": enc,
        "purpose": "pasca_rawat",
        "method": "whatsapp",
        "due_date": "2026-12-09",
    }
    p = call(client, "POST", F, post, perms=CRM).json()
    assert p["id"] in [x["id"] for x in call(client, "GET", F, perms=EXEC).json()]
    assert (
        call(client, "POST", f"{F}/{p['id']}/cancel", {"reason": ""}, perms=CRM).status_code == 422
    )
    cx = call(client, "POST", f"{F}/{p['id']}/cancel", {"reason": "nomor salah"}, perms=CRM)
    assert cx.json()["status"] == "cancelled" and cx.json()["notes"] == "nomor salah"

    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'crm.%' ORDER BY id")
    ).scalars()
    assert set(map(str, details)) == {"{}"}


def test_survey_and_summary(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    body = {"encounter_id": enc, "overall_score": 5, "nps": 10, "channel": "petugas"}
    early = call(client, "POST", S, body, perms=CRM)
    assert early.json()["error"]["code"] == "ENCOUNTER_NOT_FINISHED"
    for st in ("in-progress", "finished"):
        r = call(client, "POST", f"/api/v1/encounters/{enc}/status", {"status": st}, perms=DOC)
        assert r.status_code == 200, r.text
    assert call(client, "POST", S, {**body, "overall_score": 6}, perms=CRM).status_code == 422
    r = call(client, "POST", S, body, perms=CRM)
    assert r.status_code == 201, r.text
    assert call(client, "POST", S, body, perms=CRM).json()["error"]["code"] == "CRM_SURVEY_EXISTS"
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(text("UPDATE satisfaction_surveys SET overall_score = 1"))

    enc2 = new_encounter(client, "EMER")
    for st in ("in-progress", "finished"):
        call(client, "POST", f"/api/v1/encounters/{enc2}/status", {"status": st}, perms=DOC)
    call(client, "POST", S, {**body, "encounter_id": enc2, "overall_score": 2, "nps": 3}, perms=CRM)

    assert r.json()["id"] in [x["id"] for x in call(client, "GET", S, perms=EXEC).json()]
    summary = call(client, "GET", "/api/v1/crm/summary", perms=EXEC).json()
    assert summary["surveys"] >= 2 and summary["avg_score"] is not None
    bad = call(
        client, "GET", "/api/v1/crm/summary?date_from=2026-12-10&date_to=2026-12-01", perms=EXEC
    )
    assert bad.status_code == 422
