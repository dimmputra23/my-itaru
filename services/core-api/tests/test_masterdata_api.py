"""Endpoint baca master (poli, ICD). Butuh TEST_DATABASE_URL; di-rollback."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")


@pytest.fixture
def master(conn: Connection) -> None:
    conn.execute(
        text(
            "INSERT INTO clinics (code, name, is_active) VALUES "
            "('ZZA', 'Zz Poli Aktif', true), ('ZZN', 'Zz Poli Nonaktif', false)"
        )
    )
    conn.execute(
        text(
            "INSERT INTO icd10_codes (code, display, source_version, is_active) VALUES "
            "('Z98.1', 'Uji 100% status_a', 'uji', true), ('Z98.2', 'Uji lain', 'uji', false), "
            "('Z99.9', 'Kondisi Z98 terkait', 'uji', true)"
        )
    )


def test_clinics_active_only(client: TestClient, master: None) -> None:
    r = call(client, "GET", "/api/v1/clinics", perms="patient.register")
    names = [c["name"] for c in r.json()["clinics"]]
    assert "Zz Poli Aktif" in names and "Zz Poli Nonaktif" not in names
    assert call(client, "GET", "/api/v1/clinics", perms="billing.manage").status_code == 403
    assert call(client, "GET", "/api/v1/clinics", perms="hr.employee.manage").status_code == 200


def test_icd_search(client: TestClient, master: None) -> None:
    r = call(client, "GET", "/api/v1/icd10?q=z98", perms="rme.icd.write")
    codes = [c["code"] for c in r.json()["codes"]]
    assert codes[0] == "Z98.1" and "Z98.2" not in codes and "Z99.9" in codes  # kode dulu
    # Wildcard LIKE di-escape: '%' dan '_' dicari harfiah.
    r = call(client, "GET", "/api/v1/icd10?q=100%25", perms="patient.read")
    assert [c["code"] for c in r.json()["codes"]] == ["Z98.1"]
    r = call(client, "GET", "/api/v1/icd10?q=u_i", perms="patient.read")
    assert r.json()["codes"] == []
    assert call(client, "GET", "/api/v1/icd10?q=z", perms="patient.read").status_code == 422
    assert call(client, "GET", "/api/v1/icd9cm?q=zz", perms="kasir").status_code == 403
