"""Skema patients/encounters (domain 02, ADR-0012) di Postgres nyata. Butuh TEST_DATABASE_URL."""

import base64
import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from core_api.phi import NikCipher

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ARGON = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNoaGFzaA"
CIPHER = NikCipher(base64.b64encode(b"\x01" * 32).decode(), base64.b64encode(b"\x02" * 32).decode())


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


def _patient(conn: Connection, staff: str, **over: object) -> tuple[str, str]:
    row = {
        "full_name": "Pasien Uji",
        "birth_date": "1990-01-01",
        "sex": "female",
        "created_by": staff,
        **over,
    }
    names = ", ".join(row)
    params = ", ".join(f":{k}" for k in row)
    r = conn.execute(
        text(f"INSERT INTO patients ({names}) VALUES ({params}) RETURNING id, mrn"),  # noqa: S608
        row,
    ).one()
    return str(r.id), r.mrn


def _violates(conn: Connection, fn) -> None:  # noqa: ANN001
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        fn()
    sp.rollback()


def test_mrn_is_8_digit_sequence(conn: Connection, staff: str) -> None:
    _, a = _patient(conn, staff)
    _, b = _patient(conn, staff)
    assert len(a) == 8 and a.isdigit()
    assert int(b) == int(a) + 1


def test_nik_pair_and_uniqueness(conn: Connection, staff: str) -> None:
    nik = "3578010101900001"
    enc, idx = CIPHER.encrypt(nik), CIPHER.blind_index(nik)
    _patient(conn, staff, nik_ciphertext=enc, nik_blind_index=idx)
    stored = conn.execute(
        text("SELECT nik_ciphertext FROM patients WHERE nik_blind_index = :i"), {"i": idx}
    ).scalar_one()
    assert CIPHER.decrypt(stored) == nik
    # NIK sama (enkripsi beda) tetap ditolak lewat blind index.
    _violates(
        conn,
        lambda: _patient(conn, staff, nik_ciphertext=CIPHER.encrypt(nik), nik_blind_index=idx),
    )
    _violates(conn, lambda: _patient(conn, staff, nik_ciphertext=enc))
    _violates(conn, lambda: _patient(conn, staff, nik_blind_index=b"\x00" * 32))
    _patient(conn, staff)  # tanpa NIK boleh


@pytest.mark.parametrize(
    "over",
    [
        {"full_name": "  "},
        {"sex": "L"},
        {"birth_date": "1850-01-01"},
        {"phone": "08-123"},
        {"region_code": "99.99"},
    ],
)
def test_patient_checks(conn: Connection, staff: str, over: dict) -> None:
    _violates(conn, lambda: _patient(conn, staff, **over))


def _encounter(conn: Connection, staff: str, patient: str, **over: object) -> None:
    row = {
        "patient_id": patient,
        "encounter_class": "EMER",
        "payer_type": "umum",
        "created_by": staff,
        **over,
    }
    names = ", ".join(row)
    params = ", ".join(f":{k}" for k in row)
    conn.execute(text(f"INSERT INTO encounters ({names}) VALUES ({params})"), row)  # noqa: S608


def test_encounter_rules(conn: Connection, staff: str) -> None:
    pid, _ = _patient(conn, staff)
    _encounter(conn, staff, pid)
    status = conn.execute(text("SELECT status FROM encounters WHERE patient_id = :p"), {"p": pid})
    assert status.scalar_one() == "planned"
    for over in (
        {"encounter_class": "OBS"},
        {"status": "done"},
        {"payer_type": "jamkesda"},
        {"status": "finished"},  # tanpa ended_at
        {"encounter_class": "AMB", "status": "arrived"},  # rawat jalan aktif tanpa poli
        {"ended_at": "2000-01-01T00:00:00Z"},  # sebelum started_at
    ):
        _violates(conn, lambda o=over: _encounter(conn, staff, pid, **o))
    _encounter(conn, staff, pid, status="finished", ended_at="2999-01-01T00:00:00Z")


def test_patient_with_encounter_cannot_be_deleted(conn: Connection, staff: str) -> None:
    pid, _ = _patient(conn, staff)
    _encounter(conn, staff, pid)
    _violates(conn, lambda: conn.execute(text("DELETE FROM patients WHERE id = :p"), {"p": pid}))
