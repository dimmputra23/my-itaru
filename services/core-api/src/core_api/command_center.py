"""Command Center lintas cabang (B10, ADR-0039): agregat operasional per cabang, tanpa PHI.

Baca = `command_center.read`, `dashboard.executive.read`, atau `admin.branches.manage`.
Pelingkupan ADR-0033: staf bercabang tanpa izin pusat hanya melihat cabangnya. Hanya hitungan
(tidak ada pasien, diagnosis, atau nama staf); "hari ini" memakai zona cabang (ADR-0034).
Baris `branch_id` NULL (berlaku semua cabang) dilaporkan terpisah sebagai "tanpa cabang".
Tanpa tabel baru dan tanpa audit (baca agregat).
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from core_api import branch_scope
from core_api.edge_auth import Staff
from core_api.hr import SettingsDep
from core_api.patients import Conn

READ = ("command_center.read", "dashboard.executive.read", "admin.branches.manage")
EXPIRY_DAYS = 30
COUNTS = (
    "visits_today",
    "amb_today",
    "emer_today",
    "imp_today",
    "active_encounters",
    "inpatients",
    "transfers_in_pending",
    "transfers_out_pending",
    "expiring_batches",
)

router = APIRouter(tags=["command-center"])


class CommandCenterBranch(BaseModel):
    branch_id: uuid.UUID | None  # None = data tanpa cabang
    code: str | None
    name: str
    is_main: bool
    timezone: str
    visits_today: int
    amb_today: int
    emer_today: int
    imp_today: int
    active_encounters: int
    inpatients: int
    transfers_in_pending: int
    transfers_out_pending: int
    expiring_batches: int


class CommandCenterOverview(BaseModel):
    generated_at: datetime
    expiry_days: int
    branches: list[CommandCenterBranch]
    totals: dict[str, int]


# Satu baris per cabang aktif dalam lingkup + satu baris "tanpa cabang" (id NULL).
_SQL = """
WITH b AS (
  SELECT br.id, br.code, br.name, br.is_main, COALESCE(cfg.value, :tz) AS tz
  FROM branches br
  LEFT JOIN branch_configs cfg ON cfg.branch_id = br.id AND cfg.key = 'timezone'
  WHERE br.status = 'active' AND (CAST(:scope AS uuid) IS NULL OR br.id = CAST(:scope AS uuid))
  UNION ALL
  SELECT NULL::uuid, NULL, 'Tanpa cabang', false, :tz
)
SELECT b.id AS branch_id, b.code, b.name, b.is_main, b.tz AS timezone,
  enc.visits_today, enc.amb_today, enc.emer_today, enc.imp_today,
  enc.active_encounters, enc.inpatients,
  (SELECT count(*) FROM cross_branch_transfers t
    WHERE t.to_branch_id = b.id AND t.status IN ('requested', 'accepted')) AS transfers_in_pending,
  (SELECT count(*) FROM cross_branch_transfers t
    WHERE t.from_branch_id = b.id AND t.status IN ('requested', 'accepted'))
    AS transfers_out_pending,
  (SELECT count(*) FROM item_batches ib
    WHERE ib.branch_id IS NOT DISTINCT FROM b.id AND ib.qty_on_hand > 0
      AND ib.expires_on <= (now() AT TIME ZONE b.tz)::date + :days) AS expiring_batches
FROM b
CROSS JOIN LATERAL (
  SELECT count(*) FILTER (WHERE x.today) AS visits_today,
    count(*) FILTER (WHERE x.today AND x.encounter_class = 'AMB') AS amb_today,
    count(*) FILTER (WHERE x.today AND x.encounter_class = 'EMER') AS emer_today,
    count(*) FILTER (WHERE x.today AND x.encounter_class = 'IMP') AS imp_today,
    count(*) FILTER (WHERE x.active) AS active_encounters,
    count(*) FILTER (WHERE x.active AND x.encounter_class = 'IMP') AS inpatients
  FROM (
    SELECT e.encounter_class, e.status IN ('arrived', 'in-progress') AS active,
      (e.started_at AT TIME ZONE b.tz)::date = (now() AT TIME ZONE b.tz)::date AS today
    FROM encounters e
    WHERE e.branch_id IS NOT DISTINCT FROM b.id AND e.status NOT IN ('planned', 'cancelled')
      AND (e.status IN ('arrived', 'in-progress') OR e.started_at >= now() - interval '2 days')
  ) x
) enc
ORDER BY b.id IS NULL, b.is_main DESC, b.code
"""


@router.get("/api/v1/command-center/overview")
def overview(staff: Staff, conn: Conn, settings: SettingsDep) -> CommandCenterOverview:
    """Ringkasan per cabang: kunjungan hari ini, pasien aktif/ranap, transfer, batch hampir ED."""
    staff.require_any(*READ)
    scope = branch_scope.staff_branch(conn, staff)
    rows = conn.execute(
        text(_SQL), {"tz": settings.facility_timezone, "scope": scope, "days": EXPIRY_DAYS}
    ).mappings()
    branches = [CommandCenterBranch(**dict(r)) for r in rows]
    return CommandCenterOverview(
        generated_at=datetime.now(UTC),
        expiry_days=EXPIRY_DAYS,
        branches=branches,
        totals={k: sum(getattr(b, k) for b in branches) for k in COUNTS},
    )
