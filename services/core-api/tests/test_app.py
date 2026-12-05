from fastapi.testclient import TestClient

from core_api.config import Settings, get_settings
from core_api.main import app


def client_with(**env: str) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, **env)
    return TestClient(app)


def test_health_unconfigured_db_is_503() -> None:
    res = client_with().get("/health")
    assert res.status_code == 503
    assert res.json() == {"status": "degraded", "checks": {"database": "unconfigured"}}


def test_health_ok_with_reachable_db() -> None:
    res = client_with(database_url="sqlite://").get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_health_unreachable_db_is_503_without_leaking_url() -> None:
    url = "postgresql+psycopg://u:rahasia-db@127.0.0.1:1/x"
    res = client_with(database_url=url).get("/health")
    assert res.status_code == 503
    assert res.json()["checks"]["database"] == "error"
    assert "rahasia-db" not in res.text


def test_integrations_unconfigured_by_default() -> None:
    body = client_with().get("/api/v1/integrations/status").json()
    assert body == {
        "satusehat": {"configured": False, "env": "staging"},
        "bpjs_vclaim": {"configured": False},
        "ai": {"configured": False},
    }


def test_integrations_status_never_leaks_secret() -> None:
    res = client_with(
        satusehat_client_id="id",
        satusehat_client_secret="rahasia-xyz",  # noqa: S106
        satusehat_org_id="org",
    ).get("/api/v1/integrations/status")
    assert res.json()["satusehat"]["configured"] is True
    assert "rahasia-xyz" not in res.text
