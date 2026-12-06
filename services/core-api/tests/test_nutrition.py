"""Domain 08 Gizi (ADR-0021): skrining append-only, order diet, menu harian, distribusi makan."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call

from core_api.nutrition import screening_risk

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

SCREEN = "nutrition.screening.write"
DIET = "nutrition.diet_order.write"
MEAL = "nutrition.meal.distribute"
GIZI = f"{SCREEN},{DIET},{MEAL}"


def test_screening_risk_rules() -> None:
    assert [screening_risk("mst", s) for s in (0, 1, 2, 5)] == [
        "rendah",
        "rendah",
        "tinggi",
        "tinggi",
    ]
    assert screening_risk("nrs_2002", 2) == "rendah" and screening_risk("nrs_2002", 3) == "tinggi"
    assert [screening_risk("strong_kids", s) for s in (0, 1, 3, 4)] == [
        "rendah",
        "sedang",
        "sedang",
        "tinggi",
    ]


def test_screening_append_only_and_correction(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    enc = new_encounter(client, "EMER")
    body = {"encounter_id": enc, "method": "mst", "score": 3, "weight_kg": 50, "height_cm": 160}
    r = call(client, "POST", "/api/v1/nutrition/screenings", body, perms=SCREEN)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["risk"] == "tinggi" and s["needs_full_assessment"] and s["bmi"] == "19.5"
    bad = {**body, "score": 6}
    assert (
        call(client, "POST", "/api/v1/nutrition/screenings", bad, perms=SCREEN).status_code == 422
    )
    assert call(client, "POST", "/api/v1/nutrition/screenings", body, perms=DIET).status_code == 403

    fix = {"encounter_id": enc, "method": "mst", "score": 1, "supersedes_id": s["id"]}
    r = call(client, "POST", "/api/v1/nutrition/screenings", fix, perms=SCREEN)
    assert r.status_code == 201 and r.json()["risk"] == "rendah" and r.json()["bmi"] is None
    again = call(client, "POST", "/api/v1/nutrition/screenings", fix, perms=SCREEN)
    assert again.json()["error"]["code"] == "SCREENING_ALREADY_CORRECTED"
    other = {**fix, "encounter_id": new_encounter(client, "EMER")}
    r = call(client, "POST", "/api/v1/nutrition/screenings", other, perms=SCREEN)
    assert r.json()["error"]["code"] == "SCREENING_NOT_FOUND"

    view = call(client, "GET", f"/api/v1/encounters/{enc}/nutrition", perms="patient.read").json()
    assert [x["score"] for x in view["screenings"]] == [1]
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("UPDATE nutrition_assessments SET score = 0 WHERE id = :i"), {"i": s["id"]}
        )
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action = 'nutrition.screen' ORDER BY id")
    ).scalars()
    assert [d for d in details] == [{"correction": False}, {"correction": True}]


def test_diet_order_replace_and_stop(client: TestClient, conn: Connection, staff_id: str) -> None:
    amb = new_encounter(client, "EMER")
    r = call(
        client,
        "POST",
        "/api/v1/nutrition/diet-orders",
        {"encounter_id": amb, "diet_code": "biasa"},
        perms=DIET,
    )
    assert r.json()["error"]["code"] == "ENCOUNTER_NOT_INPATIENT"
    enc = new_encounter(client)
    first = {"encounter_id": enc, "diet_code": "dm", "energy_kcal": 1700, "notes": "alergi telur"}
    a = call(client, "POST", "/api/v1/nutrition/diet-orders", first, perms=DIET).json()
    assert a["status"] == "active" and a["texture"] == "biasa"
    second = {"encounter_id": enc, "diet_code": "rendah_garam", "texture": "lunak"}
    b = call(client, "POST", "/api/v1/nutrition/diet-orders", second, perms=DIET).json()
    view = call(client, "GET", f"/api/v1/encounters/{enc}/nutrition", perms=MEAL).json()
    assert [(o["id"], o["status"]) for o in view["diet_orders"]] == [
        (b["id"], "active"),
        (a["id"], "stopped"),
    ]
    stop = f"/api/v1/nutrition/diet-orders/{b['id']}/stop"
    assert call(client, "POST", stop, perms=MEAL).status_code == 403
    assert call(client, "POST", stop, perms=DIET).json()["status"] == "stopped"
    assert call(client, "POST", stop, perms=DIET).json()["error"]["code"] == "DIET_ORDER_NOT_ACTIVE"
    details = conn.execute(
        text("SELECT details FROM audit_events WHERE action LIKE 'nutrition.diet%'")
    ).scalars()
    assert all(d == {} for d in details)


def test_meal_plan_and_distribution(client: TestClient, conn: Connection, staff_id: str) -> None:
    enc = new_encounter(client)
    order = call(
        client,
        "POST",
        "/api/v1/nutrition/diet-orders",
        {"encounter_id": enc, "diet_code": "tktp", "texture": "lunak"},
        perms=DIET,
    ).json()
    fast_enc = new_encounter(client)
    fast = call(
        client,
        "POST",
        "/api/v1/nutrition/diet-orders",
        {"encounter_id": fast_enc, "diet_code": "puasa"},
        perms=DIET,
    ).json()
    plan = call(client, "GET", "/api/v1/nutrition/meal-plan?meal_time=siang", perms=MEAL).json()
    rows = {r["encounter_id"]: r for r in plan["rows"]}
    assert rows[enc]["diet_code"] == "tktp" and rows[enc]["distribution_id"] is None
    assert len(rows[enc]["mrn"]) == 8
    portions = {(p["diet_code"], p["texture"]): p["portions"] for p in plan["portions"]}
    assert portions[("tktp", "lunak")] >= 1 and ("puasa", "biasa") not in portions
    assert (
        call(client, "GET", "/api/v1/nutrition/meal-plan?meal_time=siang", perms="rx.write")
    ).status_code == 403

    today = plan["service_date"]
    body = {"diet_order_id": order["id"], "service_date": today, "meal_time": "siang"}
    path = "/api/v1/nutrition/meal-distributions"
    assert call(client, "POST", path, {**body, "outcome": "diantar"}, perms=DIET).status_code == 403
    no_reason = {**body, "outcome": "tidak_diantar"}
    assert call(client, "POST", path, no_reason, perms=MEAL).status_code == 422
    future = {
        **body,
        "outcome": "diantar",
        "service_date": str(date.fromisoformat(today) + timedelta(days=1)),
    }
    assert (
        call(client, "POST", path, future, perms=MEAL).json()["error"]["code"] == "DATE_IN_FUTURE"
    )
    old = {**future, "service_date": str(date.fromisoformat(today) - timedelta(days=2))}
    assert call(client, "POST", path, old, perms=MEAL).json()["error"]["code"] == "DATE_TOO_OLD"
    yesterday = {**future, "service_date": str(date.fromisoformat(today) - timedelta(days=1))}
    r = call(client, "POST", path, yesterday, perms=MEAL)
    assert r.json()["error"]["code"] == "DIET_ORDER_NOT_IN_PLAN"

    m = call(client, "POST", path, {**body, "outcome": "diantar"}, perms=MEAL)
    assert m.status_code == 201, m.text
    dup = call(client, "POST", path, {**body, "outcome": "diantar"}, perms=MEAL)
    assert dup.json()["error"]["code"] == "MEAL_ALREADY_RECORDED"
    puasa = {"diet_order_id": fast["id"], "service_date": today, "meal_time": "siang"}
    r = call(client, "POST", path, {**puasa, "outcome": "diantar"}, perms=MEAL)
    assert r.json()["error"]["code"] == "DIET_PUASA"
    skip = call(
        client,
        "POST",
        path,
        {**puasa, "outcome": "tidak_diantar", "skip_reason": "puasa"},
        perms=MEAL,
    ).json()

    intake = f"{path}/{m.json()['id']}/intake"
    r = call(client, "POST", intake, {"intake": "sebagian"}, perms=MEAL)
    assert r.status_code == 200 and r.json()["intake"] == "sebagian"
    r = call(client, "POST", intake, {"intake": "habis"}, perms=MEAL)
    assert r.json()["error"]["code"] == "INTAKE_ALREADY_RECORDED"
    r = call(client, "POST", f"{path}/{skip['id']}/intake", {"intake": "habis"}, perms=MEAL)
    assert r.json()["error"]["code"] == "MEAL_NOT_DELIVERED"

    plan = call(client, "GET", "/api/v1/nutrition/meal-plan?meal_time=siang", perms=MEAL).json()
    row = next(r for r in plan["rows"] if r["encounter_id"] == enc)
    assert row["outcome"] == "diantar" and row["intake"] == "sebagian"
    # ganti diet di hari yang sama: menu menampilkan order terbaru saja
    call(
        client,
        "POST",
        "/api/v1/nutrition/diet-orders",
        {"encounter_id": enc, "diet_code": "biasa"},
        perms=DIET,
    )
    plan = call(client, "GET", "/api/v1/nutrition/meal-plan?meal_time=malam", perms=MEAL).json()
    assert [r["diet_code"] for r in plan["rows"] if r["encounter_id"] == enc] == ["biasa"]
    old_order = {**body, "meal_time": "malam", "outcome": "diantar"}
    r = call(client, "POST", path, old_order, perms=MEAL)
    assert r.json()["error"]["code"] == "DIET_ORDER_NOT_IN_PLAN"
    details = conn.execute(
        text(
            "SELECT details FROM audit_events "
            "WHERE action IN ('nutrition.meal', 'nutrition.intake')"
        )
    ).scalars()
    assert all(d == {} for d in details)
