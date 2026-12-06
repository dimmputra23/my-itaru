"""Tindakan ICD-9-CM per kunjungan (domain 02, ADR-0014). Kode tidak masuk audit details."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from core_api import audit
from core_api.clinical_notes import ICD_WRITE, encounter_status, require_active
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import READ, Conn

router = APIRouter(tags=["procedures"])


class ProcedureBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    icd9cm_code: str = Field(min_length=2, max_length=8)
    performed_at: datetime | None = None


class ProcedureView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    icd9cm_code: str
    display: str
    performed_at: datetime
    author_id: uuid.UUID
    created_at: datetime


_SELECT = (
    "SELECT p.id, p.encounter_id, p.icd9cm_code, c.display, p.performed_at, p.author_id, "
    "p.created_at FROM procedures_icd9 p JOIN icd9cm_codes c ON c.code = p.icd9cm_code"
)


@router.post("/api/v1/encounters/{encounter_id}/procedures", status_code=status.HTTP_201_CREATED)
def add_procedure(
    encounter_id: uuid.UUID, body: ProcedureBody, staff: Staff, conn: Conn
) -> ProcedureView:
    staff.require_any(ICD_WRITE)
    require_active(conn, encounter_id)
    active = conn.execute(
        text("SELECT 1 FROM icd9cm_codes WHERE code = :c AND is_active"), {"c": body.icd9cm_code}
    ).scalar_one_or_none()
    if active is None:
        raise ApiError(422, "UNKNOWN_ICD9CM", "Kode ICD-9-CM tidak ada atau nonaktif di master.")
    performed_at = body.performed_at
    if performed_at is not None:
        if performed_at.tzinfo is None:
            raise ApiError(
                422, "INVALID_PERFORMED_AT", "Waktu tindakan wajib menyertakan zona waktu."
            )
        started = conn.execute(
            text("SELECT started_at FROM encounters WHERE id = :e"), {"e": encounter_id}
        ).scalar_one()
        if not started <= performed_at <= datetime.now(UTC):
            raise ApiError(
                422,
                "INVALID_PERFORMED_AT",
                "Waktu tindakan harus di antara awal kunjungan dan sekarang.",
            )
    new_id = conn.execute(
        text(
            "INSERT INTO procedures_icd9 (encounter_id, icd9cm_code, performed_at, author_id) "
            "VALUES (:e, :c, coalesce(:at, now()), :by) RETURNING id"
        ),
        {"e": encounter_id, "c": body.icd9cm_code, "at": performed_at, "by": staff.user_id},
    ).scalar_one()
    audit.record(conn, staff, "procedure.add", ("procedure", str(new_id)))
    row = conn.execute(text(f"{_SELECT} WHERE p.id = :id"), {"id": new_id}).mappings().one()
    return ProcedureView(**dict(row))


@router.delete("/api/v1/procedures/{procedure_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_procedure(procedure_id: uuid.UUID, staff: Staff, conn: Conn) -> Response:
    staff.require_any(ICD_WRITE)
    encounter_id = conn.execute(
        text("SELECT encounter_id FROM procedures_icd9 WHERE id = :id"), {"id": procedure_id}
    ).scalar_one_or_none()
    if encounter_id is None:
        raise ApiError(404, "PROCEDURE_NOT_FOUND", "Tindakan tidak ditemukan.")
    require_active(conn, encounter_id)
    conn.execute(text("DELETE FROM procedures_icd9 WHERE id = :id"), {"id": procedure_id})
    audit.record(conn, staff, "procedure.remove", ("procedure", str(procedure_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/v1/encounters/{encounter_id}/procedures")
def list_procedures(
    encounter_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[ProcedureView]]:
    staff.require_any(READ)
    encounter_status(conn, encounter_id)
    rows = (
        conn.execute(
            text(f"{_SELECT} WHERE p.encounter_id = :e ORDER BY p.performed_at, p.id"),
            {"e": encounter_id},
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "procedure.list", ("encounter", str(encounter_id)), {"returned": len(rows)}
    )
    return {"procedures": [ProcedureView(**dict(r)) for r in rows]}
