"""Verifikasi identitas dari security-edge (ADR-0013, pasien ADR-0040); cocok dengan gateway.rs."""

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
    scheme: str = "v1",
) -> str:
    """`scheme` memisahkan domain tanda tangan: staf `v1`, pasien `patient-v1` (ADR-0040)."""
    body_hash = hashlib.sha256(body).hexdigest()
    parts = (method, path_and_query, timestamp, user, session, permissions, body_hash)
    return "\n".join((scheme, *parts))


def sign(secret: bytes, canonical_text: str) -> str:
    mac = hmac.new(secret, canonical_text.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def _unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "Identitas permintaan tidak valid.")


async def _verified(
    request: Request, settings: Settings, names: tuple[str, str, str], scheme: str
) -> tuple[str, str, str]:
    """Cek tanda tangan gateway; kembalikan nilai tiga header identitas apa adanya."""
    secret = settings.internal_auth_secret.get_secret_value().encode()
    if len(secret) < MIN_SECRET_BYTES:
        raise unconfigured("INTERNAL_AUTH_SECRET")

    h = request.headers
    ident = [h.get(f"x-myitaru-{n}") for n in names]
    ts = h.get("x-myitaru-timestamp")
    signature = h.get("x-myitaru-signature")
    if any(v is None for v in ident) or ts is None or signature is None:
        raise _unauthenticated()
    if not ts.isdigit() or abs(time.time() - int(ts)) > MAX_SKEW_SECONDS:
        raise _unauthenticated()

    # Path mentah (masih ter-encode) agar sama persis dengan yang ditandatangani gateway.
    raw = request.scope.get("raw_path") or request.scope["path"].encode()
    query = request.scope.get("query_string", b"")
    path = raw.decode("latin-1") + (f"?{query.decode('latin-1')}" if query else "")
    a, b, c = (v or "" for v in ident)
    expected = sign(
        secret, canonical(request.method, path, ts, a, b, c, await request.body(), scheme)
    )
    if not hmac.compare_digest(expected, signature):
        raise _unauthenticated()
    return a, b, c


async def current_staff(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> StaffContext:
    user, session, permissions = await _verified(
        request, settings, ("user", "session", "permissions"), "v1"
    )
    try:
        user_id = uuid.UUID(user)
        session_id = uuid.UUID(session)
    except ValueError:
        raise _unauthenticated() from None
    perms = frozenset(p for p in permissions.split(",") if p)
    return StaffContext(user_id=user_id, session_id=session_id, permissions=perms)


@dataclass(frozen=True)
class PatientContext:
    """Pasien portal (sesi `patient_sessions` di security-edge, ADR-0036/0040)."""

    account_id: uuid.UUID
    session_id: uuid.UUID
    patient_id: uuid.UUID


async def current_patient(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> PatientContext:
    account, session, patient = await _verified(
        request, settings, ("patient-account", "session", "patient"), "patient-v1"
    )
    try:
        return PatientContext(
            account_id=uuid.UUID(account),
            session_id=uuid.UUID(session),
            patient_id=uuid.UUID(patient),
        )
    except ValueError:
        raise _unauthenticated() from None


Staff = Annotated[StaffContext, Depends(current_staff)]
Patient = Annotated[PatientContext, Depends(current_patient)]
