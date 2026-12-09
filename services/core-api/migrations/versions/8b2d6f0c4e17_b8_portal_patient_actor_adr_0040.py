"""B8 portal sisi pasien: aktor pasien pada booking/intake/kunjungan, kanal portal (ADR-0040)

Revision ID: 8b2d6f0c4e17
Revises: 36397e2fc9bb
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "8b2d6f0c4e17"
down_revision = "36397e2fc9bb"
branch_labels = None
depends_on = None

LIFECYCLE_OLD = (
    "(status = 'booked' AND encounter_id IS NULL AND closed_at IS NULL) OR "
    "(status = 'checked_in' AND encounter_id IS NOT NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL) OR "
    "(status = 'cancelled' AND encounter_id IS NULL AND cancel_reason IS NOT NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL) OR "
    "(status = 'no_show' AND encounter_id IS NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL)"
)
CLOSER = "num_nonnulls(closed_by, closed_by_account) = 1"
LIFECYCLE_NEW = LIFECYCLE_OLD.replace("closed_by IS NOT NULL", CLOSER)

# (tabel, kolom staf, kolom akun pasien, nama constraint "tepat satu aktor")
ACTORS = (
    ("encounters", "created_by", "created_by_account", "ck_encounters_creator_one"),
    ("online_appointments", "booked_by", "booked_by_account", "ck_online_appointments_booker_one"),
    ("previsit_intakes", "recorded_by", "recorded_by_account", "ck_previsit_intakes_recorder_one"),
)


def _fk(table: str, col: str) -> None:
    op.add_column(table, sa.Column(col, sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f(f"fk_{table}_{col}_patient_accounts"),
        table,
        "patient_accounts",
        [col],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(op.f(f"ix_{table}_{col}"), table, [col])


def upgrade() -> None:
    for table, staff_col, account_col, ck in ACTORS:
        _fk(table, account_col)
        op.alter_column(table, staff_col, nullable=True)
        op.create_check_constraint(op.f(ck), table, f"num_nonnulls({staff_col}, {account_col}) = 1")
    _fk("online_appointments", "closed_by_account")
    op.drop_constraint(
        op.f("ck_online_appointments_lifecycle"), "online_appointments", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_online_appointments_lifecycle"), "online_appointments", LIFECYCLE_NEW
    )
    op.drop_constraint(
        op.f("ck_online_appointments_channel_valid"), "online_appointments", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_online_appointments_channel_valid"),
        "online_appointments",
        "channel IN ('loket', 'telepon', 'whatsapp', 'portal')",
    )


def downgrade() -> None:
    # Gagal bila sudah ada baris milik pasien (NOT NULL); hapus/pindahkan dulu secara sadar.
    op.drop_constraint(
        op.f("ck_online_appointments_channel_valid"), "online_appointments", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_online_appointments_channel_valid"),
        "online_appointments",
        "channel IN ('loket', 'telepon', 'whatsapp')",
    )
    op.drop_constraint(
        op.f("ck_online_appointments_lifecycle"), "online_appointments", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_online_appointments_lifecycle"), "online_appointments", LIFECYCLE_OLD
    )
    for table, staff_col, account_col, ck in (
        *ACTORS,
        ("online_appointments", None, "closed_by_account", None),
    ):
        if ck:
            op.drop_constraint(op.f(ck), table, type_="check")
            op.alter_column(table, staff_col, nullable=False)
        op.drop_index(op.f(f"ix_{table}_{account_col}"), table_name=table)
        op.drop_constraint(
            op.f(f"fk_{table}_{account_col}_patient_accounts"), table, type_="foreignkey"
        )
        op.drop_column(table, account_col)
