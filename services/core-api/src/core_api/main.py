from typing import Annotated

from fastapi import Depends, FastAPI, Response

from core_api.config import Settings, get_settings
from core_api.db import ping

app = FastAPI(title="MYITARU Core API", version="0.1.0")

SettingsDep = Annotated[Settings, Depends(get_settings)]


@app.get("/health")
def health(settings: SettingsDep, response: Response) -> dict[str, object]:
    """Hanya cek nyata: ping DB. 503 bila DB belum dikonfigurasi atau tidak bisa dihubungi."""
    database = ping(settings.database_url)
    ok = database == "ok"
    if not ok:
        response.status_code = 503
    return {"status": "ok" if ok else "degraded", "checks": {"database": database}}


@app.get("/api/v1/integrations/status")
def integrations_status(settings: SettingsDep) -> dict[str, dict[str, object]]:
    """Hanya status konfigurasi; nilai kredensial tidak pernah dikembalikan."""
    return {
        "satusehat": {"configured": settings.satusehat_configured, "env": settings.satusehat_env},
        "bpjs_vclaim": {"configured": settings.bpjs_vclaim_configured},
        "ai": {"configured": settings.ai_configured},
    }


def run() -> None:
    import uvicorn

    uvicorn.run("core_api.main:app", host="127.0.0.1", port=8000)
