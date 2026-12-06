"""Endpoint pasien lewat identitas gateway (ADR-0012/0013). Butuh TEST_DATABASE_URL; di-rollback."""

import base64
import json
import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_edge_auth import SECRET, USER, signed_headers

from core_api.config import Settings, get_settings
from core_api.main import app
from core_api.patients import get_conn

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ARGON = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNoaGFzaA"
NIK = "3578010101900001"
K1 = base64.b64encode(b"\x01" * 32).decode()
K2 = base64.b64encode(b"\x02" * 32).decode()


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


@pytest.fixture
def client(conn: Connection) -> Iterator[TestClient]:
    def settings() -> Settings:
        return Settings(
            database_url=DB_URL,
            internal_auth_secret=SECRET,
            phi_encryption_key=K1,
            phi_blind_index_key=K2,
        )

    def shared_conn() -> Iterator[Connection]:
        yield conn

    app.dependency_overrides[get_settings] = settings
    app.dependency_overrides[get_conn] = shared_conn
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def staff_id(conn: Connection) -> str:
    # Header gateway memakai USER dari test_edge_auth; staf itu harus ada untuk FK created_by.
    role = conn.execute(
        text("INSERT INTO roles (code, name) VALUES (:c, :c) RETURNING id"),
        {"c": f"uji_{uuid.uuid4().hex[:12]}"},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO staff_users (id, username, full_name, password_hash, role_id) "
            "VALUES (:id, :u, 'Staf', :p, :r)"
        ),
        {"id": USER, "u": f"u{uuid.uuid4().hex[:8]}", "p": ARGON, "r": role},
    )
    return USER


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
