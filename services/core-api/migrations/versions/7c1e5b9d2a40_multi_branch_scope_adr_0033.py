"""multi-branch scope adr 0033: branch_id di kunjungan/stok/staf/poli

Revision ID: 7c1e5b9d2a40
Revises: b425839357f4
Create Date: 2026-12-08 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c1e5b9d2a40"
down_revision: str | Sequence[str] | None = "b425839357f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Kolom nullable tanpa backfill: NULL = berlaku semua cabang (data lama, faskes tunggal).
TABLES = ("encounters", "item_batches", "employees", "clinics")
IDENTITY = ["item_id", "location", "batch_no", "expires_on"]


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("branch_id", sa.UUID(), nullable=True))
        op.create_foreign_key(
            op.f(f"fk_{table}_branch_id_branches"),
            table,
            "branches",
            ["branch_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(op.f(f"ix_{table}_branch_id"), table, ["branch_id"])
    op.drop_index("uq_item_batches_identity", table_name="item_batches")
    op.create_index(
        "uq_item_batches_identity",
        "item_batches",
        ["item_id", "branch_id", "location", "batch_no", "expires_on"],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_index("uq_item_batches_identity", table_name="item_batches")
    for table in reversed(TABLES):
        op.drop_index(op.f(f"ix_{table}_branch_id"), table_name=table)
        op.drop_constraint(op.f(f"fk_{table}_branch_id_branches"), table, type_="foreignkey")
        op.drop_column(table, "branch_id")
    # Gagal bila sudah ada batch identik di dua cabang; gabungkan dulu secara manual.
    op.create_index("uq_item_batches_identity", "item_batches", IDENTITY, unique=True)
