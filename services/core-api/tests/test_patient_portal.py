"""Portal sisi pasien (B8, ADR-0040): identitas pasien bertanda tangan + endpoint milik sendiri."""

import json
import time
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_edge_auth import SECRET, signed_headers
from test_patients_api import DB_URL, call
from test_portal import REG, TODAY, A, patient, schedule

from core_api.edge_auth import canonical, sign
from core_api.main import app

P = "/api/v1/patient"


def test_vector_matches_rust_gateway() -> None:
    c = canonical("GET", "/api/v1/patient/profile", "10", "a", "s", "p", b"", "patient-v1")
    assert sign(b"k1", c) == "1ASTMCunDpJ58_BDAyFtJ4u9nLB_tOl7Q3UYekd_2e8"


def patient_headers(
    method: str, path: str, body: bytes, account: str, pid: str, session: str | None = None
) -> dict[str, str]:
    t, s = str(int(time.time())), session or str(uuid.uuid4())
    c = canonical(method, path, t, account, s, pid, body, "patient-v1")
    return {
        "x-myitaru-patient-account": account,
        "x-myitaru-session": s,
        "x-myitaru-patient": pid,
        "x-myitaru-timestamp": t,
        "x-myitaru-signature": sign(SECRET.encode(), c),
    }


def pcall(
    client: TestClient, method: str, path: str, account: str, pid: str, body: object = None
) -> Response:
    raw = b"" if body is None else json.dumps(body).encode()
    h = patient_headers(method, path, raw, account, pid)
    if body is not None:
        h["content-type"] = "application/json"
    return client.request(method, path, content=raw, headers=h)


def test_signature_domains_do_not_cross() -> None:
    """Tanda tangan pasien tak diterima rute staf dan sebaliknya (tanpa DB)."""
    from core_api.config import Settings, get_settings

    app.dependency_overrides[get_settings] = lambda: Settings(internal_auth_secret=SECRET)
    try:
        c = TestClient(app)
        acc, pid = str(uuid.uuid4()), str(uuid.uuid4())
        h = patient_headers("GET", "/api/v1/portal/appointments", b"", acc, pid)
        h["x-myitaru-user"], h["x-myitaru-permissions"] = acc, pid
        assert c.get("/api/v1/portal/appointments", headers=h).status_code == 401
        staff = signed_headers("GET", f"{P}/profile", b"")
        staff |= {"x-myitaru-patient-account": acc, "x-myitaru-patient": pid}
        assert c.get(f"{P}/profile", headers=staff).status_code == 401
        assert (
            c.get(f"{P}/bills", headers=patient_headers("GET", f"{P}/bills", b"", acc, pid)).json()[
                "error"
            ]["code"]
            == "PORTAL_NOT_AVAILABLE"
        )
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")
def test_patient_books_intakes_checks_in_and_reads_resume(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    pid = patient(client, conn)
    conn.execute(text("UPDATE patients SET phone = '081200000001' WHERE id = :id"), {"id": pid})
    acc = call(client, "POST", A, {"patient_id": pid}, perms=REG).json()["id"]
    sid = schedule(conn, staff_id)
    conn.execute(
        text("UPDATE doctor_schedules SET start_time = '00:00', end_time = '23:59' WHERE id = :id"),
        {"id": sid},
    )

    assert pcall(client, "GET", f"{P}/profile", acc, pid).json()["mrn"]
    slots = pcall(client, "GET", f"{P}/schedules?on={TODAY.isoformat()}", acc, pid).json()
    assert any(s["doctor_schedule_id"] == sid for s in slots)

    book = {"doctor_schedule_id": sid, "appointment_date": TODAY.isoformat(), "payer_type": "umum"}
    r = pcall(client, "POST", f"{P}/appointments", acc, pid, book)
    assert r.status_code == 201, r.text
    appt = r.json()
    assert appt["channel"] == "portal" and appt["queue_number"] == 1
    dup = pcall(client, "POST", f"{P}/appointments", acc, pid, book)
    assert dup.json()["error"]["code"] == "PORTAL_DUPLICATE_BOOKING"

    # Pasien lain tidak melihat/mengubah booking ini.
    # new_encounter memakai satu pasien per test; pasien kedua dibuat langsung.
    other = str(
        conn.execute(
            text(
                "INSERT INTO patients (full_name, birth_date, sex, created_by) "
                "VALUES ('Pasien Lain', '1990-01-01', 'female', :u) RETURNING id"
            ),
            {"u": staff_id},
        ).scalar_one()
    )
    assert other != pid
    url = f"{P}/appointments/{appt['id']}"
    assert pcall(client, "POST", f"{url}/check-in", acc, other).status_code == 404
    assert pcall(client, "GET", f"{P}/appointments", acc, other).json() == []

    intake = {"chief_complaint": "Demam rahasia", "symptom_days": 2}
    i = pcall(client, "POST", f"{url}/intake", acc, pid, intake)
    assert i.status_code == 201, i.text
    assert i.json()["recorded_by_name"] == "Pasien (portal)"

    book2 = {
        **book,
        "doctor_schedule_id": sid,  # employees.staff_user_id unik: jadwal sama, minggu depan
        "appointment_date": (TODAY + timedelta(days=7)).isoformat(),
    }
    future = pcall(client, "POST", f"{P}/appointments", acc, pid, book2).json()
    early = pcall(client, "POST", f"{P}/appointments/{future['id']}/check-in", acc, pid)
    assert early.json()["error"]["code"] == "PORTAL_CHECKIN_WINDOW"
    cancel = pcall(
        client, "POST", f"{P}/appointments/{future['id']}/cancel", acc, pid, {"reason": "Batal"}
    )
    assert cancel.json()["status"] == "cancelled"

    done = pcall(client, "POST", f"{url}/check-in", acc, pid)
    assert done.status_code == 200, done.text
    enc = done.json()["encounter_id"]
    row = conn.execute(
        text("SELECT created_by, created_by_account FROM encounters WHERE id = :id"), {"id": enc}
    ).one()
    assert row.created_by is None and str(row.created_by_account) == acc

    resume_url = f"{P}/encounters/{enc}/resume"
    assert pcall(client, "GET", resume_url, acc, pid).status_code == 404
    conn.execute(
        text("UPDATE encounters SET status = 'finished', ended_at = now() WHERE id = :id"),
        {"id": enc},
    )
    data = {"anamnesis": "x", "kondisi_pulang": "membaik", "instruksi": "Kontrol"}
    conn.execute(
        text(
            "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, data, "
            "author_id, finalized_at) VALUES (:e, 'resume_medis', 1, CAST(:d AS jsonb), :a, now())"
        ),
        {"e": enc, "d": json.dumps(data), "a": staff_id},
    )
    visits = pcall(client, "GET", f"{P}/encounters", acc, pid).json()
    assert next(v for v in visits if v["id"] == enc)["has_resume"]
    resume = pcall(client, "GET", resume_url, acc, pid).json()
    assert {"label": "Kondisi pulang", "value": "Membaik"} in resume["fields"]
    assert pcall(client, "GET", resume_url, acc, other).status_code == 404

    audits = conn.execute(
        text("SELECT actor_kind, details FROM audit_events WHERE actor_user_id = :a"), {"a": acc}
    ).all()
    assert audits and all(a.actor_kind == "patient" for a in audits)
    assert "rahasia" not in json.dumps([a.details for a in audits])
