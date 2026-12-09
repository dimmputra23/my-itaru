"""Domain 11 Telemedicine (ADR-0024): sesi, catatan SOAP append-only, e-resep sesi, video 503."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call
from test_pharmacy import item

from core_api.config import get_settings
from core_api.main import app

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

SOAP = "rme.soap.write"
BASE = "/api/v1/telemedicine/sessions"
WHEN = "2026-12-07T09:00:00+07:00"


def new_session(client: TestClient, enc: str) -> dict:
    body = {"encounter_id": enc, "scheduled_at": WHEN, "chief_complaint": "Kontrol"}
    r = call(client, "POST", BASE, body, perms=SOAP)
    assert r.status_code == 201, r.text
    return r.json()


def test_session_lifecycle(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client, "EMER")
    body = {"encounter_id": enc, "scheduled_at": WHEN}
    assert call(client, "POST", BASE, body, perms="patient.read").status_code == 403
    s = new_session(client, enc)
    assert s["status"] == "scheduled" and "room_token" not in s
    dup = call(client, "POST", BASE, body, perms=SOAP)
    assert dup.json()["error"]["code"] == "TELEMED_SESSION_OPEN_EXISTS"

    url = f"{BASE}/{s['id']}"
    note = {"assessment": "Stabil", "plan": "Lanjut obat"}
    early = call(client, "POST", f"{url}/notes", note, perms=SOAP)
    assert early.json()["error"]["code"] == "TELEMED_INVALID_STATUS"
    r = call(client, "POST", f"{url}/start", perms=SOAP)
    assert r.json()["status"] == "in_progress" and r.json()["started_at"]
    no_note = call(client, "POST", f"{url}/complete", perms=SOAP)
    assert no_note.json()["error"]["code"] == "TELEMED_NOTE_REQUIRED"
    assert call(client, "POST", f"{url}/notes", {"plan": " "}, perms=SOAP).status_code == 422
    n = call(client, "POST", f"{url}/notes", note, perms=SOAP)
    assert n.status_code == 201 and n.json()["subjective"] is None

    item = conn.execute(
        text(
            "INSERT INTO items_catalog (code, name, uom, kind) "
            "VALUES ('TM1', 'Obat uji', 'tab', 'obat') RETURNING id"
        )
    ).scalar_one()
    rx = {"items": [{"item_id": str(item), "quantity": 10, "signa": "3x1"}]}
    assert call(client, "POST", f"{url}/prescriptions", rx, perms=SOAP).status_code == 403
    r = call(client, "POST", f"{url}/prescriptions", rx, perms="rx.write")
    assert r.status_code == 201, r.text
    assert r.json()["encounter_id"] == enc and r.json()["status"] == "submitted"

    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("UPDATE telemed_notes SET plan = 'x' WHERE session_id = :i"), {"i": s["id"]}
        )
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("DELETE FROM telemed_prescriptions WHERE session_id = :i"), {"i": s["id"]}
        )

    done = call(client, "POST", f"{url}/complete", perms=SOAP).json()
    assert done["status"] == "completed" and done["notes_count"] == 1
    late = call(client, "POST", f"{url}/notes", note, perms=SOAP)
    assert late.json()["error"]["code"] == "TELEMED_INVALID_STATUS"
    detail = call(client, "GET", url, perms="patient.read").json()
    assert len(detail["notes"]) == 1 and len(detail["prescriptions"]) == 1
    assert s["id"] not in [x["id"] for x in call(client, "GET", BASE, perms=SOAP).json()]
    hist = call(client, "GET", f"{BASE}?status=completed&mine=true", perms="rx.write").json()
    assert s["id"] in [x["id"] for x in hist]

    s2 = new_session(client, enc)
    url2 = f"{BASE}/{s2['id']}"
    assert call(client, "POST", f"{url2}/cancel", {"reason": ""}, perms=SOAP).status_code == 422
    c = call(client, "POST", f"{url2}/cancel", {"reason": "pasien berhalangan"}, perms=SOAP)
    assert c.json()["status"] == "cancelled"
    assert call(client, "POST", f"{url2}/start", perms=SOAP).status_code == 409

    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'telemed.%' ORDER BY id")
    ).scalars()
    assert set(map(str, details)) == {"{}"}


def test_prescription_safety_checks_allergies_and_interactions(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    enc = new_encounter(client, "EMER")
    patient_id = call(client, "GET", f"/api/v1/encounters/{enc}", perms="patient.read").json()[
        "patient_id"
    ]
    allergen = item(client, name="Amoxsan 500", generic_name="Amoksisilin")
    interacting = item(client, name="Warfarin 2")
    allergy = call(
        client,
        "POST",
        f"/api/v1/patients/{patient_id}/allergies",
        {"allergen_kind": "obat", "item_id": allergen["id"], "severity": "berat"},
        perms="triage.write",
    )
    assert allergy.status_code == 201, allergy.text
    interaction = call(
        client,
        "POST",
        "/api/v1/safety/drug-interactions",
        {
            "item_a_id": allergen["id"],
            "item_b_id": interacting["id"],
            "severity": "mayor",
            "description": "Interaksi uji",
        },
        perms="safety.rules.manage",
    )
    assert interaction.status_code == 201, interaction.text

    session = new_session(client, enc)
    url = f"{BASE}/{session['id']}"
    assert call(client, "POST", f"{url}/start", perms=SOAP).status_code == 200
    items = [allergen["id"], interacting["id"]]
    warnings = call(
        client,
        "POST",
        "/api/v1/pharmacy/safety-check",
        {"item_ids": items, "encounter_id": enc},
        perms="rx.write",
    ).json()["warnings"]
    assert {(warning["item_id"], warning["kind"]) for warning in warnings} == {
        (allergen["id"], "allergy"),
        (allergen["id"], "interaction"),
        (interacting["id"], "interaction"),
    }

    rx = {"items": [{"item_id": item_id, "quantity": 1, "signa": "1x1"} for item_id in items]}
    rejected = call(client, "POST", f"{url}/prescriptions", rx, perms="rx.write")
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "SAFETY_CHECK_REQUIRED"
    accepted = call(
        client,
        "POST",
        f"{url}/prescriptions",
        {**rx, "safety_acknowledged": True},
        perms="rx.write",
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["safety_acknowledged"] is True
    assert conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'rx.create' ORDER BY id DESC LIMIT 1")
    ).scalar_one() == {"items": 2, "safety_warnings": 3}


def test_video_room(client: TestClient, staff_id: str) -> None:
    s = new_session(client, new_encounter(client, "EMER"))
    url = f"{BASE}/{s['id']}/video"
    r = call(client, "POST", url, perms=SOAP)
    assert r.status_code == 503 and r.json()["error"]["code"] == "NOT_CONFIGURED"

    base = app.dependency_overrides[get_settings]
    app.dependency_overrides[get_settings] = lambda: base().model_copy(
        update={"telemed_video_base_url": "https://meet.rs.test/"}
    )
    assert call(client, "POST", url, perms=SOAP).status_code == 409
    call(client, "POST", f"{BASE}/{s['id']}/start", perms=SOAP)
    room = call(client, "POST", url, perms=SOAP).json()["join_url"]
    assert room.startswith("https://meet.rs.test/myitaru-") and len(room) > 60
