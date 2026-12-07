"""Domain 16 System Monitoring (ADR-0029): kesehatan layanan, hardware bridge, laju error."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from test_patients_api import DB_URL, call

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

M = "admin.settings.manage"
CC = "command_center.read"
H = "/api/v1/monitoring/health-metrics"
B = "/api/v1/monitoring/hardware-bridges"
E = "/api/v1/monitoring/error-rates"
OV = "/api/v1/monitoring/overview"


def _code(r) -> str:  # noqa: ANN001
    return r.json()["error"]["code"]


def test_health_metrics_probe_and_overview(client: TestClient, staff_id: str) -> None:
    assert call(client, "GET", OV, perms="patient.read").status_code == 403
    body = {"service": "wa-gateway", "status": "down", "detail_code": "UPSTREAM_TIMEOUT"}
    assert call(client, "POST", H, body, perms=CC).status_code == 403
    assert call(client, "POST", H, body, perms=M).status_code == 201
    # Keterangan wajib kode; teks bebas (bisa memuat nama/No. RM) ditolak.
    free = {**body, "detail_code": "gagal kirim ke Budi RM 001234"}
    assert _code(call(client, "POST", H, free, perms=M)) == "VALIDATION_ERROR"
    later = {"service": "wa-gateway", "status": "up", "latency_ms": 42}
    assert call(client, "POST", H, later, perms=M).status_code == 201

    probe = call(client, "POST", f"{H}/probe", perms=M)
    assert probe.status_code == 201, probe.text
    assert {p["service"]: p["status"] for p in probe.json()} == {"postgres": "up", "core-api": "up"}

    ov = call(client, "GET", OV, perms=CC)
    assert ov.status_code == 200, ov.text
    latest = {s["service"]: s for s in ov.json()["services"]}
    assert {"wa-gateway", "postgres", "core-api"} <= latest.keys()
    assert ov.json()["stale_after_minutes"] == 5
    hist = call(client, "GET", f"{H}?service=wa-gateway&limit=10", perms=CC).json()
    assert len(hist) >= 2 and all(h["service"] == "wa-gateway" for h in hist)


def test_hardware_bridge_heartbeat_and_stale(
    client: TestClient, conn: Connection, staff_id: str
) -> None:
    hb = {"kind": "printer_thermal", "location": "Loket Farmasi", "status": "online"}
    assert call(client, "PUT", f"{B}/PRN-UJI-1", hb, perms=CC).status_code == 403
    r = call(client, "PUT", f"{B}/PRN-UJI-1", hb, perms=M)
    assert r.status_code == 200 and r.json()["is_stale"] is False, r.text
    assert call(client, "PUT", f"{B}/prn-bad", hb, perms=M).status_code == 422
    bad = {**hb, "error_code": "PAPER_OUT"}
    assert _code(call(client, "PUT", f"{B}/PRN-UJI-1", bad, perms=M)) == (
        "BRIDGE_ERROR_CODE_NOT_ERROR"
    )
    err = call(client, "PUT", f"{B}/PRN-UJI-1", {**bad, "status": "error"}, perms=M).json()
    assert err["status"] == "error" and err["error_code"] == "PAPER_OUT"

    conn.execute(
        text(
            "UPDATE hardware_bridge_status SET last_seen_at = now() - interval '10 minutes' "
            "WHERE device_code = 'PRN-UJI-1'"
        )
    )
    listed = {b["device_code"]: b for b in call(client, "GET", B, perms=CC).json()}
    assert listed["PRN-UJI-1"]["is_stale"] is True
    # Heartbeat berikut menyegarkan last_seen_at.
    call(client, "PUT", f"{B}/PRN-UJI-1", hb, perms=M)
    listed = {b["device_code"]: b for b in call(client, "GET", B, perms=CC).json()}
    assert listed["PRN-UJI-1"]["is_stale"] is False
    assert listed["PRN-UJI-1"]["error_code"] is None


def test_error_rate_upsert_and_validation(client: TestClient, staff_id: str) -> None:
    w = (datetime.now(UTC) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    body = {
        "service": "security-edge",
        "window_start": w,
        "window_minutes": 5,
        "request_count": 200,
        "error_count": 10,
        "top_error_code": "UPSTREAM_503",
    }
    assert call(client, "PUT", E, body, perms=CC).status_code == 403
    r = call(client, "PUT", E, body, perms=M)
    assert r.status_code == 200 and r.json()["error_rate"] == 0.05, r.text
    again = call(client, "PUT", E, {**body, "error_count": 20}, perms=M).json()
    assert again["error_rate"] == 0.1
    rows = call(client, "GET", f"{E}?service=security-edge&hours=2", perms=CC).json()
    assert [x["error_count"] for x in rows if x["window_start"] == again["window_start"]] == [20]

    over = {**body, "error_count": 201}
    assert _code(call(client, "PUT", E, over, perms=M)) == "ERROR_RATE_INVALID"
    future = {**body, "window_start": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    assert _code(call(client, "PUT", E, future, perms=M)) == "ERROR_RATE_FUTURE_WINDOW"
    naive = {**body, "window_start": "2026-01-01T00:00:00"}
    assert _code(call(client, "PUT", E, naive, perms=M)) == "VALIDATION_ERROR"
    zero = call(
        client,
        "PUT",
        E,
        {
            **body,
            "service": "web-core",
            "request_count": 0,
            "error_count": 0,
            "top_error_code": None,
        },
        perms=M,
    )
    assert zero.json()["error_rate"] == 0


def test_db_rejects_free_text(conn: Connection, staff_id: str) -> None:
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO service_health_metrics (service, status, detail_code, recorded_by) "
                "VALUES ('core-api', 'down', 'pasien Budi', :by)"
            ),
            {"by": staff_id},
        )
    with pytest.raises(DBAPIError), conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO hardware_bridge_status (device_code, kind, location, status, "
                "error_code, reported_by) VALUES ('X-1', 'lainnya', 'L', 'online', 'E1', :by)"
            ),
            {"by": staff_id},
        )
