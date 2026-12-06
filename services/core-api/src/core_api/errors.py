"""Error API berbentuk sama dengan security-edge: {"error": {"code", "message"}}."""

from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


def unconfigured(what: str) -> ApiError:
    return ApiError(503, "NOT_CONFIGURED", f"{what} belum dikonfigurasi.")


async def api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ApiError):  # pragma: no cover - hanya didaftarkan untuk ApiError
        raise exc
    return JSONResponse(
        status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}}
    )
