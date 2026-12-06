"""Verifikasi identitas dari security-edge (ADR-0013). Harus cocok dengan gateway.rs."""

import base64
import hashlib
import hmac
import time
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from core_api.config import Settings, get_settings
from core_api.errors import ApiError, unconfigured

MAX_SKEW_SECONDS = 30
MIN_SECRET_BYTES = 32


@dataclass(frozen=True)
class StaffContext:
    user_id: uuid.UUID
    session_id: uuid.UUID
    permissions: frozenset[str]

    def require_any(self, *permissions: str) -> None:
        if not self.permissions.intersection(permissions):
            raise ApiError(403, "FORBIDDEN", "Anda tidak memiliki izin untuk aksi ini.")


def canonical(
    method: str,
    path_and_query: str,
    timestamp: str,
    user: str,
    session: str,
    permissions: str,
    body: bytes,
) -> str:
    body_hash = hashlib.sha256(body).hexdigest()
    parts = (method, path_and_query, timestamp, user, session, permissions, body_hash)
    return "\n".join(("v1", *parts))


def sign(secret: bytes, canonical_text: str) -> str:
    mac = hmac.new(secret, canonical_text.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def _unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "Identitas permintaan tidak valid.")


async def current_staff(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> StaffContext:
    secret = settings.internal_auth_secret.get_secret_value().encode()
    if len(secret) < MIN_SECRET_BYTES:
        raise unconfigured("INTERNAL_AUTH_SECRET")

    h = request.headers
    names = ("user", "session", "permissions", "timestamp", "signature")
    values = {n: h.get(f"x-myitaru-{n}") for n in names}
    if any(v is None for v in values.values()):
        raise _unauthenticated()
    ts = values["timestamp"] or ""
    if not ts.isdigit() or abs(time.time() - int(ts)) > MAX_SKEW_SECONDS:
        raise _unauthenticated()

    # Path mentah (masih ter-encode) agar sama persis dengan yang ditandatangani gateway.
    raw = request.scope.get("raw_path") or request.scope["path"].encode()
    query = request.scope.get("query_string", b"")
    path = raw.decode("latin-1") + (f"?{query.decode('latin-1')}" if query else "")
    expected = sign(
        secret,
        canonical(
            request.method,
            path,
            ts,
            values["user"] or "",
            values["session"] or "",
            values["permissions"] or "",
            await request.body(),
        ),
    )
    if not hmac.compare_digest(expected, values["signature"] or ""):
        raise _unauthenticated()
    try:
        user_id = uuid.UUID(values["user"])
        session_id = uuid.UUID(values["session"])
    except ValueError:
        raise _unauthenticated() from None
    perms = frozenset(p for p in (values["permissions"] or "").split(",") if p)
    return StaffContext(user_id=user_id, session_id=session_id, permissions=perms)


Staff = Annotated[StaffContext, Depends(current_staff)]
