"""CPPT lintas profesi (domain 02, ADR-0014). Entri terkunci sejak dibuat; koreksi lewat addendum.

Verifikasi DPJP: dokter (`rme.soap.write`), bukan penulis entri, dan bila kunjungan punya
DPJP tercatat, hanya DPJP itu. Isi entri tidak masuk audit details.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit
from core_api.clinical_notes import MAX_FIELD_CHARS, SOAP_WRITE, OptionalText, encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import READ, Conn

CPPT_WRITE = "rme.cppt.write"
Profession = Literal["dokter", "perawat", "bidan", "apoteker", "gizi", "rehab", "lainnya"]

router = APIRouter(tags=["cppt"])


class CpptContent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subjective: str | None = OptionalText
    objective: str | None = OptionalText
    assessment: str | None = OptionalText
    plan: str | None = OptionalText
    instruction: str | None = Field(default=None, max_length=MAX_FIELD_CHARS)

    @model_validator(mode="after")
    def not_empty(self) -> "CpptContent":
        if not any((self.subjective, self.objective, self.assessment, self.plan)):
            raise ValueError("minimal satu bagian S/O/A/P diisi")
        return self

    def params(self) -> dict[str, str | None]:
        return {
            "s": self.subjective or None,
            "o": self.objective or None,
            "a": self.assessment or None,
            "p": self.plan or None,
            "i": self.instruction or None,
        }


class CpptCreate(CpptContent):
    profession: Profession


class CpptView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    author_id: uuid.UUID
    profession: str
    subjective: str | None
    objective: str | None
    assessment: str | None
    plan: str | None
    instruction: str | None
    amends_id: uuid.UUID | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    created_at: datetime


_COLUMNS = (
    "id, encounter_id, author_id, profession, subjective, objective, assessment, plan, "
    "instruction, amends_id, verified_by, verified_at, created_at"
)
_INSERT = (
    "INSERT INTO cppt_entries (encounter_id, author_id, profession, subjective, objective, "  # noqa: S608 - konstan
    "assessment, plan, instruction, amends_id) "
    f"VALUES (:e, :by, :prof, :s, :o, :a, :p, :i, :amends) RETURNING {_COLUMNS}"
)


def _view(row: RowMapping) -> CpptView:
    return CpptView(**dict(row))


def _load(conn: Connection, entry_id: uuid.UUID, lock: bool = False) -> RowMapping:
    sql = f"SELECT {_COLUMNS} FROM cppt_entries WHERE id = :id"  # noqa: S608 - konstan
    row = (
        conn.execute(text(sql + (" FOR UPDATE" if lock else "")), {"id": entry_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "CPPT_NOT_FOUND", "Entri CPPT tidak ditemukan.")
    return row


@router.post("/api/v1/encounters/{encounter_id}/cppt", status_code=status.HTTP_201_CREATED)
def create_cppt(encounter_id: uuid.UUID, body: CpptCreate, staff: Staff, conn: Conn) -> CpptView:
    staff.require_any(CPPT_WRITE)
    if encounter_status(conn, encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    row = (
        conn.execute(
            text(_INSERT),
            {
                "e": encounter_id,
                "by": staff.user_id,
                "prof": body.profession,
                "amends": None,
                **body.params(),
            },
        )
        .mappings()
        .one()
    )
    audit.record(
        conn, staff, "cppt.create", ("cppt_entry", str(row["id"])), {"profession": body.profession}
    )
    return _view(row)


@router.post("/api/v1/cppt/{entry_id}/verify")
def verify_cppt(entry_id: uuid.UUID, staff: Staff, conn: Conn) -> CpptView:
    staff.require_any(SOAP_WRITE)
    row = _load(conn, entry_id, lock=True)
    if row["verified_by"] is not None:
        raise ApiError(409, "ALREADY_VERIFIED", "Entri CPPT sudah diverifikasi.")
    if row["author_id"] == staff.user_id:
        raise ApiError(409, "SELF_VERIFY", "Penulis tidak dapat memverifikasi entrinya sendiri.")
    dpjp = conn.execute(
        text("SELECT practitioner_id FROM encounters WHERE id = :e"), {"e": row["encounter_id"]}
    ).scalar_one()
    if dpjp is not None and dpjp != staff.user_id:
        raise ApiError(403, "NOT_DPJP", "Hanya DPJP kunjungan ini yang dapat memverifikasi.")
    updated = (
        conn.execute(
            text(
                "UPDATE cppt_entries SET verified_by = :by, verified_at = now() "  # noqa: S608 - konstan
                f"WHERE id = :id RETURNING {_COLUMNS}"
            ),
            {"by": staff.user_id, "id": entry_id},
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "cppt.verify", ("cppt_entry", str(entry_id)))
    return _view(updated)


@router.post("/api/v1/cppt/{entry_id}/addenda", status_code=status.HTTP_201_CREATED)
def add_cppt_addendum(entry_id: uuid.UUID, body: CpptCreate, staff: Staff, conn: Conn) -> CpptView:
    staff.require_any(CPPT_WRITE)
    target = _load(conn, entry_id)
    root_id = target["amends_id"] or target["id"]
    row = (
        conn.execute(
            text(_INSERT),
            {
                "e": target["encounter_id"],
                "by": staff.user_id,
                "prof": body.profession,
                "amends": root_id,
                **body.params(),
            },
        )
        .mappings()
        .one()
    )
    audit.record(
        conn, staff, "cppt.addendum", ("cppt_entry", str(row["id"])), {"amends_id": str(root_id)}
    )
    return _view(row)


@router.get("/api/v1/encounters/{encounter_id}/cppt")
def list_cppt(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> dict[str, list[CpptView]]:
    staff.require_any(READ)
    encounter_status(conn, encounter_id)
    rows = (
        conn.execute(
            text(
                f"SELECT {_COLUMNS} FROM cppt_entries WHERE encounter_id = :e "  # noqa: S608 - konstan
                "ORDER BY created_at, id"
            ),
            {"e": encounter_id},
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "cppt.list", ("encounter", str(encounter_id)), {"returned": len(rows)}
    )
    return {"cppt_entries": [_view(r) for r in rows]}
