"""Verifikasi identitas gateway (ADR-0013), tanpa DB."""

import time
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff, canonical, sign
from core_api.errors import ApiError, api_error_handler

SECRET = "rahasia-internal-uji-rahasia-internal-uji"  # noqa: S105 - nilai uji
USER, SESSION = str(uuid.uuid4()), str(uuid.uuid4())


def test_vector_matches_rust_gateway() -> None:
    c = canonical("POST", "/api/v1/x?a=1", "10", "u", "s", "a.b,c.d", b"")
    assert sign(b"k1", c) == "doQI-r3HUOZc6lr2YoW6EfRsq18wzMMbTvPIZD4j2kU"


def _client(secret: str = SECRET) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)

    @app.post("/api/v1/echo/{name}")
    def echo(name: str, staff: Staff) -> dict[str, object]:
        staff.require_any("patient.read")
        return {"user": str(staff.user_id), "perms": sorted(staff.permissions)}

    app.dependency_overrides[get_settings] = lambda: Settings(internal_auth_secret=secret)
    return TestClient(app)


def signed_headers(
    method: str,
    path: str,
    body: bytes,
    perms: str = "patient.read",
    ts: int | None = None,
    secret: str = SECRET,
) -> dict[str, str]:
    t = str(int(time.time()) if ts is None else ts)
    return {
        "x-myitaru-user": USER,
        "x-myitaru-session": SESSION,
        "x-myitaru-permissions": perms,
        "x-myitaru-timestamp": t,
        "x-myitaru-signature": sign(
            secret.encode(), canonical(method, path, t, USER, SESSION, perms, body)
        ),
    }


def test_valid_signature_accepted_with_encoded_path() -> None:
    path = "/api/v1/echo/a%20b?q=1"
    r = _client().post(path, content=b"{}", headers=signed_headers("POST", path, b"{}"))
    assert r.status_code == 200
    assert r.json() == {"user": USER, "perms": ["patient.read"]}


@pytest.mark.parametrize(
    "tamper",
    ["body", "path", "perms", "stale", "secret", "missing"],
)
def test_tampering_rejected(tamper: str) -> None:
    path, body = "/api/v1/echo/x", b'{"a":1}'
    h = signed_headers("POST", path, body)
    send_path, send_body = path, body
    if tamper == "body":
        send_body = b'{"a":2}'
    elif tamper == "path":
        send_path = "/api/v1/echo/y"
    elif tamper == "perms":
        h["x-myitaru-permissions"] = "patient.read,audit.read"
    elif tamper == "stale":
        h = signed_headers("POST", path, body, ts=int(time.time()) - 120)
    elif tamper == "secret":
        h = signed_headers("POST", path, body, secret="x" * 40)
    else:
        del h["x-myitaru-signature"]
    r = _client().post(send_path, content=send_body, headers=h)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_missing_permission_is_403() -> None:
    path = "/api/v1/echo/x"
    h = signed_headers("POST", path, b"", perms="vitals.write")
    assert _client().post(path, headers=h).status_code == 403


def test_short_secret_is_503() -> None:
    path = "/api/v1/echo/x"
    client = _client(secret="pendek")  # noqa: S106 - nilai uji
    r = client.post(path, headers=signed_headers("POST", path, b""))
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "NOT_CONFIGURED"
