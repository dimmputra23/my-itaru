"""document registry (ADR-0010-b)

Revision ID: c3d9e1f27a40
Revises: b057d05727c8
Create Date: 2026-12-05 14:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d9e1f27a40"
down_revision: str | Sequence[str] | None = "b057d05727c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# ADR-0010-b: penerbit dokumen ber-QR; pencabutan hanya super_admin.
PERMISSIONS = {
    "document.issue": [
        "dokter",
        "analis_penunjang",
        "validator_sppk",
        "validator_sprad",
        "pendaftaran_rm",
        "kasir",
    ],
    "document.revoke": ["super_admin"],
}


def upgrade() -> None:
    op.create_table(
        "document_registry",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("doc_type", sa.String(length=64), nullable=False),
        sa.Column("doc_number", sa.String(length=128), nullable=False),
        sa.Column("content_sha256", sa.LargeBinary(), nullable=False),
        sa.Column("key_id", sa.String(length=32), nullable=False),
        sa.Column("issued_by", sa.UUID(), nullable=False),
        sa.Column(
            "issued_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.UUID(), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "doc_type ~ '^[a-z0-9_]+$'", name=op.f("ck_document_registry_doc_type_format")
        ),
        sa.CheckConstraint(
            "length(btrim(doc_number)) > 0", name=op.f("ck_document_registry_doc_number_required")
        ),
        sa.CheckConstraint(
            "octet_length(content_sha256) = 32",
            name=op.f("ck_document_registry_content_sha256_len"),
        ),
        sa.CheckConstraint(
            "(revoked_at IS NULL AND revoked_by IS NULL AND revoked_reason IS NULL) OR "
            "(revoked_at IS NOT NULL AND revoked_by IS NOT NULL "
            "AND length(btrim(revoked_reason)) > 0)",
            name=op.f("ck_document_registry_revocation_complete"),
        ),
        sa.ForeignKeyConstraint(
            ["issued_by"],
            ["staff_users.id"],
            name=op.f("fk_document_registry_issued_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by"],
            ["staff_users.id"],
            name=op.f("fk_document_registry_revoked_by_staff_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_registry")),
    )
    op.create_index(
        "uq_document_registry_type_number",
        "document_registry",
        ["doc_type", "doc_number"],
        unique=True,
    )
    op.create_index("ix_document_registry_issued_by", "document_registry", ["issued_by"])
    op.create_index("ix_document_registry_revoked_by", "document_registry", ["revoked_by"])

    bind = op.get_bind()
    for perm, roles in PERMISSIONS.items():
        bind.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission) "
                "SELECT id, :p FROM roles WHERE code = ANY(:codes)"
            ),
            {"p": perm, "codes": roles},
        )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text("DELETE FROM role_permissions WHERE permission = ANY(:p)"),
        {"p": list(PERMISSIONS)},
    )
    op.drop_table("document_registry")
