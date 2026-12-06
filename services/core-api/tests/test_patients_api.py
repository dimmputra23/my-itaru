"""Endpoint pasien lewat identitas gateway (ADR-0012/0013). Butuh TEST_DATABASE_URL; di-rollback."""

import json
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_edge_auth import SECRET, signed_headers

from core_api.config import Settings, get_settings
from core_api.main import app

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

NIK = "3578010101900001"


def call(client: TestClient, method: str, path: str, body: object = None, perms: str = ""):  # noqa: ANN201
    raw = b"" if body is None else json.dumps(body).encode()
    headers = signed_headers(method, path, raw, perms=perms)
    headers["content-type"] = "application/json"
    return client.request(method, path, content=raw, headers=headers)


NEW = {"full_name": "Pasien Uji", "birth_date": "1990-01-01", "sex": "female", "nik": NIK}


def _audit(conn: Connection, action: str) -> list[dict]:
    return list(
        conn.execute(
            text("SELECT details FROM audit_events WHERE action = :a ORDER BY id"), {"a": action}
        ).scalars()
    )


def test_create_search_read_with_audit(client: TestClient, conn: Connection, staff_id: str) -> None:
    r = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register")
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["nik_masked"] == "************0001"
    assert NIK not in r.text
    assert len(p["mrn"]) == 8

    r = call(client, "POST", "/api/v1/patients/search", {"nik": NIK}, perms="patient.read")
    assert [x["id"] for x in r.json()["patients"]] == [p["id"]]
    r = call(client, "POST", "/api/v1/patients/search", {"mrn": p["mrn"]}, perms="patient.read")
    assert len(r.json()["patients"]) == 1

    r = call(client, "GET", f"/api/v1/patients/{p['id']}", perms="patient.read")
    assert r.status_code == 200 and r.json()["mrn"] == p["mrn"]

    assert _audit(conn, "patient.search")[-2:] == [
        {"by": "nik", "found": 1},
        {"by": "mrn", "found": 1},
    ]
    assert len(_audit(conn, "patient.create")) >= 1
    # Tidak ada NIK/nama di audit.
    dump = json.dumps(_audit(conn, "patient.create") + _audit(conn, "patient.search"))
    assert NIK not in dump and "Pasien Uji" not in dump


def test_duplicate_nik_conflict(client: TestClient, staff_id: str) -> None:
    assert (
        call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").status_code == 201
    )
    r = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "NIK_EXISTS"
    assert NIK not in r.text


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({**NEW, "nik": "123"}, "INVALID_NIK"),
        ({**NEW, "birth_date": "2999-01-01"}, "INVALID_BIRTH_DATE"),
        ({**NEW, "region_code": "99.99"}, "UNKNOWN_REGION"),
        ({**NEW, "sex": "L"}, "VALIDATION_ERROR"),
        ({**NEW, "rahasia": "x"}, "VALIDATION_ERROR"),
    ],
)
def test_validation_never_echoes_input(
    client: TestClient, staff_id: str, body: dict, code: str
) -> None:
    r = call(client, "POST", "/api/v1/patients", body, perms="patient.register")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == code
    assert "Pasien Uji" not in r.text


def test_permissions(client: TestClient, staff_id: str) -> None:
    assert call(client, "POST", "/api/v1/patients", NEW, perms="patient.read").status_code == 403
    r = call(client, "POST", "/api/v1/patients/search", {"mrn": "00000001"}, perms="vitals.write")
    assert r.status_code == 403
    missing = call(client, "GET", f"/api/v1/patients/{uuid.uuid4()}", perms="patient.register")
    assert missing.status_code == 404
    both = call(
        client,
        "POST",
        "/api/v1/patients/search",
        {"mrn": "00000001", "nik": NIK},
        perms="patient.read",
    )
    assert both.status_code == 422


def test_phi_keys_missing_is_503(client: TestClient, staff_id: str) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url=DB_URL, internal_auth_secret=SECRET
    )
    r = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "NOT_CONFIGURED"
