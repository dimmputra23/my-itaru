"""Command Center lintas cabang (B10, ADR-0039). Butuh TEST_DATABASE_URL; di-rollback."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_branch_scope import _branch, _place
from test_patients_api import DB_URL, NEW, call
from test_pharmacy import item, receive

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

OV = "/api/v1/command-center/overview"
CC = "command_center.read"


def test_overview_counts_and_scope(client: TestClient, conn: Connection, staff_id: str) -> None:
    a, b = _branch(conn, "ZC01", staff_id), _branch(conn, "ZC02", staff_id)
    assert call(client, "GET", OV, perms="patient.read").status_code == 403

    pid = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").json()["id"]
    enc = {"patient_id": pid, "payer_type": "umum"}
    for cls, br in (("EMER", a), ("IMP", a), ("EMER", b)):
        r = call(
            client,
            "POST",
            "/api/v1/encounters",
            {**enc, "encounter_class": cls, "branch_id": br},
            perms="patient.register",
        )
        assert r.status_code == 201, r.text
    conn.execute(
        text(
            "INSERT INTO cross_branch_transfers (patient_id, from_branch_id, to_branch_id, "
            "reason, requested_by) VALUES (:p, :a, :b, 'rujuk', :by)"
        ),
        {"p": pid, "a": a, "b": b, "by": staff_id},
    )
    obat = item(client)["id"]
    receive(client, obat, 10, 10, branch_id=a)  # ED 10 hari lagi -> hampir ED
    receive(client, obat, 10, 200, branch_id=a)

    ov = call(client, "GET", OV, perms=CC)
    assert ov.status_code == 200, ov.text
    rows = {r["branch_id"]: r for r in ov.json()["branches"]}
    assert rows[a]["visits_today"] == 2 and rows[a]["emer_today"] == 1
    assert rows[a]["imp_today"] == 1 and rows[a]["inpatients"] == 1
    assert rows[a]["transfers_out_pending"] == 1 and rows[a]["expiring_batches"] == 1
    assert rows[b]["visits_today"] == 1 and rows[b]["transfers_in_pending"] == 1
    assert None in rows  # baris "tanpa cabang" selalu ada
    assert ov.json()["totals"]["visits_today"] == sum(
        r["visits_today"] for r in ov.json()["branches"]
    )
    # Tanpa PHI: hanya hitungan & identitas cabang.
    assert "patient_id" not in ov.text and NEW["full_name"] not in ov.text

    # Staf cabang A tanpa izin pusat hanya melihat cabangnya (+ tanpa cabang).
    _place(conn, staff_id, a)
    scoped = {r["branch_id"] for r in call(client, "GET", OV, perms=CC).json()["branches"]}
    assert scoped == {a, None}
    # Izin pusat tetap lintas cabang.
    central = call(client, "GET", OV, perms="dashboard.executive.read").json()["branches"]
    assert {a, b} <= {r["branch_id"] for r in central}
