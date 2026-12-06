"""Domain 07 Kamar Operasi (ADR-0020): paket, booking, status, BMHP FEFO, laporan operasi."""

import json
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_hr import new_staff
from test_patients_api import DB_URL, NEW, call
from test_pharmacy import item, receive

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

ORDER = "order.ok.create"
SCHED = "ok.schedule.manage"
PKG = "ok.package.manage"
DOC = f"{ORDER},patient.read"
ICD9 = "47.09"


def iso(dt: datetime) -> str:
    return dt.isoformat()


def now() -> datetime:
    return datetime.now(UTC)


@pytest.fixture
def encounter(client: TestClient, conn: Connection, staff_id: str) -> str:
    conn.execute(
        text(
            "INSERT INTO icd9cm_codes (code, display, source_version, is_active) "
            "VALUES (:c, 'Appendektomi lain', 'uji', true) ON CONFLICT (code) DO NOTHING"
        ),
        {"c": ICD9},
    )
    pid = call(client, "POST", "/api/v1/patients", NEW, perms="patient.register").json()["id"]
    body = {"patient_id": pid, "encounter_class": "IMP", "payer_type": "umum"}
    return call(client, "POST", "/api/v1/encounters", body, perms="patient.register").json()["id"]


def room() -> str:
    return f"ok_{uuid.uuid4().hex[:6]}"


def book(client: TestClient, enc: str, surgeon: str, start: datetime, **kw):  # noqa: ANN003, ANN201
    body = {
        "encounter_id": enc,
        "procedure_name": "Appendektomi",
        "room_code": "ok_1",
        "scheduled_start": iso(start),
        "duration_min": 60,
        "surgeon_id": surgeon,
        "anesthesia_type": "umum",
        **kw,
    }
    return call(client, "POST", "/api/v1/ok/bookings", body, perms=DOC)


def status(client: TestClient, bid: str, s: str, perms: str = SCHED, **kw):  # noqa: ANN003, ANN201
    return call(
        client, "POST", f"/api/v1/ok/bookings/{bid}/status", {"status": s, **kw}, perms=perms
    )


def dossier(conn: Connection, enc: str, staff: str, form: str, final: bool = True) -> str:
    return str(
        conn.execute(
            text(
                "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, "
                "data, author_id, finalized_at) VALUES (:e, :f, 1, CAST(:d AS jsonb), :a, "
                "CASE WHEN :final THEN now() END) RETURNING id"
            ),
            {"e": enc, "f": form, "d": json.dumps({}), "a": staff, "final": final},
        ).scalar_one()
    )


def test_packages_and_room_conflicts(client: TestClient, encounter: str, staff_id: str) -> None:
    gauze = item(client, name="Kasa steril", kind="bmhp", uom="pcs")
    narc = item(client, name="Fentanil", controlled_class="narkotika", uom="ampul")
    body = {
        "code": f"PK{uuid.uuid4().hex[:6]}",
        "name": "Appendektomi terbuka",
        "icd9_code": ICD9,
        "est_duration_min": 90,
        "default_items": [{"item_id": gauze["id"], "quantity": 10}],
    }
    assert call(client, "POST", "/api/v1/ok/packages", body, perms=SCHED).status_code == 403
    r = call(client, "POST", "/api/v1/ok/packages", body, perms=PKG)
    assert r.status_code == 201, r.text
    pkg = r.json()
    assert pkg["default_items"][0]["name"] == "Kasa steril"
    assert call(client, "POST", "/api/v1/ok/packages", body, perms=PKG).status_code == 409
    bad = {**body, "code": "PKX1", "default_items": [{"item_id": narc["id"], "quantity": 1}]}
    r = call(client, "POST", "/api/v1/ok/packages", bad, perms=PKG)
    assert r.json()["error"]["code"] == "CONTROLLED_VIA_RX"
    r = call(
        client,
        "POST",
        "/api/v1/ok/packages",
        {**body, "code": "PKX2", "icd9_code": "99.99"},
        perms=PKG,
    )
    assert r.json()["error"]["code"] == "ICD9_INVALID"
    path = f"/api/v1/ok/packages/{pkg['id']}"
    assert call(client, "PATCH", path, {}, perms=PKG).status_code == 422
    assert (
        call(client, "PATCH", path, {"est_duration_min": 120}, perms=PKG).json()["est_duration_min"]
        == 120
    )

    rm = room()
    tz = ZoneInfo("Asia/Jakarta")
    t0 = datetime.combine(datetime.now(tz).date() + timedelta(days=1), time(9), tz)
    r = book(
        client,
        encounter,
        staff_id,
        t0,
        room_code=rm,
        package_id=pkg["id"],
        procedure_name=None,
        duration_min=None,
    )
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["duration_min"] == 120 and first["procedure_name"] == "Appendektomi terbuka"
    clash = book(client, encounter, staff_id, t0 + timedelta(minutes=60), room_code=rm)
    assert clash.json()["error"]["code"] == "ROOM_CONFLICT"
    assert (
        book(client, encounter, staff_id, t0 + timedelta(minutes=120), room_code=rm).status_code
        == 201
    )
    assert book(client, encounter, staff_id, t0, room_code=room()).status_code == 201
    no_dur = book(client, encounter, staff_id, t0, room_code=room(), duration_min=None)
    assert no_dur.status_code == 422
    same = book(client, encounter, staff_id, t0, room_code=room(), anesthetist_id=staff_id)
    assert same.status_code == 422
    r = call(client, "POST", "/api/v1/ok/bookings", {}, perms="patient.read")
    assert r.status_code in (403, 422)

    bpath = f"/api/v1/ok/bookings/{first['id']}"
    later = {"scheduled_start": iso(t0 + timedelta(minutes=150))}
    assert (
        call(client, "PATCH", bpath, later, perms=SCHED).json()["error"]["code"] == "ROOM_CONFLICT"
    )
    cancel = status(client, first["id"], "cancelled", reason="Pasien belum puasa")
    assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"
    assert book(client, encounter, staff_id, t0, room_code=rm).status_code == 201
    assert call(client, "PATCH", bpath, later, perms=SCHED).status_code == 409
    assert status(client, first["id"], "cancelled").status_code == 422

    day = t0.date().isoformat()
    sched = call(client, "GET", f"/api/v1/ok/bookings?on={day}&room={rm}", perms="patient.read")
    assert len(sched.json()["items"]) == 3


def test_flow_consumables_report_completion(
    client: TestClient, conn: Connection, encounter: str, staff_id: str
) -> None:
    t0 = now() - timedelta(hours=3)
    bid = book(client, encounter, staff_id, t0, room_code=room()).json()["id"]
    gauze = item(client, name="Kasa steril", kind="bmhp", uom="pcs")
    narc = item(client, name="Fentanil", controlled_class="narkotika", uom="ampul")
    receive(client, gauze["id"], 3, 30, loc="depo_ok")
    receive(client, gauze["id"], 10, 60, loc="depo_ok")
    cpath = f"/api/v1/ok/bookings/{bid}/consumables"
    use = {"item_id": gauze["id"], "quantity": 5, "location": "depo_ok"}
    assert call(client, "POST", cpath, use, perms=SCHED).json()["error"]["code"] == "BOOKING_STATE"

    assert status(client, bid, "in_surgery").json()["error"]["code"] == "BOOKING_STATE"
    assert status(client, bid, "pre_op", at=iso(now() - timedelta(hours=2))).status_code == 200
    early = status(client, bid, "in_surgery", at=iso(now() - timedelta(hours=2, minutes=30)))
    assert early.json()["error"]["code"] == "TIME_ORDER"
    other = new_staff(conn)
    assert status(client, bid, "in_surgery", perms=ORDER).status_code == 200  # operator sendiri

    assert call(client, "POST", cpath, use, perms=ORDER).status_code == 403
    r = call(client, "POST", cpath, use, perms=SCHED)
    assert r.status_code == 201, r.text
    rows = r.json()["items"]
    assert [(x["batch_no"], x["quantity"]) for x in rows] == [("B30", 3), ("B60", 2)]
    cards = conn.execute(
        text("SELECT count(*) FROM stock_cards WHERE movement = 'surgery_use' AND item_id = :i"),
        {"i": gauze["id"]},
    ).scalar()
    assert cards == 2
    too_much = {**use, "quantity": 100}
    assert (
        call(client, "POST", cpath, too_much, perms=SCHED).json()["error"]["code"]
        == "INSUFFICIENT_STOCK"
    )
    narc_use = {"item_id": narc["id"], "quantity": 1, "location": "depo_ok"}
    assert (
        call(client, "POST", cpath, narc_use, perms=SCHED).json()["error"]["code"]
        == "CONTROLLED_VIA_RX"
    )
    ret = f"{cpath}/{rows[1]['id']}/return"
    assert (
        call(client, "POST", ret, {"quantity": 3}, perms=SCHED).json()["error"]["code"]
        == "RETURN_EXCEEDS_USE"
    )
    assert call(client, "POST", ret, {"quantity": 2}, perms=SCHED).status_code == 201
    assert call(client, "POST", ret, {"quantity": 1}, perms=SCHED).status_code == 409
    listed = call(client, "GET", cpath, perms="patient.read").json()["items"]
    assert [x["returned"] for x in listed if x["kind"] == "use"] == [0, 2]
    balance = conn.execute(
        text("SELECT qty_on_hand FROM item_batches WHERE item_id = :i AND batch_no = 'B60'"),
        {"i": gauze["id"]},
    ).scalar()
    assert balance == 10

    rpath = f"/api/v1/ok/bookings/{bid}/report"
    draft = dossier(conn, encounter, staff_id, "laporan_operasi", final=False)
    report = {
        "procedure_icd9": ICD9,
        "wound_class": "bersih_terkontaminasi",
        "blood_loss_ml": 150,
        "specimen_pa": True,
        "complications": "Tidak ada",
        "report_dossier_id": draft,
    }
    assert (
        call(client, "POST", rpath, report, perms=ORDER).json()["error"]["code"]
        == "REPORT_DOSSIER_INVALID"
    )
    final = dossier(conn, encounter, staff_id, "laporan_operasi")
    r = call(client, "POST", rpath, {**report, "report_dossier_id": final}, perms=ORDER)
    assert r.status_code == 201, r.text
    assert r.json()["procedure_display"] == "Appendektomi lain"
    assert (
        call(client, "POST", rpath, {**report, "report_dossier_id": final}, perms=ORDER).status_code
        == 409
    )
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text("UPDATE surgery_reports SET blood_loss_ml = 0 WHERE booking_id = :b"), {"b": bid}
        )

    assert status(client, bid, "completed").json()["error"]["code"] == "BOOKING_STATE"
    assert status(client, bid, "recovery").status_code == 200
    assert status(client, bid, "completed").json()["error"]["code"] == "CHECKLIST_REQUIRED"
    dossier(conn, encounter, staff_id, "surgical_safety_checklist")
    done = status(client, bid, "completed")
    assert done.status_code == 200 and done.json()["has_report"] is True
    assert call(client, "POST", cpath, use, perms=SCHED).json()["error"]["code"] == "BOOKING_STATE"

    # laporan hanya oleh operator booking
    bid2 = book(client, encounter, other, now() - timedelta(hours=1), room_code=room()).json()["id"]
    status(client, bid2, "pre_op")
    status(client, bid2, "in_surgery")
    final2 = dossier(conn, encounter, staff_id, "laporan_operasi")
    r = call(
        client,
        "POST",
        f"/api/v1/ok/bookings/{bid2}/report",
        {**report, "report_dossier_id": final2},
        perms=ORDER,
    )
    assert r.json()["error"]["code"] == "NOT_SURGEON"
    assert status(client, bid2, "recovery", perms=ORDER).status_code == 403

    details = conn.execute(
        text("SELECT details::text FROM audit_events WHERE action LIKE 'ok.%'")
    ).scalars()
    assert not any("Appendektomi" in d or "Tidak ada" in d for d in details)
