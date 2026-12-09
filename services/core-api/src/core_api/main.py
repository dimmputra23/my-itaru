from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core_api import (
    api_management,
    backup,
    branches,
    clinical_notes,
    command_center,
    cppt,
    crm,
    cssd,
    dossiers,
    encounters,
    hr,
    hr_attendance,
    hr_duty,
    icu,
    masterdata_api,
    monitoring,
    nutrition,
    pathway,
    patient_portal,
    patients,
    pharmacy,
    pharmacy_rx,
    portal,
    procedures,
    rehab,
    safety,
    satusehat_api,
    surgery,
    telemedicine,
)
from core_api.config import Settings, get_settings
from core_api.db import ping
from core_api.errors import ApiError, api_error_handler

app = FastAPI(title="MYITARU Core API", version="0.1.0")
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(api_management.router)
app.include_router(patients.router)
app.include_router(encounters.router)
app.include_router(clinical_notes.router)
app.include_router(cppt.router)
app.include_router(procedures.router)
app.include_router(dossiers.router)
app.include_router(masterdata_api.router)
app.include_router(satusehat_api.router)
app.include_router(hr.router)
app.include_router(hr_duty.router)
app.include_router(hr_attendance.router)
app.include_router(pharmacy.router)
app.include_router(pharmacy_rx.router)
app.include_router(icu.router)
app.include_router(surgery.router)
app.include_router(nutrition.router)
app.include_router(cssd.router)
app.include_router(rehab.router)
app.include_router(telemedicine.router)
app.include_router(crm.router)
app.include_router(portal.router)
app.include_router(branches.router)
app.include_router(safety.router)
app.include_router(monitoring.router)
app.include_router(command_center.router)
app.include_router(backup.router)
app.include_router(pathway.router)
app.include_router(patient_portal.router)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Hanya lokasi field; nilai input (bisa NIK/nama) tidak pernah dipantulkan."""
    fields = sorted({".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors()})
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Data tidak valid.",
                "fields": fields,
            }
        },
    )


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

    # Access log uvicorn mencatat query string (mis. ?q= pencarian ICD) → melanggar zero-PHI.
    uvicorn.run("core_api.main:app", host="127.0.0.1", port=8000, access_log=False)
