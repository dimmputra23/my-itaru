"""Domain 17 API management and WhatsApp gateway records (ADR-0030)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _staff_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))


class ApiKey(Base):
    """Opaque API credential; only its SHA-256 digest is persisted."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("octet_length(key_hash) = 32", name="key_hash_sha256"),
        CheckConstraint("expires_at IS NULL OR expires_at > created_at", name="expiry_valid"),
        CheckConstraint("cardinality(permissions) > 0", name="permissions_required"),
        Index("ix_api_keys_active", "created_at", postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(128))
    key_prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(128)))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExternalBridgeConfig(Base):
    """Non-secret endpoint metadata; credentials are referenced through environment only."""

    __tablename__ = "external_bridge_configs"
    __table_args__ = (
        CheckConstraint("code ~ '^[a-z][a-z0-9_]{1,63}$'", name="code_format"),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint("length(btrim(base_url)) > 0", name="base_url_required"),
        CheckConstraint(
            "credential_env IS NULL OR credential_env ~ '^[A-Z][A-Z0-9_]{2,63}$'",
            name="credential_env_format",
        ),
        Index(
            "ix_external_bridge_configs_active",
            "code",
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    base_url: Mapped[str] = mapped_column(Text)
    credential_env: Mapped[str | None] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WebhookSubscription(Base):
    """Webhook destination and event filters; signing key is resolved from the environment."""

    __tablename__ = "webhook_subscriptions"
    __table_args__ = (
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint("cardinality(events) > 0", name="events_required"),
        CheckConstraint("credential_env ~ '^WEBHOOK_SECRET_[A-Z0-9_]{1,96}$'", name="env_name"),
        Index("ix_webhook_subscriptions_active", "created_at", postgresql_where=text("is_active")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(128))
    target_url: Mapped[str] = mapped_column(Text)
    events: Mapped[list[str]] = mapped_column(ARRAY(String(64)))
    credential_env: Mapped[str] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WebhookDelivery(Base):
    """Privacy-safe webhook event delivery with independent retries per subscription."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed')",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL) OR (status <> 'sent' AND sent_at IS NULL)",
            name="sent_at_lifecycle",
        ),
        CheckConstraint("attempts >= 0", name="attempts_nonneg"),
        UniqueConstraint("event_id", "subscription_id", name="event_subscription"),
        Index(
            "ix_webhook_deliveries_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    event_id: Mapped[uuid.UUID]
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("webhook_subscriptions.id", ondelete="RESTRICT")
    )
    event_type: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WaDeviceSession(Base):
    """WhatsApp device pairing state; ephemeral QR credentials are never stored."""

    __tablename__ = "wa_device_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pairing', 'connected', 'disconnected', 'failed')", name="status_valid"
        ),
        CheckConstraint(
            "(status = 'connected' AND connected_at IS NOT NULL) "
            "OR (status <> 'connected' AND connected_at IS NULL)",
            name="connected_at_lifecycle",
        ),
        Index("ix_wa_device_sessions_status", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pairing'"))
    provider_device_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WaMessageOutbox(Base):
    """Outbound WhatsApp message queue; payload is never copied into audit or logs."""

    __tablename__ = "wa_message_outbox"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="status_valid"),
        CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL) OR (status <> 'sent' AND sent_at IS NULL)",
            name="sent_at_lifecycle",
        ),
        CheckConstraint("attempts >= 0", name="attempts_nonneg"),
        CheckConstraint("length(btrim(recipient)) > 0", name="recipient_required"),
        CheckConstraint("recipient ~ '^[+]?[0-9]{8,15}$'", name="recipient_format"),
        CheckConstraint("length(btrim(message_text)) > 0", name="message_required"),
        Index(
            "ix_wa_message_outbox_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_wa_message_outbox_created_by", "created_by", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    idempotency_key: Mapped[uuid.UUID] = mapped_column(unique=True)
    recipient: Mapped[str] = mapped_column(String(16))
    message_text: Mapped[str] = mapped_column(String(4096))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
