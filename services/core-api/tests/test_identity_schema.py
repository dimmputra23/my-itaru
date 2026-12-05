"""Uji constraint domain 01 di Postgres nyata.

Butuh TEST_DATABASE_URL yang sudah `alembic upgrade head`.
"""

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


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


def _role(conn: Connection) -> str:
    # Kode unik agar tidak bentrok dengan peran hasil seed.
    code = f"uji_{uuid.uuid4().hex[:12]}"
    return conn.execute(
        text("INSERT INTO roles (code, name) VALUES (:c, :c) RETURNING id"), {"c": code}
    ).scalar_one()


def _user(conn: Connection, role_id: str, username: str = "dr.a", pw: str = ARGON) -> str:
    return conn.execute(
        text(
            "INSERT INTO staff_users (username, full_name, password_hash, role_id) "
            "VALUES (:u, 'Staf', :p, :r) RETURNING id"
        ),
        {"u": username, "p": pw, "r": role_id},
    ).scalar_one()


def _expect_violation(conn: Connection, sql: str, params: dict[str, object]) -> None:
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        conn.execute(text(sql), params)
    sp.rollback()


def test_password_must_be_argon2id(conn: Connection) -> None:
    role = _role(conn)
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        _user(conn, role, pw="plaintext")
    sp.rollback()


def test_username_unique_case_insensitive(conn: Connection) -> None:
    role = _role(conn)
    _user(conn, role, "Dr.A")
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        _user(conn, role, "dr.a")
    sp.rollback()


def test_permission_key_format(conn: Connection) -> None:
    role = _role(conn)
    _expect_violation(
        conn,
        "INSERT INTO role_permissions (role_id, permission) VALUES (:r, 'RME WRITE')",
        {"r": role},
    )


def test_override_requires_valid_effect_and_reason(conn: Connection) -> None:
    role = _role(conn)
    admin = _user(conn, role, "admin")
    target = _user(conn, role, "staf")
    base = (
        "INSERT INTO user_permission_overrides (user_id, permission, effect, reason, granted_by) "
        "VALUES (:t, 'rme.soap.write', :e, :why, :a)"
    )
    _expect_violation(conn, base, {"t": target, "e": "maybe", "why": "x", "a": admin})
    _expect_violation(conn, base, {"t": target, "e": "deny", "why": "  ", "a": admin})


def test_session_stores_sha256_hash_only(conn: Connection) -> None:
    role = _role(conn)
    user = _user(conn, role)
    _expect_violation(
        conn,
        "INSERT INTO active_sessions (user_id, token_hash, expires_at) "
        "VALUES (:u, :h, now() + interval '1 hour')",
        {"u": user, "h": b"short"},
    )


def test_role_in_use_cannot_be_deleted(conn: Connection) -> None:
    role = _role(conn)
    _user(conn, role)
    _expect_violation(conn, "DELETE FROM roles WHERE id = :r", {"r": role})


SEEDED_ROLES = {
    "super_admin",
    "dokter",
    "perawat_bidan",
    "apoteker",
    "analis_penunjang",
    "pendaftaran_rm",
    "kasir",
    "validator_sppk",
    "validator_sprad",
    "kepala_unit",
    "gizi",
    "rehab",
    "cssd",
    "direksi",
}


def test_seed_has_all_roles_each_with_permissions(conn: Connection) -> None:
    rows = conn.execute(
        text(
            "SELECT r.code, count(rp.permission) FROM roles r "
            "LEFT JOIN role_permissions rp ON rp.role_id = r.id "
            "WHERE r.code = ANY(:codes) GROUP BY r.code"
        ),
        {"codes": list(SEEDED_ROLES)},
    ).all()
    assert {code for code, _ in rows} == SEEDED_ROLES
    assert all(n > 0 for _, n in rows)


def test_only_super_admin_manages_overrides(conn: Connection) -> None:
    holders = (
        conn.execute(
            text(
                "SELECT r.code FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
                "WHERE rp.permission = 'rbac.override.manage'"
            )
        )
        .scalars()
        .all()
    )
    assert holders == ["super_admin"]


def test_seed_creates_no_accounts(conn: Connection) -> None:
    assert conn.execute(text("SELECT count(*) FROM staff_users")).scalar_one() == 0
