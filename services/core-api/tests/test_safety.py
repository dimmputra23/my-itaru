"""Domain 15 Patient Safety (ADR-0028): alergi, interaksi, LASA/high-alert, insiden."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_hr import new_staff
from test_icu import new_encounter
from test_patients_api import DB_URL, call
from test_pharmacy import DOC, item

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

RULES = "safety.rules.manage"
INC = "safety.incident.manage"
IX = "/api/v1/safety/drug-interactions"
R = "/api/v1/safety/lasa-rules"
S = "/api/v1/safety/incidents"
CHECK = "/api/v1/pharmacy/safety-check"


@pytest.fixture
def encounter(client: TestClient, staff_id: str) -> str:
    return new_encounter(client, "EMER")


def _patient(client: TestClient, enc: str) -> str:
    return call(client, "GET", f"/api/v1/encounters/{enc}", perms="patient.read").json()[
        "patient_id"
    ]


def test_allergy_interaction_rules_feed_safety_check(
    client: TestClient, conn: Connection, staff_id: str, encounter: str
) -> None:
    amox = item(client, name="Amoxsan 500", generic_name="Amoksisilin")
    amox2 = item(client, name="Amoxil 500", generic_name="amoksisilin")
    warf = item(client, name="Warfarin 2", generic_name="Warfarin")
    asa = item(client, name="Aspirin 80", generic_name="Asam asetilsalisilat")
    hydr = item(client, name="Hidroksizin 25")
    alat = item(client, name="Kasa steril", kind="alkes")
    pid = _patient(client, encounter)
    A = f"/api/v1/patients/{pid}/allergies"

    body = {"allergen_kind": "obat", "item_id": amox["id"], "severity": "berat"}
    assert call(client, "POST", A, body, perms="patient.read").status_code == 403
    r = call(client, "POST", A, body, perms="triage.write")
    assert r.status_code == 201 and r.json()["allergen"] == "Amoksisilin", r.text
    allergy = r.json()
    assert call(client, "POST", A, body, perms=DOC).json()["error"]["code"] == "ALLERGY_DUPLICATE"
    bad = {"allergen_kind": "makanan", "item_id": amox["id"], "severity": "ringan"}
    assert call(client, "POST", A, bad, perms=DOC).json()["error"]["code"] == (
        "ALLERGY_ITEM_NOT_DRUG"
    )
    nodrug = {"allergen_kind": "obat", "item_id": alat["id"], "severity": "ringan"}
    assert call(client, "POST", A, nodrug, perms=DOC).json()["error"]["code"] == (
        "SAFETY_ITEM_NOT_DRUG"
    )
    empty = {"allergen_kind": "obat", "severity": "ringan"}
    assert call(client, "POST", A, empty, perms=DOC).json()["error"]["code"] == (
        "ALLERGY_ALLERGEN_REQUIRED"
    )
    food = {"allergen_kind": "makanan", "allergen": "Udang", "severity": "ringan"}
    assert call(client, "POST", A, food, perms=DOC).status_code == 201
    listed = call(client, "GET", A, perms="patient.read").json()
    assert [a["severity"] for a in listed] == ["berat", "ringan"]

    # interaksi: pasangan B–A dianggap sama dengan A–B
    ib = {"item_a_id": warf["id"], "item_b_id": asa["id"], "severity": "mayor"}
    ib["description"] = "Risiko perdarahan"
    assert call(client, "POST", IX, ib, perms=DOC).status_code == 403
    inter = call(client, "POST", IX, ib, perms=RULES)
    assert inter.status_code == 201, inter.text
    swap = {**ib, "item_a_id": asa["id"], "item_b_id": warf["id"]}
    assert call(client, "POST", IX, swap, perms=RULES).json()["error"]["code"] == (
        "INTERACTION_DUPLICATE"
    )
    same = {**ib, "item_b_id": warf["id"]}
    assert call(client, "POST", IX, same, perms=RULES).status_code == 422
    assert len(call(client, "GET", f"{IX}?item_id={asa['id']}", perms=DOC).json()) == 1

    # aturan LASA wajib pasangan; membuat aturan menyalakan penanda katalog
    lasa = {"item_id": hydr["id"], "rule_kind": "lasa", "instruction": "Tall man: hidrOKSIzin"}
    assert call(client, "POST", R, lasa, perms=RULES).json()["error"]["code"] == (
        "SAFETY_RULE_PAIR_REQUIRED"
    )
    rule = call(client, "POST", R, {**lasa, "paired_item_id": amox2["id"]}, perms=RULES)
    assert rule.status_code == 201 and rule.json()["paired_item_name"] == "Amoxil 500"
    ha = {"item_id": warf["id"], "rule_kind": "high_alert", "paired_item_id": asa["id"]}
    ha["instruction"] = "Cek INR"
    assert call(client, "POST", R, ha, perms=RULES).status_code == 422
    del ha["paired_item_id"]
    assert call(client, "POST", R, ha, perms=RULES).status_code == 201
    flag = "SELECT is_lasa FROM items_catalog WHERE id = :i"
    assert conn.execute(text(flag), {"i": hydr["id"]}).scalar_one()

    ids = [amox2["id"], warf["id"], asa["id"]]
    w = call(client, "POST", CHECK, {"item_ids": ids, "encounter_id": encounter}, perms=DOC)
    got = {(x["name"], x["kind"]): x["detail"] for x in w.json()["warnings"]}
    assert got[("Amoxil 500", "allergy")] == "Alergi Amoksisilin (berat)"  # cocok via generik
    assert got[("Amoxil 500", "lasa")] == "Tall man: hidrOKSIzin"
    assert got[("Warfarin 2", "high_alert")] == "Cek INR"
    assert got[("Warfarin 2", "interaction")].startswith("Interaksi mayor dengan Aspirin 80")
    assert got[("Aspirin 80", "interaction")].startswith("Interaksi mayor dengan Warfarin 2")
    # tanpa kunjungan: tidak ada temuan alergi
    w = call(client, "POST", CHECK, {"item_ids": ids}, perms=DOC).json()["warnings"]
    assert "allergy" not in {x["kind"] for x in w}

    # resep dengan obat alergen wajib konfirmasi
    rx = {"items": [{"item_id": amox["id"], "quantity": 1, "signa": "1x1"}]}
    path = f"/api/v1/encounters/{encounter}/prescriptions"
    assert call(client, "POST", path, rx, perms=DOC).json()["error"]["code"] == (
        "SAFETY_CHECK_REQUIRED"
    )

    # nonaktifkan alergi & interaksi → peringatan hilang
    off = call(client, "POST", f"/api/v1/patient-allergies/{allergy['id']}/inactivate", perms=DOC)
    assert off.json()["status"] == "inactive"
    again = call(client, "POST", f"/api/v1/patient-allergies/{allergy['id']}/inactivate", perms=DOC)
    assert again.json()["error"]["code"] == "ALLERGY_ALREADY_INACTIVE"
    patch = call(client, "PATCH", f"{IX}/{inter.json()['id']}", {"is_active": False}, perms=RULES)
    assert patch.json()["is_active"] is False
    nul = call(client, "PATCH", f"{IX}/{inter.json()['id']}", {"severity": None}, perms=RULES)
    assert nul.status_code == 422
    w = call(client, "POST", CHECK, {"item_ids": ids, "encounter_id": encounter}, perms=DOC)
    assert {x["kind"] for x in w.json()["warnings"]} == {"lasa", "high_alert"}
    assert len(call(client, "GET", f"{A}?include_inactive=true", perms=DOC).json()) == 2


def test_incident_reporting_and_governance(
    client: TestClient, conn: Connection, staff_id: str, encounter: str
) -> None:
    now = datetime.now(UTC)
    body = {
        "incident_type": "knc",
        "occurred_at": (now - timedelta(hours=1)).isoformat(),
        "location": "IGD",
        "encounter_id": encounter,
        "description": "Obat hampir tertukar",
    }
    future = {**body, "occurred_at": (now + timedelta(hours=1)).isoformat()}
    assert call(client, "POST", S, future, perms="").json()["error"]["code"] == (
        "INCIDENT_IN_FUTURE"
    )
    naive = {**body, "occurred_at": "2026-01-01T10:00:00"}
    assert call(client, "POST", S, naive, perms="").status_code == 422
    r = call(client, "POST", S, body, perms="")  # semua staf boleh melapor
    assert r.status_code == 201 and r.json()["patient_id"] == _patient(client, encounter), r.text
    inc = r.json()
    sentinel = call(client, "POST", S, {**body, "incident_type": "sentinel"}, perms="").json()
    assert sentinel["grading"] == "merah"

    other = new_staff(conn)
    conn.execute(
        text(
            "INSERT INTO safety_incidents (incident_type, occurred_at, location, description, "
            "reported_by) VALUES ('ktc', now(), 'Ranap', 'x', :by)"
        ),
        {"by": other},
    )
    mine = {i["id"] for i in call(client, "GET", S, perms="patient.read").json()}
    assert mine == {inc["id"], sentinel["id"]}
    assert len(call(client, "GET", S, perms=INC).json()) == 3

    sid = sentinel["id"]
    bad = call(client, "POST", f"{S}/{sid}/investigate", {"grading": "hijau"}, perms=INC)
    assert bad.json()["error"]["code"] == "INCIDENT_SENTINEL_RED"
    iid = inc["id"]
    close = {"resolution": "Label LASA dipasang"}
    assert call(client, "POST", f"{S}/{iid}/close", close, perms=INC).json()["error"]["code"] == (
        "INCIDENT_NOT_INVESTIGATING"
    )
    assert (
        call(client, "POST", f"{S}/{iid}/investigate", {"grading": "hijau"}, perms="").status_code
        == 403
    )
    r = call(client, "POST", f"{S}/{iid}/investigate", {"grading": "kuning"}, perms=INC)
    assert r.json()["status"] == "investigating" and r.json()["grading"] == "kuning"
    r = call(client, "POST", f"{S}/{iid}/close", close, perms=INC)
    assert r.json()["status"] == "closed" and r.json()["closed_at"]
    assert call(client, "POST", f"{S}/{iid}/investigate", {"grading": "biru"}, perms=INC).json()[
        "error"
    ]["code"] == ("INCIDENT_CLOSED")
    assert [i["id"] for i in call(client, "GET", f"{S}?status=closed", perms=INC).json()] == [iid]


def test_db_constraints(conn: Connection, staff_id: str) -> None:
    def bad(sql: str, **params: object) -> None:
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sql), {"by": staff_id, **params})

    bad(
        "INSERT INTO safety_incidents (incident_type, occurred_at, location, description, "
        "reported_by, grading) VALUES ('sentinel', now(), 'x', 'x', :by, 'kuning')"
    )
    bad(
        "INSERT INTO safety_incidents (incident_type, occurred_at, location, description, "
        "reported_by, status) VALUES ('ktd', now(), 'x', 'x', :by, 'closed')"
    )
    ids = (
        conn.execute(
            text(
                "INSERT INTO items_catalog (code, name, uom, kind) VALUES "
                "('DBZ1', 'A', 'tab', 'obat'), ('DBZ2', 'B', 'tab', 'obat') RETURNING id"
            )
        )
        .scalars()
        .all()
    )
    lo, hi = sorted(ids, key=str)
    bad(
        "INSERT INTO drug_interactions (item_a_id, item_b_id, severity, description, created_by) "
        "VALUES (:a, :b, 'minor', 'x', :by)",
        a=hi,
        b=lo,
    )
    bad(
        "INSERT INTO lasa_high_alert_rules (item_id, rule_kind, instruction, created_by) "
        "VALUES (:a, 'lasa', 'x', :by)",
        a=lo,
    )


def test_incident_report_deadline_and_red_rca(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    now = datetime.now(UTC)
    body = {"incident_type": "ktd", "location": "Ranap", "description": "Pasien jatuh"}
    on_time = call(
        client,
        "POST",
        S,
        {**body, "occurred_at": (now - timedelta(hours=47)).isoformat()},
        perms="",
    ).json()
    late = call(
        client,
        "POST",
        S,
        {**body, "occurred_at": (now - timedelta(hours=49)).isoformat()},
        perms="",
    ).json()
    assert on_time["reported_late"] is False and late["reported_late"] is True
    occurred = datetime.fromisoformat(late["occurred_at"])
    assert datetime.fromisoformat(late["report_deadline"]) == occurred + timedelta(hours=48)

    iid = late["id"]
    rca = {
        "root_cause": "Pagar tempat tidur tidak terpasang",
        "action_plan": "Cek pagar tiap shift",
    }
    assert call(client, "PUT", f"{S}/{iid}/rca", rca, perms=INC).json()["error"]["code"] == (
        "INCIDENT_NOT_INVESTIGATING"
    )
    call(client, "POST", f"{S}/{iid}/investigate", {"grading": "kuning"}, perms=INC)
    assert call(client, "PUT", f"{S}/{iid}/rca", rca, perms=INC).json()["error"]["code"] == (
        "INCIDENT_RCA_RED_ONLY"
    )
    call(client, "POST", f"{S}/{iid}/investigate", {"grading": "merah"}, perms=INC)
    assert call(client, "PUT", f"{S}/{iid}/rca", rca, perms="").status_code == 403
    close = {"resolution": "Selesai"}
    assert call(client, "POST", f"{S}/{iid}/close", close, perms=INC).json()["error"]["code"] == (
        "INCIDENT_RCA_REQUIRED"
    )
    r = call(client, "PUT", f"{S}/{iid}/rca", rca, perms=INC)
    assert r.status_code == 200 and r.json()["rca_root_cause"] == rca["root_cause"], r.text
    assert r.json()["rca_by_name"] and r.json()["rca_at"]
    assert call(client, "POST", f"{S}/{iid}/close", close, perms=INC).json()["status"] == "closed"
    assert call(client, "PUT", f"{S}/{iid}/rca", rca, perms=INC).status_code == 409


def test_rca_db_constraints(conn: Connection, staff_id: str) -> None:
    def bad(sql: str) -> None:
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sql), {"by": staff_id})

    base = (
        "INSERT INTO safety_incidents (incident_type, occurred_at, location, description, "
        "reported_by, status, grading, handled_by, resolution, closed_at"
    )
    # RCA setengah terisi.
    bad(
        "INSERT INTO safety_incidents (incident_type, occurred_at, location, description, "
        "reported_by, rca_root_cause) VALUES ('ktd', now(), 'x', 'x', :by, 'akar')"
    )
    # Merah ditutup tanpa RCA.
    bad(f"{base}) VALUES ('ktd', now(), 'x', 'x', :by, 'closed', 'merah', :by, 'r', now())")
