"""Domain 06 ICU (ADR-0019): admisi, flowsheet append-only, ventilator, balance cairan."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ADMIT = "icu.admission.manage"
VENT = "icu.ventilator.write"
VITALS = "vitals.write"
FLUID = "fluid_balance.write"
NURSE = f"{ADMIT},{VENT},{VITALS},{FLUID},patient.read"


def iso(dt: datetime) -> str:
    return dt.isoformat()


def now() -> datetime:
    return datetime.now(UTC)


def new_encounter(client: TestClient, cls: str = "IMP") -> str:
    # NIK uji tetap, jadi satu pasien per test; tiap episode memakai kunjungan baru.
    pid = getattr(client, "icu_patient", None)
    if pid is None:
        r = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register")
        pid = client.icu_patient = r.json()["id"]
    body = {"patient_id": pid, "encounter_class": cls, "payer_type": "umum"}
    r = call(client, "POST", "/api/v1/encounters", body, perms="patient.register")
    assert r.status_code == 201, r.text
    return r.json()["id"]


def bed() -> str:
    return f"ICU-{uuid.uuid4().hex[:6]}"


def admit(client: TestClient, hours_ago: int = 1, **kw) -> dict:  # noqa: ANN003
    body = {
        "encounter_id": new_encounter(client),
        "bed_code": bed(),
        "source": "igd",
        "admitted_at": iso(now() - timedelta(hours=hours_ago)),
        **kw,
    }
    r = call(client, "POST", "/api/v1/icu/admissions", body, perms=NURSE)
    assert r.status_code == 201, r.text
    return r.json()


def post(client: TestClient, adm: str, kind: str, body: dict, perms: str = NURSE):  # noqa: ANN201
    return call(client, "POST", f"/api/v1/icu/admissions/{adm}/{kind}", body, perms=perms)


def test_admission_rules(client: TestClient, conn: Connection, staff_id: str) -> None:
    a = admit(client)
    assert a["status"] == "active" and a["last_vital_at"] is None and len(a["mrn"]) == 8
    same_enc = {"encounter_id": a["encounter_id"], "bed_code": bed(), "source": "ok"}
    r = call(client, "POST", "/api/v1/icu/admissions", same_enc, perms=ADMIT)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ICU_ALREADY_ADMITTED"
    same_bed = {"encounter_id": new_encounter(client), "bed_code": a["bed_code"], "source": "ok"}
    r = call(client, "POST", "/api/v1/icu/admissions", same_bed, perms=ADMIT)
    assert r.json()["error"]["code"] == "ICU_BED_OCCUPIED"
    amb = {"encounter_id": new_encounter(client, "EMER"), "bed_code": bed(), "source": "igd"}
    r = call(client, "POST", "/api/v1/icu/admissions", amb, perms=ADMIT)
    assert r.json()["error"]["code"] == "ENCOUNTER_NOT_INPATIENT"
    bad_bed = {**amb, "bed_code": "bed 1; drop"}
    assert call(client, "POST", "/api/v1/icu/admissions", bad_bed, perms=ADMIT).status_code == 422
    assert call(client, "POST", "/api/v1/icu/admissions", same_bed, perms=VITALS).status_code == 403
    future = {**same_bed, "bed_code": bed(), "admitted_at": iso(now() + timedelta(hours=1))}
    r = call(client, "POST", "/api/v1/icu/admissions", future, perms=ADMIT)
    assert r.json()["error"]["code"] == "TIME_IN_FUTURE"

    census = call(client, "GET", "/api/v1/icu/admissions", perms="patient.read").json()["items"]
    assert a["id"] in {c["id"] for c in census}
    assert call(client, "GET", "/api/v1/icu/admissions", perms="rx.write").status_code == 403

    path = f"/api/v1/icu/admissions/{a['id']}/discharge"
    early = {"disposition": "ranap", "discharged_at": iso(now() - timedelta(hours=2))}
    assert call(client, "POST", path, early, perms=ADMIT).json()["error"]["code"] == (
        "TIME_BEFORE_ADMISSION"
    )
    r = call(client, "POST", path, {"disposition": "ranap"}, perms=ADMIT)
    assert r.status_code == 200 and r.json()["status"] == "discharged"
    assert call(client, "POST", path, {"disposition": "ranap"}, perms=ADMIT).status_code == 409
    vit = post(client, a["id"], "vitals", {"observed_at": iso(now()), "heart_rate": 80})
    assert vit.json()["error"]["code"] == "ICU_NOT_ACTIVE"
    # bed kosong lagi setelah pulang
    reuse = {"encounter_id": new_encounter(client), "bed_code": a["bed_code"], "source": "ranap"}
    assert call(client, "POST", "/api/v1/icu/admissions", reuse, perms=ADMIT).status_code == 201
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'icu.%' ORDER BY id")
    ).scalars()
    assert all(d == {} for d in details)


def test_vitals_corrections_append_only(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    a = admit(client)["id"]
    t = now() - timedelta(minutes=30)
    body = {
        "observed_at": iso(t),
        "heart_rate": 110,
        "systolic": 90,
        "diastolic": 60,
        "temperature": "38.5",
        "gcs_e": 3,
        "gcs_v": 4,
        "gcs_m": 6,
    }
    r = post(client, a, "vitals", body)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["map"] == 70 and v["gcs_total"] == 13 and v["temperature"] == "38.5"
    invalid = [
        {"observed_at": iso(t)},
        {"observed_at": iso(t), "systolic": 120},
        {"observed_at": iso(t), "systolic": 80, "diastolic": 90},
        {"observed_at": iso(t), "gcs_e": 4},
        {"observed_at": iso(t), "spo2": 101},
        {"observed_at": iso(t), "is_void": True},
        {"observed_at": "2026-01-01T07:00:00", "heart_rate": 80},
        {"observed_at": iso(t), "heart_rate": 80, "extra": 1},
    ]
    for b in invalid:
        assert post(client, a, "vitals", b).status_code == 422, b
    early = post(client, a, "vitals", {"observed_at": iso(now() - timedelta(hours=3)), "spo2": 95})
    assert early.json()["error"]["code"] == "TIME_BEFORE_ADMISSION"
    assert post(client, a, "vitals", {**body}, perms=VENT).status_code == 403

    fix = post(client, a, "vitals", {**body, "heart_rate": 100, "supersedes_id": v["id"]})
    assert fix.status_code == 201
    again = post(client, a, "vitals", {**body, "supersedes_id": v["id"]})
    assert again.json()["error"]["code"] == "FLOW_NOT_CORRECTABLE"
    items = call(client, "GET", f"/api/v1/icu/admissions/{a}/vitals", perms="patient.read")
    assert [i["heart_rate"] for i in items.json()["items"]] == [100]
    void = {"observed_at": iso(t), "is_void": True, "supersedes_id": fix.json()["id"]}
    r = post(client, a, "vitals", void)
    assert r.status_code == 201 and r.json() is None
    items = call(client, "GET", f"/api/v1/icu/admissions/{a}/vitals", perms="patient.read")
    assert items.json()["items"] == []
    assert (
        conn.execute(
            text("SELECT count(*) FROM icu_vital_flows WHERE admission_id = :a"), {"a": a}
        ).scalar()
        == 3
    )

    for sql in (
        "UPDATE icu_vital_flows SET heart_rate = 1 WHERE admission_id = :a",
        "DELETE FROM icu_vital_flows WHERE admission_id = :a",
    ):
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sql), {"a": a})
    keys = conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'icu.vital.create'")
    ).scalars()
    assert all(set(d) == {"row_id", "correction", "void"} for d in keys)


def test_ventilator_and_fluid_balance(client: TestClient, staff_id: str) -> None:
    a = admit(client, hours_ago=72)["id"]
    vent = {"observed_at": iso(now()), "mode": "simv", "fio2": 40, "peep": 5}
    assert post(client, a, "ventilator", vent, perms=VITALS).status_code == 403
    assert post(client, a, "ventilator", {"observed_at": iso(now()), "fio2": 40}).status_code == 422
    assert post(client, a, "ventilator", {**vent, "fio2": 10}).status_code == 422
    assert post(client, a, "ventilator", vent, perms=VENT).status_code == 201
    adm = call(client, "GET", f"/api/v1/icu/admissions/{a}", perms="patient.read").json()
    assert adm["ventilator_mode"] == "simv"

    summary_path = f"/api/v1/icu/admissions/{a}/fluid-balance"
    cur = call(client, "GET", summary_path, perms="patient.read").json()
    day = (datetime.fromisoformat(cur["day"]) - timedelta(days=1)).date().isoformat()
    start = datetime.fromisoformat(cur["window_start"]) - timedelta(days=1)
    entries = [
        (1, "intake", "infus", 500),
        (8, "output", "urin", 200),
        (15, "intake", "oral", 100),
        (23, "output", "urin", 300),
        (24, "intake", "oral", 999),  # hari berikutnya
    ]
    for h, d, rt, ml in entries:
        b = {
            "observed_at": iso(start + timedelta(hours=h)),
            "direction": d,
            "route": rt,
            "volume_ml": ml,
        }
        assert post(client, a, "fluids", b, perms=FLUID).status_code == 201
    mismatch = {"observed_at": iso(start), "direction": "intake", "route": "urin", "volume_ml": 5}
    assert post(client, a, "fluids", mismatch).status_code == 422
    s = call(client, "GET", f"{summary_path}?day={day}", perms="patient.read").json()
    assert (s["intake_ml"], s["output_ml"], s["balance_ml"]) == (600, 500, 100)
    assert {x["shift"]: x["balance_ml"] for x in s["shifts"]} == {
        "pagi": 500,
        "siang": -200,
        "malam": -200,
    }
    assert {(x["route"], x["volume_ml"]) for x in s["routes"]} == {
        ("infus", 500),
        ("oral", 100),
        ("urin", 500),
    }
