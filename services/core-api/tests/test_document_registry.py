"""Skema document_registry (ADR-0010-b) di Postgres nyata. Butuh TEST_DATABASE_URL."""

import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ARGON = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNoaGFzaA"
SHA = b"\x11" * 32


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


@pytest.fixture
def staff(conn: Connection) -> str:
    role = conn.execute(
        text("INSERT INTO roles (code, name) VALUES (:c, :c) RETURNING id"),
        {"c": f"uji_{uuid.uuid4().hex[:12]}"},
    ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
            "VALUES (:u, 'Staf', :p, :r) RETURNING id"
        ),
        {"u": f"u{uuid.uuid4().hex[:8]}", "p": ARGON, "r": role},
    ).scalar_one()


def _issue(conn: Connection, staff: str, **over: object) -> None:
    row = {
        "t": "surat_sakit",
        "n": "SKS/001",
        "h": SHA,
        "k": "k1",
        "by": staff,
        **over,
    }
    conn.execute(
        text(
            "INSERT INTO document_registry "
            "(doc_type, doc_number, content_sha256, key_id, issued_by) "
            "VALUES (:t, :n, :h, :k, :by)"
        ),
        row,
    )


def _violates(conn: Connection, fn) -> None:  # noqa: ANN001
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        fn()
    sp.rollback()


def test_number_unique_per_type(conn: Connection, staff: str) -> None:
    _issue(conn, staff)
    _issue(conn, staff, t="resume_medis")  # tipe lain boleh nomor sama
    _violates(conn, lambda: _issue(conn, staff))


@pytest.mark.parametrize(
    "over",
    [{"h": b"\x11" * 31}, {"t": "Surat Sakit"}, {"n": "  "}],
)
def test_checks_reject_bad_rows(conn: Connection, staff: str, over: dict) -> None:
    _violates(conn, lambda: _issue(conn, staff, **over))


def test_revocation_must_be_complete(conn: Connection, staff: str) -> None:
    _issue(conn, staff)
    _violates(
        conn,
        lambda: conn.execute(text("UPDATE document_registry SET revoked_at = now()")),
    )
    conn.execute(
        text(
            "UPDATE document_registry SET revoked_at = now(), revoked_by = :s, "
            "revoked_reason = 'salah cetak'"
        ),
        {"s": staff},
    )


def test_permissions_seeded(conn: Connection) -> None:
    rows = conn.execute(
        text(
            "SELECT r.code, rp.permission FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id "
            "WHERE rp.permission LIKE 'document.%'"
        )
    ).all()
    got = {(c, p) for c, p in rows}
    assert ("super_admin", "document.revoke") in got
    assert ("dokter", "document.issue") in got
    assert {c for c, p in got if p == "document.revoke"} == {"super_admin"}
