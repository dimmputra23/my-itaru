"""b6 transfer destination encounter adr 0034

Revision ID: 01035a2b8356
Revises: 4faf73eaf562
Create Date: 2026-12-08 15:36:44.956131

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "01035a2b8356"
down_revision: str | Sequence[str] | None = "4faf73eaf562"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "cross_branch_transfers"
FK = "fk_cross_branch_transfers_destination_encounter_id_encounters"
IX = "ix_cross_branch_transfers_destination_encounter_id"


def upgrade() -> None:
    # Nullable: transfer completed sebelum B6 tidak punya kunjungan tujuan.
    op.add_column(T, sa.Column("destination_encounter_id", sa.UUID(), nullable=True))
    op.create_index(IX, T, ["destination_encounter_id"])
    op.create_foreign_key(
        op.f(FK), T, "encounters", ["destination_encounter_id"], ["id"], ondelete="RESTRICT"
    )


def downgrade() -> None:
    op.drop_constraint(op.f(FK), T, type_="foreignkey")
    op.drop_index(IX, table_name=T)
    op.drop_column(T, "destination_encounter_id")
