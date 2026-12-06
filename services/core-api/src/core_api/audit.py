"""Tulis audit trail (ADR-0010-a) dari core-api. `details` hanya ID/kode, tanpa PHI."""

import json

from sqlalchemy import Connection, text

from core_api.edge_auth import StaffContext


def record(
    conn: Connection,
    staff: StaffContext,
    action: str,
    resource: tuple[str, str] | None,
    details: dict[str, object] | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO audit_events (actor_kind, actor_user_id, session_id, action, "
            "resource_type, resource_id, outcome, details) "
            "VALUES ('staff', :u, :s, :a, :rt, :rid, 'success', CAST(:d AS jsonb))"
        ),
        {
            "u": staff.user_id,
            "s": staff.session_id,
            "a": action,
            "rt": resource[0] if resource else None,
            "rid": resource[1] if resource else None,
            "d": json.dumps(details or {}),
        },
    )
