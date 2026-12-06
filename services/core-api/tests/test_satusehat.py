"""SATUSEHAT outbox (ADR-0016). Upstream diganti httpx.MockTransport; DB nyata di-rollback."""

import json
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_patients_api import DB_URL, NEW, NIK, call

from core_api import satusehat_worker
from core_api.config import Settings
from core_api.main import app
from core_api.satusehat import (
    MAX_BACKOFF,
    RunResult,
    SatusehatClient,
    SatusehatError,
    backoff,
    process_one,
)
from core_api.satusehat_api import get_client

CREDS = {
    "satusehat_client_id": "cid-uji",
    "satusehat_client_secret": "rahasia-uji-jangan-bocor",
    "satusehat_org_id": "org-uji",
}
db = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")


class Upstream:
    """Pengganti server SATUSEHAT: mencatat permintaan, menjawab sesuai `fhir` handler."""

    def __init__(self, fhir: Callable[[httpx.Request], httpx.Response]) -> None:
        self.fhir = fhir
        self.token_calls = 0
        self.posted: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/v1/accesstoken":
            self.token_calls += 1
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer tok"
        if request.method == "POST":
            self.posted.append(json.loads(request.content))
        return self.fhir(request)


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[SatusehatClient, Upstream]:
    up = Upstream(handler)
    return SatusehatClient(Settings(**CREDS), httpx.Client(transport=httpx.MockTransport(up))), up


def created(request: httpx.Request) -> httpx.Response:
    return httpx.Response(201, json={"id": f"{json.loads(request.content)['resourceType']}-1"})


# ---------- unit: klien dan backoff ----------


def test_client_caches_token_and_returns_fhir_id() -> None:
    client, up = make_client(created)
    assert client.create({"resourceType": "Encounter"}) == "Encounter-1"
    assert client.create({"resourceType": "Condition"}) == "Condition-1"
    assert up.token_calls == 1
    assert "rahasia" not in repr(client)


@pytest.mark.parametrize(
    ("status", "retryable"), [(400, False), (404, False), (429, True), (500, True), (401, True)]
)
def test_client_classifies_upstream_errors(status: int, retryable: bool) -> None:
    client, up = make_client(lambda _: httpx.Response(status, json={"issue": "data pasien"}))
    with pytest.raises(SatusehatError) as err:
        client.create({"resourceType": "Encounter"})
    assert (err.value.code, err.value.retryable) == (f"HTTP_{status}", retryable)
    assert "pasien" not in str(err.value)
    if status == 401:  # token dibuang, diminta ulang pada panggilan berikutnya
        with pytest.raises(SatusehatError):
            client.create({"resourceType": "Encounter"})
        assert up.token_calls == 2


def test_client_network_error_is_retryable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/oauth2"):
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        raise httpx.ConnectError("offline")

    client = SatusehatClient(Settings(**CREDS), httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(SatusehatError) as err:
        client.create({"resourceType": "Encounter"})
    assert (err.value.code, err.value.retryable) == ("UNAVAILABLE", True)


def test_client_requires_credentials() -> None:
    with pytest.raises(ValueError, match="belum dikonfigurasi"):
        SatusehatClient(Settings())


def test_backoff_grows_and_caps() -> None:
    assert backoff(1) == timedelta(minutes=2)
    assert backoff(3) == timedelta(minutes=8)
    assert backoff(30) == MAX_BACKOFF


def test_worker_without_credentials_sends_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x@127.0.0.1:1/x")
    assert satusehat_worker.main(["--once"]) == satusehat_worker.EXIT_UNCONFIGURED
    assert "belum dikonfigurasi" in capsys.readouterr().err


# ---------- DB: enqueue dan prosesor ----------

DOC = "rme.soap.write,patient.read"


@pytest.fixture
def visit(client: TestClient, conn: Connection, staff_id: str) -> dict[str, str]:
    """Kunjungan rawat jalan selesai dengan satu diagnosis utama."""
    patient = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").json()["id"]
    clinic = conn.execute(
        text("INSERT INTO clinics (code, name) VALUES (:c, 'Poli Uji') RETURNING id"),
        {"c": f"U{uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO icd10_codes (code, display, source_version) "
            "VALUES ('J06.9', 'Acute upper respiratory infection', 'uji') ON CONFLICT DO NOTHING"
        )
    )
    body = {
        "patient_id": patient,
        "encounter_class": "AMB",
        "payer_type": "umum",
        "clinic_id": str(clinic),
        "practitioner_id": staff_id,
    }
    enc = call(client, "POST", "/api/v1/encounters", body, perms="patient.register").json()["id"]
    path = f"/api/v1/encounters/{enc}/status"
    assert call(client, "POST", path, {"status": "in-progress"}, perms=DOC).status_code == 200
    diag = conn.execute(
        text(
            "INSERT INTO diagnoses_icd10 (encounter_id, icd10_code, rank, author_id) "
            "VALUES (:e, 'J06.9', 'primary', :a) RETURNING id"
        ),
        {"e": enc, "a": staff_id},
    ).scalar_one()
    assert call(client, "POST", path, {"status": "finished"}, perms=DOC).status_code == 200
    return {"patient": patient, "clinic": str(clinic), "encounter": enc, "diagnosis": str(diag)}


def _queue(conn: Connection) -> dict[str, dict]:
    rows = conn.execute(
        text(
            "SELECT resource_type, status, attempts, last_error_code, fhir_id "
            "FROM fhir_sync_queue ORDER BY resource_type"
        )
    ).mappings()
    return {r["resource_type"]: dict(r) for r in rows}


def _make_due(conn: Connection) -> None:
    conn.execute(text("UPDATE fhir_sync_queue SET next_attempt_at = now() - interval '1 second'"))


def _map_all(conn: Connection, visit: dict[str, str], staff_id: str) -> None:
    conn.execute(
        text(
            "INSERT INTO ihs_patient_mappings (patient_id, ihs_number, matched_by) "
            "VALUES (:p, 'P1', :s)"
        ),
        {"p": visit["patient"], "s": staff_id},
    )
    conn.execute(
        text(
            "INSERT INTO ihs_practitioner_mappings (staff_user_id, ihs_number, mapped_by) "
            "VALUES (:s, 'N1', :s)"
        ),
        {"s": staff_id},
    )
    conn.execute(
        text("UPDATE clinics SET satusehat_location_id = 'L1' WHERE id = :c"),
        {"c": visit["clinic"]},
    )


def _drain(conn: Connection, client: SatusehatClient) -> RunResult:
    result = RunResult()
    while process_one(conn, client, result):
        pass
    return result


@db
def test_finish_enqueues_encounter_and_conditions(conn: Connection, visit: dict[str, str]) -> None:
    q = _queue(conn)
    assert set(q) == {"Encounter", "Condition"}
    assert all(r["status"] == "pending" and r["attempts"] == 0 for r in q.values())


@db
def test_cancelled_visit_is_not_queued(client: TestClient, conn: Connection, staff_id: str) -> None:
    patient = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").json()["id"]
    body = {"patient_id": patient, "encounter_class": "EMER", "payer_type": "umum"}
    enc = call(client, "POST", "/api/v1/encounters", body, perms="patient.register").json()["id"]
    r = call(
        client,
        "POST",
        f"/api/v1/encounters/{enc}/status",
        {"status": "cancelled"},
        perms="patient.register",
    )
    assert r.status_code == 200
    assert _queue(conn) == {}


@db
def test_prerequisites_then_send(conn: Connection, visit: dict[str, str], staff_id: str) -> None:
    client, up = make_client(created)
    r = _drain(conn, client)
    assert (r.sent, r.skipped) == (0, 2)
    q = _queue(conn)
    assert q["Encounter"]["last_error_code"] == "MAPPING_PATIENT_MISSING"
    assert q["Condition"]["last_error_code"] == "ENCOUNTER_NOT_SENT"
    assert up.posted == []

    _map_all(conn, visit, staff_id)
    _make_due(conn)
    r = _drain(conn, client)
    assert r.sent == 2
    q = _queue(conn)
    assert (q["Encounter"]["status"], q["Encounter"]["fhir_id"]) == ("sent", "Encounter-1")
    assert q["Condition"]["status"] == "sent"

    encounter, condition = up.posted
    assert encounter["subject"] == {"reference": "Patient/P1"}
    assert encounter["participant"][0]["individual"] == {"reference": "Practitioner/N1"}
    assert encounter["location"] == [{"location": {"reference": "Location/L1"}}]
    assert [h["status"] for h in encounter["statusHistory"]] == [
        "arrived",
        "in-progress",
        "finished",
    ]
    assert encounter["identifier"][0]["value"] == visit["encounter"]
    assert condition["encounter"] == {"reference": "Encounter/Encounter-1"}
    assert condition["code"]["coding"][0]["code"] == "J06.9"
    # Payload tidak memuat nama/NIK pasien.
    dumped = json.dumps(up.posted)
    assert NIK not in dumped and NEW["full_name"] not in dumped

    outcomes = conn.execute(
        text("SELECT outcome, error_code FROM fhir_transaction_logs ORDER BY attempted_at, outcome")
    ).all()
    assert ("sent", None) in outcomes and ("skipped", "MAPPING_PATIENT_MISSING") in outcomes


@db
def test_retry_then_dead_letter(conn: Connection, visit: dict[str, str], staff_id: str) -> None:
    _map_all(conn, visit, staff_id)
    client, _ = make_client(lambda _: httpx.Response(503))
    result = RunResult()
    assert process_one(conn, client, result)
    q = _queue(conn)["Encounter"]
    assert (q["status"], q["attempts"], q["last_error_code"]) == ("pending", 1, "HTTP_503")

    _make_due(conn)
    client, _ = make_client(lambda _: httpx.Response(400))
    assert process_one(conn, client, result)
    q = _queue(conn)["Encounter"]
    assert (q["status"], q["attempts"]) == ("dead", 2)
    assert (result.retry, result.dead) == (1, 1)


@db
def test_transaction_log_is_append_only(conn: Connection, visit: dict[str, str]) -> None:
    client, _ = make_client(created)
    _drain(conn, client)
    with pytest.raises(DBAPIError, match="hanya bisa ditambah"), conn.begin_nested():
        conn.execute(text("UPDATE fhir_transaction_logs SET outcome = 'sent'"))
    with pytest.raises(DBAPIError, match="hanya bisa ditambah"), conn.begin_nested():
        conn.execute(text("DELETE FROM fhir_transaction_logs"))


# ---------- API admin ----------

MANAGE = "integration.satusehat.manage"


@db
def test_status_and_queue_endpoints(
    client: TestClient, conn: Connection, visit: dict[str, str]
) -> None:
    assert call(client, "GET", "/api/v1/satusehat/status", perms=DOC).status_code == 403
    r = call(client, "GET", "/api/v1/satusehat/status", perms=MANAGE)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "configured": False,
        "env": "staging",
        "waiting_credentials": True,
        "queue": {"pending": 2, "sent": 0, "dead": 0},
    }
    r = call(client, "GET", "/api/v1/satusehat/queue?status=pending", perms=MANAGE)
    assert {i["resource_type"] for i in r.json()["items"]} == {"Encounter", "Condition"}

    qid = r.json()["items"][0]["id"]
    r = call(client, "POST", f"/api/v1/satusehat/queue/{qid}/retry", perms=MANAGE)
    assert r.status_code == 409  # masih pending
    conn.execute(
        text("UPDATE fhir_sync_queue SET status = 'dead', attempts = 10 WHERE id = :i"), {"i": qid}
    )
    r = call(client, "POST", f"/api/v1/satusehat/queue/{qid}/retry", perms=MANAGE)
    assert (r.status_code, r.json()["status"], r.json()["attempts"]) == (200, "pending", 0)


@db
def test_patient_lookup_unconfigured_is_503(client: TestClient, visit: dict[str, str]) -> None:
    r = call(client, "POST", f"/api/v1/patients/{visit['patient']}/ihs-lookup", perms=MANAGE)
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "NOT_CONFIGURED"


@db
@pytest.mark.parametrize(
    ("entries", "status", "code"),
    [
        ([{"resource": {"id": "P77"}}], 200, None),
        ([], 404, "IHS_NOT_FOUND"),
        ([{"resource": {"id": "A"}}, {"resource": {"id": "B"}}], 409, "IHS_AMBIGUOUS"),
    ],
)
def test_patient_lookup(
    client: TestClient,
    conn: Connection,
    visit: dict[str, str],
    entries: list,
    status: int,
    code: str | None,
) -> None:
    seen: list[str] = []

    def fhir(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["identifier"])
        return httpx.Response(200, json={"resourceType": "Bundle", "entry": entries})

    sat, _ = make_client(fhir)
    app.dependency_overrides[get_client] = lambda: sat
    r = call(
        client, "POST", f"/api/v1/patients/{visit['patient']}/ihs-lookup", perms="patient.register"
    )
    assert r.status_code == status, r.text
    assert seen == [f"https://fhir.kemkes.go.id/id/nik|{NIK}"]
    mapped = conn.execute(
        text("SELECT ihs_number FROM ihs_patient_mappings WHERE patient_id = :p"),
        {"p": visit["patient"]},
    ).scalar_one_or_none()
    if code is None:
        assert mapped == "P77"
        details = conn.execute(
            text(
                "SELECT details::text FROM audit_events WHERE action = 'satusehat.patient_mapping'"
            )
        ).scalar_one()
        assert "P77" not in details and NIK not in details
    else:
        assert mapped is None and r.json()["error"]["code"] == code


@db
def test_practitioner_and_location_mapping(
    client: TestClient, conn: Connection, visit: dict[str, str], staff_id: str
) -> None:
    path = f"/api/v1/practitioners/{staff_id}/ihs"
    assert call(client, "PUT", path, {"ihs_number": "N9"}, perms=DOC).status_code == 403
    assert call(client, "PUT", path, {"ihs_number": "bad value!"}, perms=MANAGE).status_code == 422
    assert call(client, "PUT", path, {"ihs_number": "N9"}, perms=MANAGE).status_code == 200
    r = call(
        client,
        "PUT",
        f"/api/v1/practitioners/{uuid.uuid4()}/ihs",
        {"ihs_number": "N8"},
        perms=MANAGE,
    )
    assert r.status_code == 404
    conn.execute(
        text(
            "INSERT INTO ihs_patient_mappings (patient_id, ihs_number, matched_by) "
            "VALUES (:p, 'DUP', :s)"
        ),
        {"p": visit["patient"], "s": staff_id},
    )
    # IHS unik per tabel; nomor practitioner yang sama dipakai dua staf ditolak.
    other = conn.execute(
        text(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
            "SELECT 'u' || substr(md5(random()::text), 1, 8), 'Lain', password_hash, role_id "
            "FROM staff_users WHERE id = :s RETURNING id"
        ),
        {"s": staff_id},
    ).scalar_one()
    r = call(
        client, "PUT", f"/api/v1/practitioners/{other}/ihs", {"ihs_number": "N9"}, perms=MANAGE
    )
    assert (r.status_code, r.json()["error"]["code"]) == (409, "IHS_ALREADY_MAPPED")

    loc = f"/api/v1/clinics/{visit['clinic']}/satusehat-location"
    assert call(client, "PUT", loc, {"location_id": "L-9"}, perms=MANAGE).status_code == 200
    r = call(
        client,
        "PUT",
        f"/api/v1/clinics/{uuid.uuid4()}/satusehat-location",
        {"location_id": "L"},
        perms=MANAGE,
    )
    assert r.status_code == 404


@db
def test_missing_local_record_goes_dead(
    conn: Connection, visit: dict[str, str], staff_id: str
) -> None:
    _map_all(conn, visit, staff_id)
    ghost = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO fhir_sync_queue (encounter_id, resource_type, local_id) "
            "VALUES (:e, 'Condition', :g)"
        ),
        {"e": visit["encounter"], "g": ghost},
    )
    client, _ = make_client(created)
    r = _drain(conn, client)
    assert (r.sent, r.dead) == (2, 1)
    code = conn.execute(
        text("SELECT last_error_code FROM fhir_sync_queue WHERE local_id = :g"), {"g": ghost}
    ).scalar_one()
    assert code == "LOCAL_RECORD_MISSING"
