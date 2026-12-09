"""b3 incident rca adr 0038

Revision ID: 36397e2fc9bb
Revises: 01035a2b8356
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "36397e2fc9bb"
down_revision: str | Sequence[str] | None = "01035a2b8356"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "safety_incidents"
FK = "fk_safety_incidents_rca_by_staff_users"
RCA_COMPLETE = (
    "(rca_root_cause IS NULL AND rca_action_plan IS NULL AND rca_by IS NULL "
    "AND rca_at IS NULL) OR (length(btrim(rca_root_cause)) > 0 "
    "AND length(btrim(rca_action_plan)) > 0 AND rca_by IS NOT NULL AND rca_at IS NOT NULL)"
)
RED_NEEDS_RCA = "status <> 'closed' OR grading <> 'merah' OR rca_at IS NOT NULL"


def upgrade() -> None:
    op.add_column(T, sa.Column("rca_root_cause", sa.String(length=2000), nullable=True))
    op.add_column(T, sa.Column("rca_action_plan", sa.String(length=2000), nullable=True))
    op.add_column(T, sa.Column("rca_by", sa.UUID(), nullable=True))
    op.add_column(T, sa.Column("rca_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f(FK), T, "staff_users", ["rca_by"], ["id"], ondelete="RESTRICT")
    op.create_check_constraint("rca_complete", T, RCA_COMPLETE)
    # NOT VALID: insiden merah yang ditutup sebelum B3 tidak punya RCA; baris baru tetap dicek.
    op.execute(
        f"ALTER TABLE {T} ADD CONSTRAINT ck_{T}_red_needs_rca CHECK ({RED_NEEDS_RCA}) NOT VALID"
    )


def downgrade() -> None:
    op.drop_constraint("red_needs_rca", T, type_="check")
    op.drop_constraint("rca_complete", T, type_="check")
    op.drop_constraint(op.f(FK), T, type_="foreignkey")
    op.drop_column(T, "rca_at")
    op.drop_column(T, "rca_by")
    op.drop_column(T, "rca_action_plan")
    op.drop_column(T, "rca_root_cause")
