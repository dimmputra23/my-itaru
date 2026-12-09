"""Tulis audit trail (ADR-0010-a) dari core-api. `details` hanya ID/kode, tanpa PHI."""

import json
import uuid

from sqlalchemy import Connection, text

from core_api.edge_auth import PatientContext, StaffContext

WEBHOOK_ACTIONS = {
    "patient.create": ("patient.created", "patient"),
    "encounter.create": ("encounter.created", "encounter"),
    "encounter.status": ("encounter.status_changed", "encounter"),
}


def record(
    conn: Connection,
    staff: StaffContext | PatientContext,
    action: str,
    resource: tuple[str, str] | None,
    details: dict[str, object] | None = None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO audit_events (actor_kind, actor_user_id, session_id, action, "
            "resource_type, resource_id, outcome, details) "
            "VALUES (:k, :u, :s, :a, :rt, :rid, 'success', CAST(:d AS jsonb))"
        ),
        {
            # Pasien: actor_user_id = patient_accounts.id (ADR-0036).
            "k": "patient" if isinstance(staff, PatientContext) else "staff",
            "u": staff.account_id if isinstance(staff, PatientContext) else staff.user_id,
            "s": staff.session_id,
            "a": action,
            "rt": resource[0] if resource else None,
            "rid": resource[1] if resource else None,
            "d": json.dumps(details or {}),
        },
    )
    webhook_event = WEBHOOK_ACTIONS.get(action)
    if webhook_event and resource and resource[0] == webhook_event[1]:
        conn.execute(
            text(
                "INSERT INTO webhook_deliveries "
                "(event_id, subscription_id, event_type, resource_type, resource_id) "
                "SELECT :event_id, id, CAST(:event_type AS varchar(64)), "
                ":resource_type, :resource_id "
                "FROM webhook_subscriptions "
                "WHERE is_active AND CAST(:event_type AS varchar(64)) = ANY(events)"
            ),
            {
                "event_id": uuid.uuid4(),
                "event_type": webhook_event[0],
                "resource_type": resource[0],
                "resource_id": uuid.UUID(resource[1]),
            },
        )
