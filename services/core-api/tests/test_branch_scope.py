"""Pelingkupan per cabang (ADR-0033). Butuh TEST_DATABASE_URL; di-rollback."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_masterdata import _parse
from test_patients_api import DB_URL, NEW, call
from test_pharmacy import NARC, STOCK, item, receive

from core_api import branch_scope
from core_api.config import get_settings
from core_api.edge_auth import StaffContext
from core_api.masterdata import ImportFailed, import_rows

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

REG = "patient.register"
HR = "hr.employee.manage"


def _branch(conn: Connection, code: str, by: str) -> str:
    return str(
        conn.execute(
            text(
                "INSERT INTO branches (code, name, kind, created_by) "
                "VALUES (:c, :c, 'klinik', :by) RETURNING id"
            ),
            {"c": code, "by": by},
        ).scalar_one()
    )


def _clinic(conn: Connection, branch: str | None) -> str:
    return str(
        conn.execute(
            text("INSERT INTO clinics (code, name, branch_id) VALUES (:c, 'P', :b) RETURNING id"),
            {"c": f"U{uuid.uuid4().hex[:8]}", "b": branch},
        ).scalar_one()
    )


def _place(conn: Connection, staff_id: str, branch: str | None) -> None:
    """Jadikan staf uji pegawai cabang `branch`."""
    conn.execute(
        text(
            "INSERT INTO employees (staff_user_id, branch_id, employee_no, full_name, unit, "
            "position, profession) VALUES (:u, :b, :n, 'Staf', 'umum', 'Staf', 'non_medis') "
            "ON CONFLICT (staff_user_id) DO UPDATE SET branch_id = EXCLUDED.branch_id"
        ),
        {"u": staff_id, "b": branch, "n": f"E{uuid.uuid4().hex[:8]}"},
    )


@pytest.fixture
def branches(conn: Connection, staff_id: str) -> tuple[str, str]:
    return _branch(conn, "ZB01", staff_id), _branch(conn, "ZB02", staff_id)


def test_encounter_scope(
    client: TestClient, conn: Connection, staff_id: str, branches: tuple[str, str]
) -> None:
    a, b = branches
    pid = call(client, "POST", "/api/v1/patients", NEW, perms=REG).json()["id"]
    base = {"patient_id": pid, "encounter_class": "EMER", "payer_type": "umum"}
    enc = "/api/v1/encounters"

    # Staf tanpa cabang (faskes tunggal) bebas memilih; poli bercabang menetapkan cabang.
    r = call(client, "POST", enc, {**base, "branch_id": b}, perms=REG)
    assert r.status_code == 201 and r.json()["branch_id"] == b
    in_b = r.json()["id"]
    amb = {**base, "encounter_class": "AMB", "clinic_id": _clinic(conn, a)}
    assert call(client, "POST", enc, amb, perms=REG).json()["branch_id"] == a
    r = call(client, "POST", enc, {**amb, "branch_id": b}, perms=REG)
    assert r.json()["error"]["code"] == "CLINIC_BRANCH_MISMATCH"
    assert (
        call(client, "POST", enc, {**base, "branch_id": str(uuid.uuid4())}, perms=REG).json()[
            "error"
        ]["code"]
        == "UNKNOWN_BRANCH"
    )

    # Staf cabang A: kunjungan baru otomatis A, cabang lain ditolak & tak terlihat.
    _place(conn, staff_id, a)
    r = call(client, "POST", enc, base, perms=REG)
    assert r.status_code == 201 and r.json()["branch_id"] == a
    assert call(client, "POST", enc, {**base, "branch_id": b}, perms=REG).status_code == 403
    assert call(client, "GET", f"{enc}/{in_b}", perms=REG).status_code == 404
    status = call(client, "POST", f"{enc}/{in_b}/status", {"status": "cancelled"}, perms=REG)
    assert status.status_code == 404
    listed = call(client, "GET", f"/api/v1/patients/{pid}/encounters", perms=REG).json()
    assert {e["branch_id"] for e in listed["encounters"]} == {a}

    # Izin pusat melihat lintas cabang.
    assert (
        call(client, "GET", f"{enc}/{in_b}", perms=f"{REG},dashboard.executive.read").status_code
        == 200
    )


def test_stock_scope(
    client: TestClient, conn: Connection, staff_id: str, branches: tuple[str, str]
) -> None:
    a, b = branches
    it = item(client)["id"]
    in_b = receive(client, it, 10, 400, branch_id=b)["batch_id"]
    _place(conn, staff_id, a)
    in_a = receive(client, it, 5, 400)["batch_id"]
    assert in_a != in_b  # identitas batch sama, cabang beda = baris beda

    q = f"/api/v1/pharmacy/stock?item_id={it}"
    assert [s["branch_id"] for s in call(client, "GET", q, perms=STOCK).json()["items"]] == [a]
    adjust = {"batch_id": in_b, "quantity_delta": -1, "reason": "opname"}
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/adjust", adjust, perms=STOCK).status_code
        == 404
    )
    move = {"batch_id": in_a, "to_location": "depo_ranap", "quantity": 2}
    r = call(client, "POST", "/api/v1/pharmacy/stock/transfer", move, perms=f"{STOCK},{NARC}")
    assert r.status_code == 200, r.text
    moved = conn.execute(
        text("SELECT branch_id FROM item_batches WHERE id = :id"), {"id": r.json()["batch_id"]}
    ).scalar_one()
    assert str(moved) == a


def test_employee_and_clinic_scope(
    client: TestClient, conn: Connection, staff_id: str, branches: tuple[str, str]
) -> None:
    a, b = branches
    _clinic(conn, b)
    shared = _clinic(conn, None)
    body = {"employee_no": "ZB-1", "full_name": "Pegawai B", "unit": "umum", "position": "x"}
    r = call(
        client,
        "POST",
        "/api/v1/hr/employees",
        {**body, "profession": "non_medis", "branch_id": b},
        perms=HR,
    )
    assert r.status_code == 201 and r.json()["branch_id"] == b
    other = r.json()["id"]

    _place(conn, staff_id, a)
    names = {
        e["full_name"]
        for e in call(client, "GET", "/api/v1/hr/employees", perms=HR).json()["items"]
    }
    assert "Pegawai B" not in names
    assert call(client, "GET", f"/api/v1/hr/employees/{other}", perms=HR).status_code == 404
    patch = call(client, "PATCH", f"/api/v1/hr/employees/{other}", {"position": "y"}, perms=HR)
    assert patch.status_code == 404
    clinics = call(client, "GET", "/api/v1/clinics", perms=REG).json()["clinics"]
    assert {c["branch_id"] for c in clinics} <= {a, None} and shared in {c["id"] for c in clinics}


def test_clinic_import_branch_code(conn: Connection, branches: tuple[str, str]) -> None:
    csv = "code,name,bpjs_poli_code,branch_code\nUJB1,A,,zb01\nUJB2,B,,\n"
    import_rows(conn, "clinics", _parse("clinics", csv), None)
    got = dict(
        conn.execute(text("SELECT code, branch_id FROM clinics WHERE code LIKE 'UJB%'")).all()
    )
    assert str(got["UJB1"]) == branches[0] and got["UJB2"] is None
    with pytest.raises(ImportFailed):
        import_rows(
            conn,
            "clinics",
            _parse("clinics", "code,name,bpjs_poli_code,branch_code\nUJB3,C,,NOPE\n"),
            None,
        )


def test_branch_timezone(conn: Connection, staff_id: str, branches: tuple[str, str]) -> None:
    a, b = branches
    conn.execute(
        text(
            "INSERT INTO branch_configs (branch_id, key, value, updated_by) "
            "VALUES (:b, 'timezone', 'Asia/Jayapura', :u)"
        ),
        {"b": a, "u": staff_id},
    )
    settings = get_settings().model_copy(update={"facility_timezone": "Asia/Makassar"})
    assert branch_scope.zone(conn, settings, uuid.UUID(a)).key == "Asia/Jayapura"
    assert branch_scope.zone(conn, settings, uuid.UUID(b)).key == "Asia/Makassar"
    assert branch_scope.zone(conn, settings, None).key == "Asia/Makassar"
    staff = StaffContext(uuid.UUID(staff_id), uuid.uuid4(), frozenset())
    _place(conn, staff_id, a)
    assert branch_scope.staff_zone(conn, staff, settings).key == "Asia/Jayapura"
    _place(conn, staff_id, None)
    assert branch_scope.staff_zone(conn, staff, settings).key == "Asia/Makassar"
