"""Domain 17 administration, webhook registry, and WhatsApp gateway queue (ADR-0030)."""

import hashlib
import ipaddress
import os
import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from core_api import audit
from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff, StaffContext
from core_api.errors import ApiError, unconfigured
from core_api.patients import Conn

router = APIRouter(tags=["api-management"])
MANAGE = "admin.api_keys.manage"
WA_PAIR = "admin.wa.pair"
LIST_LIMIT = 100
SettingsDep = Annotated[Settings, Depends(get_settings)]
WebhookEnvName = re.compile(r"^WEBHOOK_SECRET_[A-Z0-9_]{1,96}$")
EventName = re.compile(r"^[a-z][a-z0-9_.]{1,63}$")
SUPPORTED_WEBHOOK_EVENTS = frozenset(
    {"patient.created", "encounter.created", "encounter.status_changed"}
)
API_KEY_FORBIDDEN_PERMISSIONS = frozenset({"admin.api_keys.manage", "rbac.override.manage"})


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ApiKeyCreate(_Input):
    name: str = Field(min_length=1, max_length=128)
    permissions: list[str] = Field(min_length=1, max_length=50)
    expires_at: datetime | None = None

    @field_validator("permissions")
    @classmethod
    def unique_permissions(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(
            not EventName.fullmatch(value) for value in values
        ):
            raise ValueError("izin API key tidak valid atau duplikat")
        return values

    @field_validator("expires_at")
    @classmethod
    def expiry_must_be_future(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value <= datetime.now(UTC):
                raise ValueError("masa berlaku harus berupa waktu mendatang dengan zona waktu")
        return value


class ApiKeyView(BaseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    permissions: list[str]
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class ApiKeyIssued(ApiKeyView):
    secret: str


class BridgeCreate(_Input):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    name: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=8, max_length=2048)
    credential_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]{2,63}$")

    @field_validator("base_url")
    @classmethod
    def validate_bridge_url(cls, value: str) -> str:
        return _validate_url(value, allow_loopback_http=True)


class BridgeUpdate(_Input):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    base_url: str | None = Field(default=None, min_length=8, max_length=2048)
    credential_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]{2,63}$")
    is_active: bool | None = None

    @field_validator("base_url")
    @classmethod
    def validate_bridge_url(cls, value: str | None) -> str | None:
        return None if value is None else _validate_url(value, allow_loopback_http=True)


class ExternalBridgeView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    base_url: str
    credential_env: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WebhookCreate(_Input):
    name: str = Field(min_length=1, max_length=128)
    target_url: str = Field(min_length=8, max_length=2048)
    events: list[str] = Field(min_length=1, max_length=50)
    credential_env: str = Field(pattern=r"^WEBHOOK_SECRET_[A-Z0-9_]{1,96}$")

    @field_validator("target_url")
    @classmethod
    def validate_target_url(cls, value: str) -> str:
        return _validate_url(value, allow_loopback_http=False)

    @field_validator("events")
    @classmethod
    def unique_valid_events(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(
            v not in SUPPORTED_WEBHOOK_EVENTS for v in values
        ):
            raise ValueError("nama event tidak valid atau duplikat")
        return values


class WebhookView(BaseModel):
    id: uuid.UUID
    name: str
    target_url: str
    events: list[str]
    credential_env: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WaPairCreate(_Input):
    name: str = Field(min_length=1, max_length=128)


class WaDeviceView(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    provider_device_id: str | None
    last_error_code: str | None
    created_at: datetime
    updated_at: datetime
    connected_at: datetime | None


class WaPairResult(BaseModel):
    device: WaDeviceView
    qr: str | None


class WaMessageCreate(_Input):
    recipient: str = Field(pattern=r"^\+?[0-9]{8,15}$")
    message_text: str = Field(min_length=1, max_length=4096)
    idempotency_key: uuid.UUID


class WaMessageView(BaseModel):
    id: uuid.UUID
    idempotency_key: uuid.UUID
    status: str
    attempts: int
    last_error_code: str | None
    created_at: datetime
    sent_at: datetime | None


def _validate_url(value: str, *, allow_loopback_http: bool) -> str:
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL tidak valid") from exc
    local_http = (
        allow_loopback_http
        and parsed.scheme == "http"
        and hostname in {"localhost", "127.0.0.1", "::1"}
    )
    try:
        address = ipaddress.ip_address(hostname) if hostname else None
    except ValueError:
        address = None
    if (
        not hostname
        or (parsed.scheme != "https" and not local_http)
        or (address is not None and not address.is_global and not local_http)
        or (hostname.lower() == "localhost" and not local_http)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or parsed.query
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("URL harus HTTPS tanpa kredensial atau fragmen")
    return value.rstrip("/")


def _api_key(row: RowMapping) -> ApiKeyView:
    return ApiKeyView(**dict(row))


def _bridge(row: RowMapping) -> ExternalBridgeView:
    return ExternalBridgeView(**dict(row))


def _webhook(row: RowMapping) -> WebhookView:
    return WebhookView(**dict(row))


def _wa_device(row: RowMapping) -> WaDeviceView:
    return WaDeviceView(**dict(row))


def _wa_message(row: RowMapping) -> WaMessageView:
    return WaMessageView(**dict(row))


def queue_wa_message(
    conn: Connection,
    staff: StaffContext,
    *,
    recipient: str,
    message_text: str,
    idempotency_key: uuid.UUID,
    audit_action: str = "wa_message.enqueue",
    audit_details: dict[str, object] | None = None,
) -> WaMessageView:
    existing = (
        conn.execute(
            text(
                "SELECT id, idempotency_key, status, attempts, last_error_code, created_at, "
                "sent_at, recipient, message_text FROM wa_message_outbox "
                "WHERE idempotency_key = :key"
            ),
            {"key": idempotency_key},
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["recipient"] != recipient or existing["message_text"] != message_text:
            raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "Kunci idempotensi sudah digunakan.")
        return _wa_message(existing)

    row = (
        conn.execute(
            text(
                "INSERT INTO wa_message_outbox "
                "(idempotency_key, recipient, message_text, created_by) "
                "VALUES (:key, :recipient, :message, :by) "
                "ON CONFLICT (idempotency_key) DO NOTHING "
                "RETURNING id, idempotency_key, status, attempts, last_error_code, "
                "created_at, sent_at"
            ),
            {
                "key": idempotency_key,
                "recipient": recipient,
                "message": message_text,
                "by": staff.user_id,
            },
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        existing = (
            conn.execute(
                text(
                    "SELECT id, idempotency_key, status, attempts, last_error_code, created_at, "
                    "sent_at, recipient, message_text FROM wa_message_outbox "
                    "WHERE idempotency_key = :key"
                ),
                {"key": idempotency_key},
            )
            .mappings()
            .one()
        )
        if existing["recipient"] != recipient or existing["message_text"] != message_text:
            raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "Kunci idempotensi sudah digunakan.")
        return _wa_message(existing)
    audit.record(
        conn,
        staff,
        audit_action,
        ("wa_message_outbox", str(row["id"])),
        audit_details or {},
    )
    return _wa_message(row)


@router.get("/api/v1/admin/api-keys")
def list_api_keys(staff: Staff, conn: Conn) -> dict[str, list[ApiKeyView]]:
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            "SELECT id, name, key_prefix, permissions, created_at, expires_at, revoked_at "
            "FROM api_keys ORDER BY created_at DESC LIMIT :limit"
        ),
        {"limit": LIST_LIMIT},
    ).mappings()
    return {"items": [_api_key(row) for row in rows]}


@router.post("/api/v1/admin/api-keys", status_code=status.HTTP_201_CREATED)
def create_api_key(body: ApiKeyCreate, staff: Staff, conn: Conn) -> ApiKeyIssued:
    staff.require_any(MANAGE)
    permissions = set(body.permissions)
    if permissions & API_KEY_FORBIDDEN_PERMISSIONS or not permissions.issubset(staff.permissions):
        raise ApiError(
            422,
            "INVALID_API_KEY_PERMISSIONS",
            "Scope API key harus merupakan izin aktif pemilik dan tidak boleh mengelola akses.",
        )
    known_permissions = set(
        conn.execute(
            text("SELECT permission FROM role_permissions WHERE permission = ANY(:permissions)"),
            {"permissions": body.permissions},
        ).scalars()
    )
    if known_permissions != permissions:
        raise ApiError(
            422,
            "INVALID_API_KEY_PERMISSIONS",
            "Scope API key tidak dikenal.",
        )
    secret = "myi_" + secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(secret.encode("utf-8")).digest()
    row = (
        conn.execute(
            text(
                "INSERT INTO api_keys "
                "(name, key_prefix, key_hash, permissions, created_by, expires_at) "
                "VALUES (:name, :prefix, :hash, :permissions, :by, :expires) "
                "RETURNING id, name, key_prefix, permissions, created_at, expires_at, revoked_at"
            ),
            {
                "name": body.name,
                "prefix": secret[:12],
                "hash": key_hash,
                "permissions": body.permissions,
                "by": staff.user_id,
                "expires": body.expires_at,
            },
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "api_key.create", ("api_key", str(row["id"])), {})
    return ApiKeyIssued(**dict(row), secret=secret)


@router.post("/api/v1/admin/api-keys/{key_id}/revoke")
def revoke_api_key(key_id: uuid.UUID, staff: Staff, conn: Conn) -> ApiKeyView:
    staff.require_any(MANAGE)
    row = (
        conn.execute(
            text(
                "UPDATE api_keys SET revoked_at = COALESCE(revoked_at, now()) WHERE id = :id "
                "RETURNING id, name, key_prefix, permissions, created_at, expires_at, revoked_at"
            ),
            {"id": key_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "API_KEY_NOT_FOUND", "API key tidak ditemukan.")
    audit.record(conn, staff, "api_key.revoke", ("api_key", str(key_id)), {})
    return _api_key(row)


@router.get("/api/v1/admin/external-bridges")
def list_bridges(staff: Staff, conn: Conn) -> dict[str, list[ExternalBridgeView]]:
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            "SELECT id, code, name, base_url, credential_env, is_active, created_at, updated_at "
            "FROM external_bridge_configs ORDER BY code LIMIT :limit"
        ),
        {"limit": LIST_LIMIT},
    ).mappings()
    return {"items": [_bridge(row) for row in rows]}


@router.post("/api/v1/admin/external-bridges", status_code=status.HTTP_201_CREATED)
def create_bridge(body: BridgeCreate, staff: Staff, conn: Conn) -> ExternalBridgeView:
    staff.require_any(MANAGE)
    if body.credential_env and not os.getenv(body.credential_env):
        raise unconfigured("Kredensial external bridge")
    row = (
        conn.execute(
            text(
                "INSERT INTO external_bridge_configs "
                "(code, name, base_url, credential_env, created_by) "
                "VALUES (:code, :name, :url, :env, :by) "
                "ON CONFLICT (code) DO NOTHING "
                "RETURNING id, code, name, base_url, credential_env, is_active, "
                "created_at, updated_at"
            ),
            {
                "code": body.code,
                "name": body.name,
                "url": body.base_url,
                "env": body.credential_env,
                "by": staff.user_id,
            },
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(409, "BRIDGE_CODE_TAKEN", "Kode bridge sudah digunakan.")
    audit.record(
        conn, staff, "external_bridge.create", ("external_bridge_config", str(row["id"])), {}
    )
    return _bridge(row)


@router.patch("/api/v1/admin/external-bridges/{bridge_id}")
def update_bridge(
    bridge_id: uuid.UUID, body: BridgeUpdate, staff: Staff, conn: Conn
) -> ExternalBridgeView:
    staff.require_any(MANAGE)
    changes = body.model_dump(exclude_unset=True)
    if any(changes.get(key) is None for key in ("name", "base_url") if key in changes):
        raise ApiError(422, "BRIDGE_FIELD_REQUIRED", "Nilai tidak boleh kosong.")
    if changes.get("credential_env") and not os.getenv(changes["credential_env"]):
        raise unconfigured("Kredensial external bridge")
    current = conn.execute(
        text("SELECT id FROM external_bridge_configs WHERE id = :id"),
        {"id": bridge_id},
    ).one_or_none()
    if current is None:
        raise ApiError(404, "BRIDGE_NOT_FOUND", "Konfigurasi bridge tidak ditemukan.")
    if changes:
        sets = ", ".join(f"{key} = :{key}" for key in changes)
        conn.execute(
            text(f"UPDATE external_bridge_configs SET {sets}, updated_at = now() WHERE id = :id"),  # noqa: S608 - kolom berasal dari model tervalidasi
            {**changes, "id": bridge_id},
        )
    row = (
        conn.execute(
            text(
                "SELECT id, code, name, base_url, credential_env, is_active, "
                "created_at, updated_at "
                "FROM external_bridge_configs WHERE id = :id"
            ),
            {"id": bridge_id},
        )
        .mappings()
        .one()
    )
    if changes:
        audit.record(
            conn,
            staff,
            "external_bridge.update",
            ("external_bridge_config", str(bridge_id)),
            {"fields": sorted(changes)},
        )
    return _bridge(row)


@router.post("/api/v1/admin/external-bridges/{bridge_id}/deactivate")
def deactivate_bridge(bridge_id: uuid.UUID, staff: Staff, conn: Conn) -> ExternalBridgeView:
    staff.require_any(MANAGE)
    row = (
        conn.execute(
            text(
                "UPDATE external_bridge_configs SET is_active = false, updated_at = now() "
                "WHERE id = :id RETURNING id, code, name, base_url, credential_env, "
                "is_active, created_at, updated_at"
            ),
            {"id": bridge_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "BRIDGE_NOT_FOUND", "Konfigurasi bridge tidak ditemukan.")
    audit.record(
        conn, staff, "external_bridge.deactivate", ("external_bridge_config", str(bridge_id)), {}
    )
    return _bridge(row)


@router.get("/api/v1/admin/webhook-subscriptions")
def list_webhooks(staff: Staff, conn: Conn) -> dict[str, list[WebhookView]]:
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            "SELECT id, name, target_url, events, credential_env, is_active, "
            "created_at, updated_at "
            "FROM webhook_subscriptions ORDER BY created_at DESC LIMIT :limit"
        ),
        {"limit": LIST_LIMIT},
    ).mappings()
    return {"items": [_webhook(row) for row in rows]}


@router.post("/api/v1/admin/webhook-subscriptions", status_code=status.HTTP_201_CREATED)
def create_webhook(body: WebhookCreate, staff: Staff, conn: Conn) -> WebhookView:
    staff.require_any(MANAGE)
    if not WebhookEnvName.fullmatch(body.credential_env) or not os.getenv(body.credential_env):
        raise unconfigured("Variabel rahasia webhook")
    target_host = (urlsplit(body.target_url).hostname or "").lower().rstrip(".")
    allowed_hosts = {
        host.strip().lower().rstrip(".")
        for host in os.getenv("WEBHOOK_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    }
    if not allowed_hosts:
        raise unconfigured("WEBHOOK_ALLOWED_HOSTS")
    if target_host not in allowed_hosts:
        raise ApiError(
            422,
            "WEBHOOK_HOST_NOT_ALLOWED",
            "Host tujuan webhook tidak ada dalam allowlist.",
        )
    row = (
        conn.execute(
            text(
                "INSERT INTO webhook_subscriptions "
                "(name, target_url, events, credential_env, created_by) "
                "VALUES (:name, :url, :events, :env, :by) "
                "RETURNING id, name, target_url, events, credential_env, is_active, "
                "created_at, updated_at"
            ),
            {
                "name": body.name,
                "url": body.target_url,
                "events": body.events,
                "env": body.credential_env,
                "by": staff.user_id,
            },
        )
        .mappings()
        .one()
    )
    audit.record(
        conn, staff, "webhook_subscription.create", ("webhook_subscription", str(row["id"])), {}
    )
    return _webhook(row)


@router.post("/api/v1/admin/webhook-subscriptions/{subscription_id}/deactivate")
def deactivate_webhook(subscription_id: uuid.UUID, staff: Staff, conn: Conn) -> WebhookView:
    staff.require_any(MANAGE)
    row = (
        conn.execute(
            text(
                "UPDATE webhook_subscriptions SET is_active = false, updated_at = now() "
                "WHERE id = :id RETURNING id, name, target_url, events, credential_env, "
                "is_active, created_at, updated_at"
            ),
            {"id": subscription_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "WEBHOOK_NOT_FOUND", "Webhook tidak ditemukan.")
    audit.record(
        conn,
        staff,
        "webhook_subscription.deactivate",
        ("webhook_subscription", str(subscription_id)),
        {},
    )
    return _webhook(row)


@router.post("/api/v1/admin/wa/device-sessions/pair", status_code=status.HTTP_202_ACCEPTED)
def pair_wa_device(
    body: WaPairCreate, staff: Staff, conn: Conn, settings: SettingsDep
) -> WaPairResult:
    staff.require_any(WA_PAIR)
    if not settings.wa_gateway_configured:
        raise unconfigured("WA Gateway")

    device_id = uuid.uuid4()
    try:
        response = httpx.post(
            f"{settings.wa_gateway_url.rstrip('/')}/api/v1/devices/{device_id}/pair",
            json={"name": body.name},
            headers={"Authorization": f"Bearer {settings.wa_gateway_token.get_secret_value()}"},
            timeout=10,
        )
    except httpx.HTTPError:
        raise ApiError(502, "WA_GATEWAY_UNAVAILABLE", "WA Gateway tidak dapat dihubungi.") from None
    if response.status_code == 503:
        raise unconfigured("WhatsApp sidecar")
    if response.status_code != 202:
        raise ApiError(502, "WA_GATEWAY_REJECTED", "WA Gateway menolak permintaan pairing.")
    try:
        data = response.json()
    except ValueError:
        raise ApiError(502, "WA_GATEWAY_INVALID_RESPONSE", "Respons pairing tidak valid.") from None
    if (
        not isinstance(data, dict)
        or data.get("status") not in {"pairing", "connected"}
        or (
            data.get("provider_device_id") is not None
            and (
                not isinstance(data["provider_device_id"], str)
                or len(data["provider_device_id"]) > 128
            )
        )
        or (
            data.get("qr") is not None
            and (not isinstance(data["qr"], str) or len(data["qr"]) > 4096)
        )
    ):
        raise ApiError(502, "WA_GATEWAY_INVALID_RESPONSE", "Respons pairing tidak valid.")

    row = (
        conn.execute(
            text(
                "INSERT INTO wa_device_sessions "
                "(id, name, status, provider_device_id, created_by, connected_at) "
                "VALUES (:id, :name, :status, :provider, :by, "
                "CASE WHEN :status = 'connected' THEN now() END) "
                "RETURNING id, name, status, provider_device_id, last_error_code, created_at, "
                "updated_at, connected_at"
            ),
            {
                "id": device_id,
                "name": body.name,
                "status": data["status"],
                "provider": data.get("provider_device_id"),
                "by": staff.user_id,
            },
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "wa_device.pair", ("wa_device_session", str(device_id)), {})
    return WaPairResult(device=_wa_device(row), qr=data.get("qr"))


@router.get("/api/v1/admin/wa/device-sessions")
def list_wa_devices(staff: Staff, conn: Conn) -> dict[str, list[WaDeviceView]]:
    staff.require_any(WA_PAIR)
    rows = conn.execute(
        text(
            "SELECT id, name, status, provider_device_id, last_error_code, created_at, "
            "updated_at, connected_at FROM wa_device_sessions ORDER BY created_at DESC LIMIT :limit"
        ),
        {"limit": LIST_LIMIT},
    ).mappings()
    return {"items": [_wa_device(row) for row in rows]}


@router.post("/api/v1/admin/wa/outbox", status_code=status.HTTP_202_ACCEPTED)
def enqueue_wa_message(body: WaMessageCreate, staff: Staff, conn: Conn) -> WaMessageView:
    staff.require_any(WA_PAIR)
    return queue_wa_message(
        conn,
        staff,
        recipient=body.recipient,
        message_text=body.message_text,
        idempotency_key=body.idempotency_key,
    )


@router.get("/api/v1/admin/wa/outbox")
def list_wa_outbox(
    staff: Staff,
    conn: Conn,
    message_status: Annotated[
        Literal["pending", "sent", "failed"] | None, Query(alias="status")
    ] = None,
) -> dict[str, list[WaMessageView]]:
    staff.require_any(WA_PAIR)
    where = "" if message_status is None else "WHERE status = :status"
    rows = conn.execute(
        text(
            "SELECT id, idempotency_key, status, attempts, last_error_code, created_at, sent_at "  # noqa: S608 - status dipilih dari Literal
            f"FROM wa_message_outbox {where} ORDER BY created_at DESC LIMIT :limit"  # noqa: S608 - predicate is fixed
        ),
        {"status": message_status, "limit": LIST_LIMIT},
    ).mappings()
    return {"items": [_wa_message(row) for row in rows]}
