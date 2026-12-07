"""Domain 17 API management and WhatsApp gateway behavior (ADR-0030)."""

import hashlib
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from test_patients_api import DB_URL, call

from core_api import audit
from core_api.api_management import ApiKeyCreate, BridgeCreate, WebhookCreate
from core_api.edge_auth import StaffContext

requires_test_database = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")

MANAGE = "admin.api_keys.manage"
WA_PAIR = "admin.wa.pair"


@requires_test_database
def test_api_key_is_shown_once_and_only_hash_is_persisted(
    client, conn: Connection, staff_id: str
) -> None:
    payload = {"name": "vendor", "permissions": ["patient.register"]}
    denied = call(client, "POST", "/api/v1/admin/api-keys", payload, perms="")
    assert denied.status_code == 403

    created = call(
        client,
        "POST",
        "/api/v1/admin/api-keys",
        payload,
        perms=f"{MANAGE},patient.register",
    )
    assert created.status_code == 201
    data = created.json()
    secret = data["secret"]
    assert secret.startswith("myi_")
    assert data["permissions"] == ["patient.register"]

    stored = conn.execute(
        text("SELECT key_hash, permissions FROM api_keys WHERE id = :id"),
        {"id": data["id"]},
    ).one()
    assert bytes(stored.key_hash) == hashlib.sha256(secret.encode()).digest()
    assert stored.permissions == ["patient.register"]

    listed = call(client, "GET", "/api/v1/admin/api-keys", perms=MANAGE).json()
    assert secret not in str(listed)
    assert "key_hash" not in str(listed)

    revoked = call(
        client,
        "POST",
        f"/api/v1/admin/api-keys/{data['id']}/revoke",
        perms=MANAGE,
    )
    assert revoked.status_code == 200 and revoked.json()["revoked_at"]


def test_bridge_and_webhook_reject_unsafe_urls() -> None:
    with pytest.raises(ValueError):
        BridgeCreate(
            code="sms_bridge",
            name="SMS",
            base_url="http://example.test",
        )
    with pytest.raises(ValueError):
        WebhookCreate(
            name="Hook",
            target_url="http://example.test/callback",
            events=["patient.created"],
            credential_env="WEBHOOK_SECRET_TEST",
        )
    with pytest.raises(ValueError):
        WebhookCreate(
            name="Hook",
            target_url="https://127.0.0.1/callback",
            events=["patient.created"],
            credential_env="WEBHOOK_SECRET_TEST",
        )


def test_api_key_scopes_are_required_and_webhook_events_are_supported_only() -> None:
    with pytest.raises(ValueError):
        ApiKeyCreate(name="vendor", permissions=[])
    with pytest.raises(ValueError):
        WebhookCreate(
            name="Hook",
            target_url="https://hooks.example.test/callback",
            events=["patient.deleted"],
            credential_env="WEBHOOK_SECRET_TEST",
        )


@requires_test_database
def test_webhook_secret_is_referenced_not_returned(
    client, monkeypatch: pytest.MonkeyPatch, staff_id: str
) -> None:
    configured_value = "webhook-value-must-not-leak"
    monkeypatch.setenv("WEBHOOK_SECRET_TEST", configured_value)
    monkeypatch.setenv("WEBHOOK_ALLOWED_HOSTS", "hooks.example.test")
    result = call(
        client,
        "POST",
        "/api/v1/admin/webhook-subscriptions",
        {
            "name": "integration",
            "target_url": "https://hooks.example.test/myitaru",
            "events": ["patient.created"],
            "credential_env": "WEBHOOK_SECRET_TEST",
        },
        perms=MANAGE,
    )
    assert result.status_code == 201
    assert result.json()["credential_env"] == "WEBHOOK_SECRET_TEST"
    assert configured_value not in result.text


@requires_test_database
def test_audit_record_queues_only_supported_webhook_metadata(
    conn: Connection, staff_id: str
) -> None:
    subscription_id = conn.execute(
        text(
            "INSERT INTO webhook_subscriptions "
            "(name, target_url, events, credential_env, created_by) "
            "VALUES ('test', 'https://hooks.example.test/callback', "
            "ARRAY['patient.created'], 'WEBHOOK_SECRET_TEST', :staff) RETURNING id"
        ),
        {"staff": staff_id},
    ).scalar_one()
    patient_id = uuid.uuid4()
    staff = StaffContext(uuid.UUID(staff_id), uuid.uuid4(), frozenset())
    audit.record(conn, staff, "patient.create", ("patient", str(patient_id)), {})

    delivery = conn.execute(
        text(
            "SELECT subscription_id, event_type, resource_type, resource_id "
            "FROM webhook_deliveries WHERE subscription_id = :subscription"
        ),
        {"subscription": subscription_id},
    ).one()
    assert delivery.event_type == "patient.created"
    assert delivery.resource_type == "patient"
    assert delivery.resource_id == patient_id


@requires_test_database
def test_pairing_fails_closed_without_gateway_configuration(
    client, conn: Connection, staff_id: str
) -> None:
    before = conn.execute(text("SELECT count(*) FROM wa_device_sessions")).scalar_one()
    result = call(
        client,
        "POST",
        "/api/v1/admin/wa/device-sessions/pair",
        {"name": "WA utama"},
        perms=WA_PAIR,
    )
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "NOT_CONFIGURED"
    assert conn.execute(text("SELECT count(*) FROM wa_device_sessions")).scalar_one() == before


@requires_test_database
def test_outbox_is_idempotent_and_listing_hides_recipient_and_message(
    client, conn: Connection, staff_id: str
) -> None:
    key = str(uuid.uuid4())
    body = {
        "recipient": "+6281234567890",
        "message_text": "Pengingat jadwal.",
        "idempotency_key": key,
    }
    first = call(client, "POST", "/api/v1/admin/wa/outbox", body, perms=WA_PAIR)
    repeated = call(client, "POST", "/api/v1/admin/wa/outbox", body, perms=WA_PAIR)
    assert first.status_code == repeated.status_code == 202
    assert first.json()["id"] == repeated.json()["id"]

    conflict = call(
        client,
        "POST",
        "/api/v1/admin/wa/outbox",
        {**body, "message_text": "Konten berbeda."},
        perms=WA_PAIR,
    )
    assert conflict.status_code == 409
    listed = call(client, "GET", "/api/v1/admin/wa/outbox", perms=WA_PAIR)
    assert body["recipient"] not in listed.text
    assert body["message_text"] not in listed.text

    stored = conn.execute(
        text("SELECT status FROM wa_message_outbox WHERE id = :id"),
        {"id": first.json()["id"]},
    ).scalar_one()
    assert stored == "pending"
