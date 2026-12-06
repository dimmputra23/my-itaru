"""Trigger kunci SOAP/CPPT (ADR-0014) di Postgres nyata. Butuh TEST_DATABASE_URL; di-rollback."""

import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL tidak diisi"
)


@pytest.fixture
def encounter(conn: Connection, staff_id: str) -> str:
    pid = conn.execute(
        text(
            "INSERT INTO patients (full_name, birth_date, sex, created_by) "
            "VALUES ('Pasien', '1990-01-01', 'male', :s) RETURNING id"
        ),
        {"s": staff_id},
    ).scalar_one()
    return str(
        conn.execute(
            text(
                "INSERT INTO encounters (patient_id, encounter_class, payer_type, created_by) "
                "VALUES (:p, 'EMER', 'umum', :s) RETURNING id"
            ),
            {"p": pid, "s": staff_id},
        ).scalar_one()
    )


def _fails(conn: Connection, sql: str, params: dict) -> None:
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text(sql), params)
    sp.rollback()


def _soap(conn: Connection, enc: str, staff: str, **extra: object) -> str:
    cols = {"encounter_id": enc, "author_id": staff, "plan": "uji", **extra}
    names = ", ".join(cols)
    vals = ", ".join(f":{k}" for k in cols)
    return str(
        conn.execute(
            text(f"INSERT INTO soap_notes ({names}) VALUES ({vals}) RETURNING id"),  # noqa: S608
            cols,
        ).scalar_one()
    )


def test_locked_soap_is_immutable_even_for_owner_sql(
    conn: Connection, encounter: str, staff_id: str
) -> None:
    draft = _soap(conn, encounter, staff_id)
    conn.execute(text("UPDATE soap_notes SET plan = 'ubah' WHERE id = :id"), {"id": draft})
    conn.execute(text("UPDATE soap_notes SET locked_at = now() WHERE id = :id"), {"id": draft})
    _fails(conn, "UPDATE soap_notes SET plan = 'palsu' WHERE id = :id", {"id": draft})
    _fails(conn, "UPDATE soap_notes SET locked_at = NULL WHERE id = :id", {"id": draft})
    _fails(conn, "DELETE FROM soap_notes WHERE id = :id", {"id": draft})
    _fails(conn, "TRUNCATE soap_notes", {})


def test_soap_addendum_rules(conn: Connection, encounter: str, staff_id: str) -> None:
    draft = _soap(conn, encounter, staff_id)
    sql = (
        "INSERT INTO soap_notes (encounter_id, author_id, plan, amends_id, locked_at) "
        "VALUES (:e, :a, 'add', :t, now())"
    )
    # Ke draf (belum terkunci) ditolak.
    _fails(conn, sql, {"e": encounter, "a": staff_id, "t": draft})
    conn.execute(text("UPDATE soap_notes SET locked_at = now() WHERE id = :id"), {"id": draft})
    conn.execute(text(sql), {"e": encounter, "a": staff_id, "t": draft})
    add = conn.execute(
        text("SELECT id FROM soap_notes WHERE amends_id = :t"), {"t": draft}
    ).scalar_one()
    # Ke addendum (bukan akar) ditolak; addendum tanpa kunci ditolak.
    _fails(conn, sql, {"e": encounter, "a": staff_id, "t": add})
    _fails(
        conn,
        "INSERT INTO soap_notes (encounter_id, author_id, plan, amends_id) "
        "VALUES (:e, :a, 'x', :t)",
        {"e": encounter, "a": staff_id, "t": draft},
    )


def test_cppt_only_single_verification(conn: Connection, encounter: str, staff_id: str) -> None:
    entry = conn.execute(
        text(
            "INSERT INTO cppt_entries (encounter_id, author_id, profession, subjective) "
            "VALUES (:e, :a, 'perawat', 'uji') RETURNING id"
        ),
        {"e": encounter, "a": staff_id},
    ).scalar_one()
    _fails(conn, "UPDATE cppt_entries SET subjective = 'palsu' WHERE id = :id", {"id": entry})
    _fails(
        conn,
        "UPDATE cppt_entries SET subjective = 'palsu', verified_by = :a, verified_at = now() "
        "WHERE id = :id",
        {"id": entry, "a": staff_id},
    )
    conn.execute(
        text("UPDATE cppt_entries SET verified_by = :a, verified_at = now() WHERE id = :id"),
        {"id": entry, "a": staff_id},
    )
    _fails(
        conn,
        "UPDATE cppt_entries SET verified_by = :a, verified_at = now() WHERE id = :id",
        {"id": entry, "a": staff_id},
    )
    _fails(conn, "DELETE FROM cppt_entries WHERE id = :id", {"id": entry})
    _fails(
        conn,
        "INSERT INTO cppt_entries (encounter_id, author_id, profession, plan, verified_by, "
        "verified_at) VALUES (:e, :a, 'dokter', 'x', :a, now())",
        {"e": encounter, "a": staff_id},
    )


def test_diagnosis_constraints(conn: Connection, encounter: str, staff_id: str) -> None:
    conn.execute(
        text(
            "INSERT INTO icd10_codes (code, display, source_version) VALUES "
            "('U11', 'a', 'uji'), ('U12', 'b', 'uji') ON CONFLICT DO NOTHING"
        )
    )
    sql = (
        "INSERT INTO diagnoses_icd10 (encounter_id, icd10_code, rank, author_id) "
        "VALUES (:e, :c, :r, :a)"
    )
    p = {"e": encounter, "a": staff_id}
    conn.execute(text(sql), {**p, "c": "U11", "r": "primary"})
    _fails(conn, sql, {**p, "c": "U12", "r": "primary"})
    _fails(conn, sql, {**p, "c": "U11", "r": "secondary"})
    _fails(conn, sql, {**p, "c": "ZZZ", "r": "secondary"})
    _fails(conn, sql, {**p, "c": "U12", "r": "utama"})
    assert uuid.UUID(encounter)
