"""Audit trail hash-chain di Postgres nyata (ADR-0010-a). Butuh TEST_DATABASE_URL.

Semua test berjalan di transaksi yang di-rollback, jadi rantai bersama tidak rusak.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


def _insert(conn: Connection, action: str = "uji.audit.event", **extra: object) -> int:
    cols = {"actor_kind": "system", "action": action, "outcome": "success", **extra}
    names = ", ".join(cols)
    params = ", ".join(f":{k}" for k in cols)
    return conn.execute(
        text(f"INSERT INTO audit_events ({names}) VALUES ({params}) RETURNING id"),  # noqa: S608
        cols,
    ).scalar_one()


def _verify(conn: Connection) -> tuple[int, int | None]:
    checked, broken, *_ = conn.execute(text("SELECT * FROM audit_verify()")).one()
    return checked, broken


def test_trigger_links_chain_and_ignores_client_hash(conn: Connection) -> None:
    a = _insert(conn)
    b = _insert(conn, prev_hash=b"\x01" * 32, hash=b"\x02" * 32)
    rows = conn.execute(
        text("SELECT id, prev_hash, hash FROM audit_events WHERE id IN (:a, :b) ORDER BY id"),
        {"a": a, "b": b},
    ).all()
    assert rows[1].prev_hash == rows[0].hash
    assert rows[1].hash != b"\x02" * 32
    assert _verify(conn)[1] is None


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_events SET outcome = 'error' WHERE id = :id",
        "DELETE FROM audit_events WHERE id = :id",
        "TRUNCATE audit_events",
    ],
)
def test_mutation_is_blocked(conn: Connection, sql: str) -> None:
    event_id = _insert(conn)
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError, match="append-only"):
        conn.execute(text(sql), {"id": event_id})
    sp.rollback()


def test_audit_writer_role_can_only_insert_and_select(conn: Connection) -> None:
    conn.execute(text("CREATE ROLE myitaru_audit_writer_test NOLOGIN"))
    conn.execute(text("GRANT USAGE ON SCHEMA public TO myitaru_audit_writer_test"))
    conn.execute(text("GRANT SELECT, INSERT ON audit_events TO myitaru_audit_writer_test"))
    conn.execute(text("GRANT USAGE ON SEQUENCE audit_events_id_seq TO myitaru_audit_writer_test"))
    conn.execute(text("GRANT SELECT ON audit_retention_seals TO myitaru_audit_writer_test"))
    for sql in (
        "GRANT EXECUTE ON FUNCTION audit_event_hash(bytea, audit_events) "
        "TO myitaru_audit_writer_test",
        "GRANT EXECUTE ON FUNCTION audit_events_chain() TO myitaru_audit_writer_test",
        "GRANT EXECUTE ON FUNCTION audit_events_block() TO myitaru_audit_writer_test",
    ):
        conn.execute(text(sql))
    conn.execute(text("GRANT myitaru_audit_writer_test TO CURRENT_USER"))
    conn.execute(text("SET LOCAL ROLE myitaru_audit_writer_test"))

    event_id = _insert(conn)
    assert (
        conn.execute(
            text("SELECT id FROM audit_events WHERE id = :id"), {"id": event_id}
        ).scalar_one()
        == event_id
    )

    for sql, params in (
        ("UPDATE audit_events SET outcome = 'error' WHERE id = :id", {"id": event_id}),
        ("DELETE FROM audit_events WHERE id = :id", {"id": event_id}),
        ("TRUNCATE audit_events", {}),
    ):
        sp = conn.begin_nested()
        with pytest.raises(DBAPIError):
            conn.execute(text(sql), params)
        sp.rollback()


def test_verifier_detects_tampering_even_by_table_owner(conn: Connection) -> None:
    first = _insert(conn)
    _insert(conn)
    # Pemilik tabel bisa mematikan trigger; rantai tetap membongkarnya.
    conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_mutation"))
    conn.execute(
        text("UPDATE audit_events SET details = '{\"diubah\": true}' WHERE id = :id"),
        {"id": first},
    )
    conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_mutation"))
    checked, broken = _verify(conn)
    assert checked >= 2
    assert broken is not None and broken <= first


def test_verifier_detects_deleted_middle_row(conn: Connection) -> None:
    _insert(conn)
    middle = _insert(conn)
    _insert(conn)
    conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_mutation"))
    conn.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": middle})
    conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_mutation"))
    assert _verify(conn)[1] is not None


def test_details_must_be_object_and_action_dotted(conn: Connection) -> None:
    for extra in ({"details": "[]"}, {"action": "TanpaTitik"}):
        sp = conn.begin_nested()
        with pytest.raises(DBAPIError):
            _insert(conn, **extra)
        sp.rollback()
