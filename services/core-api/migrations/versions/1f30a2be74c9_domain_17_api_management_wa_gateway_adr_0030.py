"""Domain 17 API management and WhatsApp gateway (ADR-0030).

Revision ID: 1f30a2be74c9
Revises: 4a0ad58b1d39
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1f30a2be74c9"
down_revision: str | Sequence[str] | None = "4a0ad58b1d39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.LargeBinary(), nullable=False),
        sa.Column("permissions", postgresql.ARRAY(sa.String(length=128)), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("octet_length(key_hash) = 32", name=op.f("ck_api_keys_key_hash_sha256")),
        sa.CheckConstraint(
            "cardinality(permissions) > 0", name=op.f("ck_api_keys_permissions_required")
        ),
        sa.CheckConstraint(
            "expires_at IS NULL OR expires_at > created_at",
            name=op.f("ck_api_keys_expiry_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["staff_users.id"],
            name=op.f("fk_api_keys_created_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_api_keys_key_hash")),
    )
    op.create_index(
        "ix_api_keys_active",
        "api_keys",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "external_bridge_configs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("credential_env", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "code ~ '^[a-z][a-z0-9_]{1,63}$'", name=op.f("ck_external_bridge_configs_code_format")
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name=op.f("ck_external_bridge_configs_name_required")
        ),
        sa.CheckConstraint(
            "length(btrim(base_url)) > 0", name=op.f("ck_external_bridge_configs_base_url_required")
        ),
        sa.CheckConstraint(
            "credential_env IS NULL OR credential_env ~ '^[A-Z][A-Z0-9_]{2,63}$'",
            name=op.f("ck_external_bridge_configs_credential_env_format"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["staff_users.id"],
            name=op.f("fk_external_bridge_configs_created_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_bridge_configs")),
        sa.UniqueConstraint("code", name=op.f("uq_external_bridge_configs_code")),
    )
    op.create_index(
        "ix_external_bridge_configs_active",
        "external_bridge_configs",
        ["code"],
        unique=False,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "webhook_subscriptions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("target_url", sa.Text(), nullable=False),
        sa.Column("events", postgresql.ARRAY(sa.String(length=64)), nullable=False),
        sa.Column("credential_env", sa.String(length=128), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name=op.f("ck_webhook_subscriptions_name_required")
        ),
        sa.CheckConstraint(
            "cardinality(events) > 0", name=op.f("ck_webhook_subscriptions_events_required")
        ),
        sa.CheckConstraint(
            "credential_env ~ '^WEBHOOK_SECRET_[A-Z0-9_]{1,96}$'",
            name=op.f("ck_webhook_subscriptions_env_name"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["staff_users.id"],
            name=op.f("fk_webhook_subscriptions_created_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_subscriptions")),
    )
    op.create_index(
        "ix_webhook_subscriptions_active",
        "webhook_subscriptions",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("subscription_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.UUID(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed')",
            name=op.f("ck_webhook_deliveries_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL) OR (status <> 'sent' AND sent_at IS NULL)",
            name=op.f("ck_webhook_deliveries_sent_at_lifecycle"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_webhook_deliveries_attempts_nonneg")),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["webhook_subscriptions.id"],
            name=op.f("fk_webhook_deliveries_subscription_id_webhook_subscriptions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webhook_deliveries")),
        sa.UniqueConstraint(
            "event_id",
            "subscription_id",
            name=op.f("uq_webhook_deliveries_event_subscription"),
        ),
    )
    op.create_index(
        "ix_webhook_deliveries_due",
        "webhook_deliveries",
        ["next_attempt_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_table(
        "wa_device_sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pairing'"), nullable=False
        ),
        sa.Column("provider_device_id", sa.String(length=128), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pairing', 'connected', 'disconnected', 'failed')",
            name=op.f("ck_wa_device_sessions_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'connected' AND connected_at IS NOT NULL) "
            "OR (status <> 'connected' AND connected_at IS NULL)",
            name=op.f("ck_wa_device_sessions_connected_at_lifecycle"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["staff_users.id"],
            name=op.f("fk_wa_device_sessions_created_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wa_device_sessions")),
        sa.UniqueConstraint(
            "provider_device_id", name=op.f("uq_wa_device_sessions_provider_device_id")
        ),
    )
    op.create_index(
        "ix_wa_device_sessions_status", "wa_device_sessions", ["status", "created_at"], unique=False
    )
    op.create_table(
        "wa_message_outbox",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("idempotency_key", sa.UUID(), nullable=False),
        sa.Column("recipient", sa.String(length=16), nullable=False),
        sa.Column("message_text", sa.String(length=4096), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed')",
            name=op.f("ck_wa_message_outbox_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL) OR (status <> 'sent' AND sent_at IS NULL)",
            name=op.f("ck_wa_message_outbox_sent_at_lifecycle"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_wa_message_outbox_attempts_nonneg")),
        sa.CheckConstraint(
            "length(btrim(recipient)) > 0", name=op.f("ck_wa_message_outbox_recipient_required")
        ),
        sa.CheckConstraint(
            "recipient ~ '^[+]?[0-9]{8,15}$'", name=op.f("ck_wa_message_outbox_recipient_format")
        ),
        sa.CheckConstraint(
            "length(btrim(message_text)) > 0", name=op.f("ck_wa_message_outbox_message_required")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["staff_users.id"],
            name=op.f("fk_wa_message_outbox_created_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wa_message_outbox")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_wa_message_outbox_idempotency_key")),
    )
    op.create_index(
        "ix_wa_message_outbox_due",
        "wa_message_outbox",
        ["next_attempt_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_wa_message_outbox_created_by",
        "wa_message_outbox",
        ["created_by", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_deliveries_due", table_name="webhook_deliveries")
    op.drop_table("webhook_deliveries")
    op.drop_index("ix_wa_message_outbox_created_by", table_name="wa_message_outbox")
    op.drop_index("ix_wa_message_outbox_due", table_name="wa_message_outbox")
    op.drop_table("wa_message_outbox")
    op.drop_index("ix_wa_device_sessions_status", table_name="wa_device_sessions")
    op.drop_table("wa_device_sessions")
    op.drop_index("ix_webhook_subscriptions_active", table_name="webhook_subscriptions")
    op.drop_table("webhook_subscriptions")
    op.drop_index("ix_external_bridge_configs_active", table_name="external_bridge_configs")
    op.drop_table("external_bridge_configs")
    op.drop_index("ix_api_keys_active", table_name="api_keys")
    op.drop_table("api_keys")
