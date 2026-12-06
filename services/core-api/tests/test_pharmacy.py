"""Domain 05 Farmasi (ADR-0018): katalog, stok batch, kartu stok, e-resep, defecta."""

import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_hr import as_user, new_staff
from test_patients_api import DB_URL, NEW, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

STOCK = "pharmacy.stock.manage"
NARC = "pharmacy.narcotic.dispense"
REVIEW = "pharmacy.rx.review"
LABEL = "pharmacy.label.print"
DEFECTA = "pharmacy.defecta.manage"
APT = f"{REVIEW},{LABEL},{STOCK}"
DOC = "rx.write,patient.read"
TODAY = date.today()


def item(client: TestClient, **kw) -> dict:  # noqa: ANN003
    body = {"code": f"OB{uuid.uuid4().hex[:8]}", "name": "Parasetamol 500", "uom": "tablet", **kw}
    r = call(client, "POST", "/api/v1/pharmacy/items", body, perms=STOCK)
    assert r.status_code == 201, r.text
    return r.json()


def receive(
    client: TestClient, item_id: str, qty: int, days: int, loc: str = "depo_ralan", **kw
) -> dict:  # noqa: ANN003
    body = {
        "item_id": item_id,
        "location": loc,
        "batch_no": f"B{days}",
        "expires_on": (TODAY + timedelta(days=days)).isoformat(),
        "quantity": qty,
        **kw,
    }
    r = call(client, "POST", "/api/v1/pharmacy/stock/receive", body, perms=f"{STOCK},{NARC}")
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def encounter(client: TestClient, staff_id: str) -> str:
    pid = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").json()["id"]
    body = {"patient_id": pid, "encounter_class": "EMER", "payer_type": "umum"}
    return call(client, "POST", "/api/v1/encounters", body, perms="patient.register").json()["id"]


def test_catalog_rules(client: TestClient, staff_id: str) -> None:
    it = item(client, kfa_code="93000001", is_fornas=True, min_stock=10, max_stock=50)
    assert it["is_fornas"] and it["controlled_class"] == "none"
    dup = call(
        client,
        "POST",
        "/api/v1/pharmacy/items",
        {"code": it["code"], "name": "X", "uom": "tab"},
        perms=STOCK,
    )
    assert dup.status_code == 409
    bad = {
        "code": "ALK1",
        "name": "Spuit",
        "uom": "pcs",
        "kind": "alkes",
        "controlled_class": "narkotika",
    }
    assert call(client, "POST", "/api/v1/pharmacy/items", bad, perms=STOCK).status_code == 422
    levels = {"code": "LV1", "name": "X", "uom": "tab", "min_stock": 5, "max_stock": 1}
    assert call(client, "POST", "/api/v1/pharmacy/items", levels, perms=STOCK).status_code == 422
    path = f"/api/v1/pharmacy/items/{it['id']}"
    assert call(client, "PATCH", path, {}, perms=STOCK).status_code == 422
    assert call(client, "PATCH", path, {"name": None}, perms=STOCK).status_code == 422
    assert call(client, "PATCH", path, {"is_active": False}, perms=REVIEW).status_code == 403
    r = call(client, "PATCH", path, {"is_active": False}, perms=STOCK)
    assert r.status_code == 200 and r.json()["is_active"] is False

    q = f"/api/v1/pharmacy/items?q={it['code']}"
    assert call(client, "GET", q, perms=DOC).json()["items"] == []
    assert call(client, "GET", q + "&include_inactive=true", perms=DOC).status_code == 403
    assert len(call(client, "GET", q + "&include_inactive=true", perms=STOCK).json()["items"]) == 1
    assert call(client, "GET", q, perms="patient.read").status_code == 403


def test_stock_receive_transfer_adjust_and_ledger(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    it = item(client)
    expired = {
        "item_id": it["id"],
        "location": "gudang_utama",
        "batch_no": "X1",
        "expires_on": TODAY.isoformat(),
        "quantity": 5,
    }
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/receive", expired, perms=STOCK).json()[
            "error"
        ]["code"]
        == "BATCH_EXPIRED"
    )
    rec = receive(client, it["id"], 100, 200, loc="gudang_utama")
    again = receive(client, it["id"], 20, 200, loc="gudang_utama")
    assert again == {"batch_id": rec["batch_id"], "balance": 120}

    t = {"batch_id": rec["batch_id"], "to_location": "depo_ralan", "quantity": 30}
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/transfer", t, perms=REVIEW).status_code == 403
    )
    r = call(client, "POST", "/api/v1/pharmacy/stock/transfer", t, perms=STOCK)
    assert r.status_code == 200 and r.json()["balance"] == 30
    same = {**t, "to_location": "gudang_utama"}
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/transfer", same, perms=STOCK).status_code
        == 409
    )

    adj = {"batch_id": rec["batch_id"], "quantity_delta": -1000, "reason": "Rusak saat opname"}
    r = call(client, "POST", "/api/v1/pharmacy/stock/adjust", adj, perms=STOCK)
    assert r.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    r = call(
        client, "POST", "/api/v1/pharmacy/stock/adjust", {**adj, "quantity_delta": -5}, perms=STOCK
    )
    assert r.json()["balance"] == 85

    stock = call(client, "GET", f"/api/v1/pharmacy/stock?item_id={it['id']}", perms=REVIEW).json()[
        "items"
    ]
    assert sorted((s["location"], s["qty_on_hand"]) for s in stock) == [
        ("depo_ralan", 30),
        ("gudang_utama", 85),
    ]
    cards = call(
        client,
        "GET",
        f"/api/v1/pharmacy/stock-cards?item_id={it['id']}&location=gudang_utama",
        perms=STOCK,
    ).json()["items"]
    assert [c["movement"] for c in cards][::-1] == ["receive", "receive", "transfer_out", "adjust"]
    assert [c["balance_after"] for c in cards][::-1] == [100, 120, 90, 85]
    month = TODAY.strftime("%Y-%m")
    monthly = call(
        client, "GET", f"/api/v1/pharmacy/stock-cards?item_id={it['id']}&month={month}", perms=STOCK
    ).json()["items"]
    assert len(monthly) == 5

    expiring = call(client, "GET", "/api/v1/pharmacy/stock/expiring?days=365", perms=STOCK).json()[
        "items"
    ]
    assert {e["batch_no"] for e in expiring if e["item_id"] == it["id"]} == {"B200"}

    # Kartu stok append-only; alasan penyesuaian tidak masuk audit.
    with pytest.raises(DBAPIError, match="append-only"), conn.begin_nested():
        conn.execute(
            text("UPDATE stock_cards SET qty_delta = 1 WHERE item_id = :i"), {"i": it["id"]}
        )
    with pytest.raises(DBAPIError, match="append-only"), conn.begin_nested():
        conn.execute(text("DELETE FROM stock_cards WHERE item_id = :i"), {"i": it["id"]})
    details = (
        conn.execute(
            text(
                "SELECT details::text FROM audit_events WHERE action = 'pharmacy.stock.adjust' AND resource_id = :b"  # noqa: E501
            ),
            {"b": rec["batch_id"]},
        )
        .scalars()
        .all()
    )
    assert details and all("opname" not in d for d in details)


def test_controlled_items_need_narcotic_permission_and_report(
    client: TestClient, staff_id: str
) -> None:
    narc = item(client, name="Morfin 10 mg", controlled_class="narkotika")
    rec = receive(client, narc["id"], 10, 100, loc="gudang_utama")
    adj = {"batch_id": rec["batch_id"], "quantity_delta": -1, "reason": "Pecah"}
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/adjust", adj, perms=STOCK).status_code == 403
    )
    assert (
        call(
            client, "POST", "/api/v1/pharmacy/stock/adjust", adj, perms=f"{STOCK},{NARC}"
        ).status_code
        == 200
    )
    t = {"batch_id": rec["batch_id"], "to_location": "depo_ranap", "quantity": 4}
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/transfer", t, perms=STOCK).status_code == 403
    )

    month = TODAY.strftime("%Y-%m")
    assert (
        call(
            client, "GET", f"/api/v1/pharmacy/reports/controlled?month={month}", perms=REVIEW
        ).status_code
        == 403
    )
    rows = call(
        client,
        "GET",
        f"/api/v1/pharmacy/reports/controlled?month={month}&location=gudang_utama",
        perms=NARC,
    ).json()["items"]
    row = next(r for r in rows if r["item_id"] == narc["id"])
    assert (row["opening"], row["received"], row["issued"], row["closing"]) == (0, 10, 1, 9)


def test_prescription_flow_safety_fefo_double_verification(
    client: TestClient, conn: Connection, staff_id: str, encounter: str
) -> None:
    para = item(client)
    lasa = item(client, name="Metformin 500", is_lasa=True)
    receive(client, para["id"], 5, 30)  # kedaluwarsa paling dekat → dipakai dulu
    receive(client, para["id"], 50, 300)
    receive(client, lasa["id"], 20, 300)
    a, b = new_staff(conn), new_staff(conn)

    check = call(
        client,
        "POST",
        "/api/v1/pharmacy/safety-check",
        {"item_ids": [para["id"], lasa["id"]]},
        perms=DOC,
    )
    assert [(w["item_id"], w["kind"]) for w in check.json()["warnings"]] == [(lasa["id"], "lasa")]

    rx_path = f"/api/v1/encounters/{encounter}/prescriptions"
    items = [
        {
            "item_id": para["id"],
            "quantity": 8,
            "signa": "3 x 1 tablet",
            "instructions": "Sesudah makan",
        },
        {"item_id": lasa["id"], "quantity": 10, "signa": "2 x 1 tablet"},
    ]
    assert call(client, "POST", rx_path, {"items": items}, perms="patient.read").status_code == 403
    r = call(client, "POST", rx_path, {"items": items}, perms=DOC)
    assert r.json()["error"]["code"] == "SAFETY_CHECK_REQUIRED"
    assert (
        call(client, "POST", rx_path, {"items": [items[0], items[0]]}, perms=DOC).status_code == 422
    )
    r = call(client, "POST", rx_path, {"items": items, "safety_acknowledged": True}, perms=DOC)
    assert r.status_code == 201, r.text
    rx = r.json()
    assert rx["setting"] == "ralan" and rx["status"] == "submitted" and rx["safety_acknowledged"]

    queue = call(
        client, "GET", "/api/v1/pharmacy/prescriptions?status=submitted", perms=REVIEW
    ).json()["items"]
    row = next(q for q in queue if q["id"] == rx["id"])
    assert row["high_risk"] and row["item_count"] == 2 and row["mrn"]

    base = f"/api/v1/pharmacy/prescriptions/{rx['id']}"
    assert (
        as_user(
            client, a, "POST", base + "/dispense", {"location": "depo_ralan"}, perms=APT
        ).json()["error"]["code"]
        == "RX_STATE"
    )
    assert (
        as_user(client, a, "POST", base + "/review", {"approve": False}, perms=APT).status_code
        == 422
    )
    r = as_user(
        client, a, "POST", base + "/review", {"approve": True, "note": "Dosis sesuai"}, perms=APT
    )
    assert r.json()["status"] == "reviewed"
    assert call(client, "POST", base + "/cancel", perms=DOC).json()["error"]["code"] == "RX_STATE"
    r = as_user(client, a, "POST", base + "/dispense", {"location": "depo_ralan"}, perms=APT)
    assert r.json()["error"]["code"] == "DOUBLE_VERIFICATION_REQUIRED"
    assert as_user(client, b, "POST", base + "/labels", perms=LABEL).status_code == 405

    r = as_user(client, b, "POST", base + "/dispense", {"location": "depo_ralan"}, perms=APT)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "dispensed"
    assert all(i["dispensed_qty"] == i["quantity"] for i in r.json()["items"])

    batches = {
        s["batch_no"]: s["qty_on_hand"]
        for s in call(
            client,
            "GET",
            f"/api/v1/pharmacy/stock?item_id={para['id']}&include_empty=true",
            perms=REVIEW,
        ).json()["items"]
    }
    assert batches == {"B30": 0, "B300": 47}
    verifiers = dict(
        conn.execute(
            text(
                "SELECT i.code, c.verified_by::text FROM stock_cards c JOIN items_catalog i ON i.id = c.item_id "  # noqa: E501
                "JOIN prescription_items pi ON pi.id = c.prescription_item_id WHERE pi.prescription_id = :rx"  # noqa: E501
            ),
            {"rx": rx["id"]},
        ).all()
    )
    assert verifiers == {para["code"]: None, lasa["code"]: a}

    sheet = as_user(client, b, "GET", base + "/labels", perms=LABEL).json()
    assert sheet["mrn"] and len(sheet["labels"]) == 2
    met = next(lb for lb in sheet["labels"] if lb["item_name"] == "Metformin 500")
    assert met["warnings"] == ["LASA"] and met["batches"][0]["quantity"] == 10
    par = next(lb for lb in sheet["labels"] if lb["item_name"] == "Parasetamol 500")
    assert [x["quantity"] for x in par["batches"]] == [5, 3]

    audit_text = " ".join(
        conn.execute(
            text("SELECT details::text FROM audit_events WHERE resource_id = :rx"), {"rx": rx["id"]}
        ).scalars()
    )
    assert (
        "tablet" not in audit_text
        and "Dosis" not in audit_text
        and NEW["full_name"] not in audit_text
    )


def test_prescription_insufficient_stock_cancel_and_controlled(
    client: TestClient, conn: Connection, staff_id: str, encounter: str
) -> None:
    narc = item(client, name="Kodein 10 mg", controlled_class="narkotika")
    receive(client, narc["id"], 3, 100)
    a, b = new_staff(conn), new_staff(conn)
    rx_path = f"/api/v1/encounters/{encounter}/prescriptions"
    body = {
        "items": [{"item_id": narc["id"], "quantity": 5, "signa": "1 x 1"}],
        "safety_acknowledged": True,
    }

    cancel = call(client, "POST", rx_path, body, perms=DOC).json()
    path = f"/api/v1/pharmacy/prescriptions/{cancel['id']}/cancel"
    assert as_user(client, a, "POST", path, perms=DOC).json()["error"]["code"] == "NOT_PRESCRIBER"
    assert call(client, "POST", path, perms=DOC).json()["status"] == "cancelled"

    rx = call(client, "POST", rx_path, body, perms=DOC).json()
    base = f"/api/v1/pharmacy/prescriptions/{rx['id']}"
    assert (
        call(client, "POST", base + "/review", {"approve": True}, perms=REVIEW).json()["error"][
            "code"
        ]
        == "SELF_REVIEW"
    )
    as_user(client, a, "POST", base + "/review", {"approve": True}, perms=REVIEW)
    assert (
        as_user(
            client, b, "POST", base + "/dispense", {"location": "depo_ralan"}, perms=REVIEW
        ).status_code
        == 403
    )
    r = as_user(
        client, b, "POST", base + "/dispense", {"location": "depo_ralan"}, perms=f"{REVIEW},{NARC}"
    )
    assert r.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert call(client, "GET", base, perms=DOC).json()["status"] == "reviewed"

    listed = call(client, "GET", rx_path, perms="patient.read").json()["items"]
    assert {p["status"] for p in listed} == {"cancelled", "reviewed"}

    off = item(client, name="Obat Nonaktif")
    call(client, "PATCH", f"/api/v1/pharmacy/items/{off['id']}", {"is_active": False}, perms=STOCK)
    r = call(
        client,
        "POST",
        rx_path,
        {
            "items": [{"item_id": off["id"], "quantity": 1, "signa": "1 x 1"}],
            "safety_acknowledged": True,
        },
        perms=DOC,
    )
    assert r.json()["error"]["code"] == "ITEM_INACTIVE"
    r = call(
        client,
        "POST",
        rx_path,
        {"items": [{"item_id": str(uuid.uuid4()), "quantity": 1, "signa": "1 x 1"}]},
        perms=DOC,
    )
    assert r.status_code == 404


def test_defecta_flow(client: TestClient, staff_id: str) -> None:
    it = item(client, min_stock=20, max_stock=100)
    receive(client, it["id"], 5, 100, loc="depo_ranap")
    receive(client, it["id"], 50, 100, loc="gudang_utama")

    sugg = call(
        client, "GET", "/api/v1/pharmacy/defecta/suggestions?location=depo_ranap", perms=DEFECTA
    ).json()["items"]
    row = next(s for s in sugg if s["item_id"] == it["id"])
    assert (row["on_hand"], row["suggested"], row["open_order_id"]) == (5, 95, None)
    gudang = call(
        client, "GET", "/api/v1/pharmacy/defecta/suggestions?location=gudang_utama", perms=DEFECTA
    ).json()["items"]
    assert all(s["item_id"] != it["id"] for s in gudang)

    body = {"item_id": it["id"], "location": "depo_ranap"}
    assert call(client, "POST", "/api/v1/pharmacy/defecta", body, perms=STOCK).status_code == 403
    d = call(client, "POST", "/api/v1/pharmacy/defecta", body, perms=DEFECTA).json()
    assert d["qty_suggested"] == 95 and d["status"] == "draft"
    assert (
        call(client, "POST", "/api/v1/pharmacy/defecta", body, perms=DEFECTA).json()["error"][
            "code"
        ]
        == "DEFECTA_OPEN_EXISTS"
    )

    # Penerimaan sebelum dipesan ditolak; setelah dipesan, defecta jadi received.
    early = {"defecta_order_id": d["id"]}
    r = call(
        client,
        "POST",
        "/api/v1/pharmacy/stock/receive",
        {
            "item_id": it["id"],
            "location": "depo_ranap",
            "batch_no": "D1",
            "expires_on": (TODAY + timedelta(days=90)).isoformat(),
            "quantity": 90,
            **early,
        },
        perms=STOCK,
    )
    assert r.json()["error"]["code"] == "DEFECTA_NOT_ORDERED"
    o = call(
        client,
        "POST",
        f"/api/v1/pharmacy/defecta/{d['id']}/order",
        {"qty_ordered": 90},
        perms=DEFECTA,
    ).json()
    assert o["status"] == "ordered" and o["qty_ordered"] == 90
    wrong = {
        "item_id": it["id"],
        "location": "gudang_utama",
        "batch_no": "D1",
        "expires_on": (TODAY + timedelta(days=90)).isoformat(),
        "quantity": 90,
        **early,
    }
    assert (
        call(client, "POST", "/api/v1/pharmacy/stock/receive", wrong, perms=STOCK).json()["error"][
            "code"
        ]
        == "DEFECTA_MISMATCH"
    )
    receive(client, it["id"], 90, 90, loc="depo_ranap", **early)
    listed = call(client, "GET", "/api/v1/pharmacy/defecta?status=received", perms=STOCK).json()[
        "items"
    ]
    assert any(x["id"] == d["id"] and x["received_at"] for x in listed)
    assert (
        call(client, "POST", f"/api/v1/pharmacy/defecta/{d['id']}/cancel", perms=DEFECTA).json()[
            "error"
        ]["code"]
        == "DEFECTA_STATE"
    )


def test_db_constraints(conn: Connection, staff_id: str) -> None:
    iid = conn.execute(
        text(
            "INSERT INTO items_catalog (code, name, uom, kind) VALUES ('CK1', 'X', 'tab', 'obat') RETURNING id"  # noqa: E501
        )
    ).scalar_one()
    bid = conn.execute(
        text(
            "INSERT INTO item_batches (item_id, location, batch_no, expires_on) VALUES (:i, 'depo', 'B', '2099-01-01') RETURNING id"  # noqa: E501
        ),
        {"i": iid},
    ).scalar_one()
    bad = [
        "UPDATE item_batches SET qty_on_hand = -1 WHERE id = :b",
        "UPDATE item_batches SET location = 'Depo Besar' WHERE id = :b",
        "INSERT INTO stock_cards (batch_id, item_id, location, movement, qty_delta, balance_after, performed_by) "  # noqa: E501
        "VALUES (:b, :i, 'depo', 'receive', -1, 0, :s)",
        "INSERT INTO stock_cards (batch_id, item_id, location, movement, qty_delta, balance_after, performed_by) "  # noqa: E501
        "VALUES (:b, :i, 'depo', 'dispense', -1, 0, :s)",
        "INSERT INTO stock_cards (batch_id, item_id, location, movement, qty_delta, balance_after, performed_by, verified_by) "  # noqa: E501
        "VALUES (:b, :i, 'depo', 'adjust', 1, 1, :s, :s)",
        "INSERT INTO defecta_orders (item_id, location, qty_suggested, created_by, status) VALUES (:i, 'depo', 1, :s, 'ordered')",  # noqa: E501
    ]
    for sql in bad:
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text(sql), {"b": bid, "i": iid, "s": staff_id})
