"""Baca master data untuk UI (ADR-0010-c): poli aktif, pencarian ICD-10 / ICD-9-CM.

Bukan PHI, jadi tidak diaudit. Isi master tetap diimpor lewat CLI `core_api.masterdata`.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from core_api import branch_scope
from core_api.clinical_notes import ICD_WRITE
from core_api.edge_auth import Staff
from core_api.patients import READ, REGISTER, Conn

router = APIRouter(tags=["masterdata"])
MAX_RESULTS = 20


class ClinicView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    bpjs_poli_code: str | None
    branch_id: uuid.UUID | None


class CodeView(BaseModel):
    code: str
    display: str


SearchQ = Annotated[str, Query(min_length=2, max_length=64)]


@router.get("/api/v1/clinics")
def list_clinics(staff: Staff, conn: Conn) -> dict[str, list[ClinicView]]:
    # Kelola jadwal praktik dokter (ADR-0017) juga butuh daftar poli; nama poli bukan PHI.
    staff.require_any(REGISTER, READ, "queue.poli.manage", "hr.employee.manage")
    rows = conn.execute(
        text(
            "SELECT id, code, name, bpjs_poli_code, branch_id FROM clinics "  # noqa: S608 - konstan
            f"WHERE is_active AND {branch_scope.clause('branch_id')} ORDER BY name"
        ),
        {"scope_branch": branch_scope.staff_branch(conn, staff)},
    ).mappings()
    return {"clinics": [ClinicView(**dict(r)) for r in rows]}


def _search(conn: Conn, table: str, q: str) -> list[CodeView]:
    # `table` hanya konstanta dari endpoint di bawah, bukan input pengguna.
    like = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = conn.execute(
        text(
            f"SELECT code, display FROM {table} WHERE is_active "  # noqa: S608 - tabel konstan
            "AND (code ILIKE :prefix OR display ILIKE :inner) "
            "ORDER BY (code ILIKE :prefix) DESC, code LIMIT :n"
        ),
        {"prefix": like + "%", "inner": "%" + like + "%", "n": MAX_RESULTS},
    ).mappings()
    return [CodeView(**dict(r)) for r in rows]


@router.get("/api/v1/icd10")
def search_icd10(q: SearchQ, staff: Staff, conn: Conn) -> dict[str, list[CodeView]]:
    staff.require_any(ICD_WRITE, READ)
    return {"codes": _search(conn, "icd10_codes", q)}


@router.get("/api/v1/icd9cm")
def search_icd9cm(q: SearchQ, staff: Staff, conn: Conn) -> dict[str, list[CodeView]]:
    staff.require_any(ICD_WRITE, READ)
    return {"codes": _search(conn, "icd9cm_codes", q)}
