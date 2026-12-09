"""B4 (ADR-0041): interaksi per zat aktif (KFA) + cek dosis maksimum di Clinical Safety Check."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_icu import new_encounter
from test_patients_api import DB_URL, call
from test_pharmacy import DOC, item

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

RULES = "safety.rules.manage"
G = "/api/v1/safety/ingredients"
GX = "/api/v1/safety/ingredient-interactions"
CHECK = "/api/v1/pharmacy/safety-check"


def _map(client: TestClient, item_id: str, *ingredients: dict) -> list[dict]:
    r = call(
        client,
        "PUT",
        f"/api/v1/safety/items/{item_id}/ingredients",
        {"ingredients": list(ingredients)},
        perms=RULES,
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_ingredient_master_and_mapping(client: TestClient, staff_id: str) -> None:
    body = {"code": "91000101", "name": "Parasetamol", "max_per_day": 4000}
    assert call(client, "POST", G, body, perms=DOC).status_code == 403
    assert call(client, "POST", G, body, perms=RULES).json()["error"]["code"] == (
        "INGREDIENT_UNIT_REQUIRED"
    )
    order = {**body, "max_per_dose": 5000, "dose_unit": "mg"}
    assert call(client, "POST", G, order, perms=RULES).json()["error"]["code"] == (
        "INGREDIENT_LIMIT_ORDER"
    )
    r = call(client, "POST", G, {**body, "max_per_dose": 1000, "dose_unit": "mg"}, perms=RULES)
    assert r.status_code == 201 and r.json()["item_count"] == 0, r.text
    assert (
        call(client, "POST", G, {**body, "dose_unit": "mg"}, perms=RULES).json()["error"]["code"]
        == "INGREDIENT_DUPLICATE"
    )
    assert call(client, "POST", G, {**body, "code": "91-x"}, perms=RULES).status_code == 422
    # PATCH dicek terhadap nilai gabungan: menghapus satuan saat batas ada → 422
    p = call(client, "PATCH", f"{G}/91000101", {"dose_unit": None}, perms=RULES)
    assert p.json()["error"]["code"] == "INGREDIENT_UNIT_REQUIRED"
    p = call(client, "PATCH", f"{G}/91000101", {"max_per_dose": 500}, perms=RULES)
    assert p.json()["max_per_dose"] == 500
    assert call(client, "PATCH", f"{G}/nope", {"name": "x"}, perms=RULES).status_code == 404

    tab = item(client, name="Sanmol 500")
    alat = item(client, name="Kasa", kind="alkes")
    unknown = {"ingredient_code": "91999999"}
    r = call(
        client,
        "PUT",
        f"/api/v1/safety/items/{tab['id']}/ingredients",
        {"ingredients": [unknown]},
        perms=RULES,
    )
    assert r.json()["error"]["code"] == "INGREDIENT_NOT_FOUND"
    half = {"ingredient_code": "91000101", "amount": 500}
    r = call(
        client,
        "PUT",
        f"/api/v1/safety/items/{tab['id']}/ingredients",
        {"ingredients": [half]},
        perms=RULES,
    )
    assert r.status_code == 422
    r = call(
        client,
        "PUT",
        f"/api/v1/safety/items/{alat['id']}/ingredients",
        {"ingredients": []},
        perms=RULES,
    )
    assert r.json()["error"]["code"] == "SAFETY_ITEM_NOT_DRUG"
    mapped = _map(client, tab["id"], {**half, "unit": "mg"})
    assert mapped == [
        {
            "ingredient_code": "91000101",
            "ingredient_name": "Parasetamol",
            "amount": 500,
            "unit": "mg",
        }
    ]
    got = call(client, "GET", f"/api/v1/safety/items/{tab['id']}/ingredients", perms=DOC).json()
    assert got == mapped
    assert call(client, "GET", G, perms=DOC).json()[0]["item_count"] == 1
    assert _map(client, tab["id"]) == []


def test_ingredient_interaction_and_max_dose_in_safety_check(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    for code, name, extra in (
        ("91000201", "Warfarin", {}),
        ("91000202", "Asam asetilsalisilat", {}),
        ("91000203", "Parasetamol", {"max_per_dose": 1000, "max_per_day": 4000, "dose_unit": "mg"}),
    ):
        assert call(
            client, "POST", G, {"code": code, "name": name, **extra}, perms=RULES
        ).is_success
    warf = item(client, name="Simarc 2")
    asa_a = item(client, name="Aspilets 80")
    asa_b = item(client, name="Miniaspi 80")  # item lain, zat aktif sama
    pct_a = item(client, name="Sanmol 500")
    pct_b = item(client, name="Panadol 500")
    bare = item(client, name="Obat tanpa pemetaan")
    _map(client, warf["id"], {"ingredient_code": "91000201"})
    _map(client, asa_a["id"], {"ingredient_code": "91000202"})
    _map(client, asa_b["id"], {"ingredient_code": "91000202"})
    pct = {"ingredient_code": "91000203", "amount": 500, "unit": "mg"}
    _map(client, pct_a["id"], pct)
    _map(client, pct_b["id"], pct)

    ix = {"ingredient_a": "91000202", "ingredient_b": "91000201", "severity": "mayor"}
    ix["description"] = "Risiko perdarahan"
    assert call(client, "POST", GX, ix, perms=DOC).status_code == 403
    created = call(client, "POST", GX, ix, perms=RULES)
    assert created.status_code == 201, created.text
    assert created.json()["ingredient_a"] == "91000201"  # disimpan berurutan
    swap = {**ix, "ingredient_a": "91000201", "ingredient_b": "91000202"}
    assert call(client, "POST", GX, swap, perms=RULES).json()["error"]["code"] == (
        "INTERACTION_DUPLICATE"
    )
    same = {**ix, "ingredient_b": "91000202"}
    assert call(client, "POST", GX, same, perms=RULES).json()["error"]["code"] == (
        "INTERACTION_SAME_INGREDIENT"
    )
    assert len(call(client, "GET", f"{GX}?ingredient_code=91000202", perms=DOC).json()) == 1

    # interaksi terdeteksi untuk item mana pun yang mengandung zat tersebut
    for asa in (asa_a, asa_b):
        res = call(client, "POST", CHECK, {"item_ids": [warf["id"], asa["id"]]}, perms=DOC).json()
        assert {(w["item_id"], w["kind"]) for w in res["warnings"]} == {
            (warf["id"], "interaction"),
            (asa["id"], "interaction"),
        }
        assert "Warfarin" in res["warnings"][0]["detail"]
        # zat ada tapi tanpa batas dosis → ditandai belum ada data, bukan peringatan
        assert all("belum ada data" in u["detail"] for u in res["unchecked"])

    # dosis: per kali 3×500 = 1500 > 1000; per hari gabungan 2 item = (1×500×4)+(1×500×4) = 4000 ok
    ids = [pct_a["id"], pct_b["id"], bare["id"]]
    doses = [
        {"item_id": pct_a["id"], "dose_units": 1, "times_per_day": 4},
        {"item_id": pct_b["id"], "dose_units": 1, "times_per_day": 4},
    ]
    res = call(client, "POST", CHECK, {"item_ids": ids, "doses": doses}, perms=DOC).json()
    assert res["warnings"] == []
    assert [(u["item_id"], "dipetakan" in u["detail"]) for u in res["unchecked"]] == [
        (bare["id"], True)
    ]
    doses[1]["times_per_day"] = 5  # 2000 + 2500 = 4500 > 4000 → kedua item ditandai
    res = call(client, "POST", CHECK, {"item_ids": ids, "doses": doses}, perms=DOC).json()
    daily = [w for w in res["warnings"] if w["kind"] == "max_dose"]
    assert {w["item_id"] for w in daily} == {pct_a["id"], pct_b["id"]}
    assert "4500 mg/hari (gabungan item berzat sama)" in daily[0]["detail"]
    doses = [{"item_id": pct_a["id"], "dose_units": 3, "times_per_day": 1}]
    res = call(client, "POST", CHECK, {"item_ids": ids, "doses": doses}, perms=DOC).json()
    assert [w["detail"] for w in res["warnings"]] == [
        "Dosis Parasetamol 1500 mg per kali melebihi batas 1000 mg."
    ]
    assert any("Dosis terstruktur tidak diisi" in u["detail"] for u in res["unchecked"])

    # satuan kekuatan berbeda dari satuan batas → tidak dibandingkan, belum ada data
    _map(client, pct_b["id"], {**pct, "amount": 0.5, "unit": "g"})
    doses = [{"item_id": pct_b["id"], "dose_units": 10, "times_per_day": 4}]
    res = call(client, "POST", CHECK, {"item_ids": [pct_b["id"]], "doses": doses}, perms=DOC)
    assert res.json()["warnings"] == []
    assert "dalam mg belum ada data" in res.json()["unchecked"][0]["detail"]

    # resep: dosis terstruktur disimpan, peringatan dosis wajib konfirmasi
    enc = new_encounter(client, "EMER")
    path = f"/api/v1/encounters/{enc}/prescriptions"
    line = {"item_id": pct_a["id"], "quantity": 10, "signa": "3x1", "dose_units": 3}
    assert call(client, "POST", path, {"items": [line]}, perms=DOC).status_code == 422
    line["times_per_day"] = 3
    r = call(client, "POST", path, {"items": [line]}, perms=DOC)
    assert r.json()["error"]["code"] == "SAFETY_CHECK_REQUIRED"
    r = call(client, "POST", path, {"items": [line], "safety_acknowledged": True}, perms=DOC)
    assert r.status_code == 201, r.text
    saved = r.json()["items"][0]
    assert (saved["dose_units"], saved["times_per_day"]) == (3, 3)

    # nonaktifkan interaksi → peringatan hilang
    off = call(client, "PATCH", f"{GX}/{created.json()['id']}", {"is_active": False}, perms=RULES)
    assert off.json()["is_active"] is False
    res = call(client, "POST", CHECK, {"item_ids": [warf["id"], asa_a["id"]]}, perms=DOC).json()
    assert res["warnings"] == []

    def bad(sql: str) -> None:
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sql), {"by": staff_id})

    bad(
        "INSERT INTO ingredient_interactions (ingredient_a, ingredient_b, severity, description, "
        "created_by) VALUES ('91000203', '91000201', 'minor', 'x', :by)"
    )
    bad(
        "INSERT INTO active_ingredients (code, name, max_per_day, created_by) "
        "VALUES ('91000299', 'X', 10, :by)"
    )
    bad("UPDATE prescription_items SET times_per_day = NULL WHERE dose_units IS NOT NULL")
