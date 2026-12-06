import base64
import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from test_edge_auth import SECRET, USER

from core_api.config import Settings, get_settings
from core_api.main import app
from core_api.patients import get_conn

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
ARGON = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNoaGFzaA"
K1 = base64.b64encode(b"" * 32).decode()
K2 = base64.b64encode(b"" * 32).decode()


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Env mesin developer (mis. GEMINI_API_KEY) tidak boleh memengaruhi test."""
    fields = {name.upper() for name in Settings.model_fields}
    for key in list(os.environ):
        if key.upper() in fields:
            monkeypatch.delenv(key)


# ---------- fixture API ber-DB (dipakai test_patients_api, test_encounters_api) ----------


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
