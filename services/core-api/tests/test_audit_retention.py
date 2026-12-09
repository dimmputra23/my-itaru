"""Retensi audit (ADR-0035) di Postgres nyata. Butuh TEST_DATABASE_URL; semua di-rollback."""

import gzip
import hashlib
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from core_api import audit_retention
from core_api.audit_retention import RetentionError, plan, seal_and_purge

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
needs_db = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")
CUTOFF = datetime(2020, 1, 1, tzinfo=UTC)


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


def _insert(conn: Connection) -> int:
    return conn.execute(
        text(
            "INSERT INTO audit_events (actor_kind, action, outcome) "
            "VALUES ('system', 'uji.retensi', 'success') RETURNING id"
        )
    ).scalar_one()


def _broken(conn: Connection) -> int | None:
    return conn.execute(text("SELECT first_broken_id FROM audit_verify()")).scalar_one()


def _hash(conn: Connection, event_id: int) -> bytes:
    return conn.execute(
        text("SELECT hash FROM audit_events WHERE id = :i"), {"i": event_id}
    ).scalar_one()


@needs_db
def test_seal_purge_keeps_chain_verifiable(conn: Connection, tmp_path: Path) -> None:
    _insert(conn)
    b = _insert(conn)
    c = _insert(conn)
    b_hash = _hash(conn, b)

    result = seal_and_purge(conn, CUTOFF, b, tmp_path)

    assert result["through_id"] == b
    assert conn.execute(text("SELECT min(id) FROM audit_events")).scalar_one() == c
    assert _broken(conn) is None
    seal = conn.execute(
        text("SELECT through_hash, row_count, archive_sha256 FROM audit_retention_seals")
    ).one()
    assert seal.through_hash == b_hash
    archive = tmp_path / f"audit-{result['first_id']}-{b}.jsonl.gz"
    assert hashlib.sha256(archive.read_bytes()).digest() == seal.archive_sha256
    lines = gzip.decompress(archive.read_bytes()).splitlines()
    assert len(lines) == seal.row_count == result["rows"]
    assert json.loads(lines[-1])["id"] == b
    assert not list(tmp_path.glob("*.tmp"))


@needs_db
def test_chain_continues_from_seal_after_full_purge(conn: Connection, tmp_path: Path) -> None:
    last = _insert(conn)
    last_hash = _hash(conn, last)
    seal_and_purge(conn, CUTOFF, last, tmp_path)
    assert conn.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == 0

    new = _insert(conn)
    prev = conn.execute(
        text("SELECT prev_hash FROM audit_events WHERE id = :i"), {"i": new}
    ).scalar_one()
    assert prev == last_hash
    assert _broken(conn) is None


@needs_db
def test_purge_is_idempotent(conn: Connection, tmp_path: Path) -> None:
    a = _insert(conn)
    seal_and_purge(conn, CUTOFF, a, tmp_path)
    assert seal_and_purge(conn, CUTOFF, a, tmp_path) == {"rows": 0}
    assert conn.execute(text("SELECT count(*) FROM audit_retention_seals")).scalar_one() == 1


@needs_db
def test_refuses_when_chain_already_broken(conn: Connection, tmp_path: Path) -> None:
    a = _insert(conn)
    _insert(conn)
    conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_mutation"))
    conn.execute(text("UPDATE audit_events SET outcome = 'error' WHERE id = :i"), {"i": a})
    conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_mutation"))
    with pytest.raises(RetentionError, match="rusak"):
        seal_and_purge(conn, CUTOFF, a, tmp_path)
    assert not list(tmp_path.iterdir())


@needs_db
def test_delete_outside_sealed_range_still_blocked(conn: Connection, tmp_path: Path) -> None:
    a = _insert(conn)
    b = _insert(conn)
    seal_and_purge(conn, CUTOFF, a, tmp_path)
    for sql in (
        # GUC tanpa segel yang menutupi baris: tetap ditolak.
        "SELECT set_config('myitaru.audit_purge', 'on', true); "
        "DELETE FROM audit_events WHERE id = :i",
        # Segel ada, tanpa GUC: tetap ditolak.
        "SELECT set_config('myitaru.audit_purge', 'off', true); "
        "DELETE FROM audit_events WHERE id = :i",
    ):
        sp = conn.begin_nested()
        with pytest.raises(DBAPIError, match="append-only"):
            for stmt in sql.split("; "):
                conn.execute(text(stmt), {"i": b})
        sp.rollback()


@needs_db
@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_retention_seals SET row_count = 1",
        "DELETE FROM audit_retention_seals",
        "TRUNCATE audit_retention_seals",
    ],
)
def test_seals_are_append_only(conn: Connection, tmp_path: Path, sql: str) -> None:
    seal_and_purge(conn, CUTOFF, _insert(conn), tmp_path)
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError, match="append-only"):
        conn.execute(text(sql))
    sp.rollback()


@needs_db
def test_plan_uses_cutoff(conn: Connection) -> None:
    a = _insert(conn)
    assert plan(conn, datetime.now(UTC) + timedelta(days=1)) >= a
    assert plan(conn, CUTOFF) is None or plan(conn, CUTOFF) < a


def test_cli_refuses_without_owner_decision(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "")
    monkeypatch.setenv("AUDIT_RETENTION_DATABASE_URL", "postgresql+psycopg://x@127.0.0.1/x")
    assert audit_retention.main([]) == 2


def test_cli_execute_requires_archive_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "30")
    monkeypatch.setenv("AUDIT_RETENTION_DATABASE_URL", "postgresql+psycopg://x@127.0.0.1/x")
    assert audit_retention.main(["--execute"]) == 2
