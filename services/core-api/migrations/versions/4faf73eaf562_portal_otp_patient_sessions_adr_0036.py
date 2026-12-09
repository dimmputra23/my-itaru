"""portal adr 0036: tantangan OTP dan sesi pasien (dipakai security-edge)

Revision ID: 4faf73eaf562
Revises: 7c1e5b9d2a40
Create Date: 2026-12-08 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4faf73eaf562"
down_revision: str | Sequence[str] | None = "7c1e5b9d2a40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Kode OTP tidak disimpan: hanya HMAC-SHA256(SESSION_SECRET, id || kode).
    op.create_table(
        "patient_otp_challenges",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "octet_length(code_hash) = 32", name=op.f("ck_patient_otp_challenges_code_hash_len")
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_patient_otp_challenges_attempts")),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_patient_otp_challenges_expiry")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["patient_accounts.id"],
            name=op.f("fk_patient_otp_challenges_account_id_patient_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_otp_challenges")),
    )
    op.create_index(
        op.f("ix_patient_otp_challenges_account_created"),
        "patient_otp_challenges",
        ["account_id", "created_at"],
    )
    # Terpisah dari active_sessions (staf): token pasien tidak pernah lolos extractor staf.
    op.create_table(
        "patient_sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("account_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "octet_length(token_hash) = 32", name=op.f("ck_patient_sessions_token_hash_len")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_patient_sessions_expiry")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["patient_accounts.id"],
            name=op.f("fk_patient_sessions_account_id_patient_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_patient_sessions_token_hash")),
    )
    op.create_index(op.f("ix_patient_sessions_account_id"), "patient_sessions", ["account_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_patient_sessions_account_id"), table_name="patient_sessions")
    op.drop_table("patient_sessions")
    op.drop_index(
        op.f("ix_patient_otp_challenges_account_created"), table_name="patient_otp_challenges"
    )
    op.drop_table("patient_otp_challenges")
