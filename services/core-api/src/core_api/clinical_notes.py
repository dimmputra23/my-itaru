"""SOAP dan diagnosis ICD-10 per kunjungan (domain 02, ADR-0014).

Draf SOAP hanya bisa diubah penulisnya selama kunjungan `in-progress`. Setelah dikunci,
perubahan hanya lewat addendum. Isi catatan dan kode diagnosis tidak masuk audit details.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import READ, Conn

SOAP_WRITE = "rme.soap.write"
ICD_WRITE = "rme.icd.write"
MAX_FIELD_CHARS = 20_000

router = APIRouter(tags=["clinical-notes"])

OptionalText = Field(default=None, max_length=MAX_FIELD_CHARS)


class SoapBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subjective: str | None = OptionalText
    objective: str | None = OptionalText
    assessment: str | None = OptionalText
    plan: str | None = OptionalText

    @model_validator(mode="after")
    def not_empty(self) -> "SoapBody":
        if not any((self.subjective, self.objective, self.assessment, self.plan)):
            raise ValueError("minimal satu bagian SOAP diisi")
        return self

    def params(self) -> dict[str, str | None]:
        return {
            "s": self.subjective or None,
            "o": self.objective or None,
            "a": self.assessment or None,
            "p": self.plan or None,
        }


class SoapView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    author_id: uuid.UUID
    subjective: str | None
    objective: str | None
    assessment: str | None
    plan: str | None
    amends_id: uuid.UUID | None
    locked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DiagnosisBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    icd10_code: str = Field(min_length=3, max_length=8)
    rank: Literal["primary", "secondary"]


class DiagnosisView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    icd10_code: str
    display: str
    rank: str
    author_id: uuid.UUID
    created_at: datetime


_SOAP_COLUMNS = (
    "id, encounter_id, author_id, subjective, objective, assessment, plan, amends_id, "
    "locked_at, created_at, updated_at"
)


def _soap(row: RowMapping) -> SoapView:
    return SoapView(**dict(row))


def encounter_status(conn: Connection, encounter_id: uuid.UUID) -> str:
    # FOR SHARE: kunjungan tidak bisa diselesaikan bersamaan dengan penulisan catatan.
    current = conn.execute(
        text("SELECT status FROM encounters WHERE id = :id FOR SHARE"), {"id": encounter_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
    return current


def require_active(conn: Connection, encounter_id: uuid.UUID) -> None:
    if encounter_status(conn, encounter_id) != "in-progress":
        raise ApiError(
            409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan harus berstatus sedang diperiksa (in-progress)."
        )


def _load_soap(conn: Connection, note_id: uuid.UUID, lock: bool = False) -> RowMapping:
    sql = f"SELECT {_SOAP_COLUMNS} FROM soap_notes WHERE id = :id"  # noqa: S608 - konstan
    row = (
        conn.execute(text(sql + (" FOR UPDATE" if lock else "")), {"id": note_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "SOAP_NOT_FOUND", "Catatan SOAP tidak ditemukan.")
    return row


def _editable_draft(conn: Connection, note_id: uuid.UUID, author: uuid.UUID) -> RowMapping:
    row = _load_soap(conn, note_id, lock=True)
    if row["author_id"] != author:
        raise ApiError(403, "NOT_AUTHOR", "Hanya penulis yang dapat mengubah draf ini.")
    if row["locked_at"] is not None:
        raise ApiError(409, "SOAP_LOCKED", "Catatan sudah dikunci; gunakan addendum.")
    require_active(conn, row["encounter_id"])
    return row


def lock_drafts(conn: Connection, encounter_id: uuid.UUID) -> int:
    """Dipanggil saat kunjungan selesai/batal: semua draf ikut terkunci."""
    return conn.execute(
        text(
            "UPDATE soap_notes SET locked_at = now() WHERE encounter_id = :e AND locked_at IS NULL"
        ),
        {"e": encounter_id},
    ).rowcount


# ---------- SOAP ----------


@router.post("/api/v1/encounters/{encounter_id}/soap", status_code=status.HTTP_201_CREATED)
def create_soap(encounter_id: uuid.UUID, body: SoapBody, staff: Staff, conn: Conn) -> SoapView:
    staff.require_any(SOAP_WRITE)
    require_active(conn, encounter_id)
    row = (
        conn.execute(
            text(
                "INSERT INTO soap_notes (encounter_id, author_id, subjective, objective, "  # noqa: S608 - konstan
                f"assessment, plan) VALUES (:e, :by, :s, :o, :a, :p) RETURNING {_SOAP_COLUMNS}"
            ),
            {"e": encounter_id, "by": staff.user_id, **body.params()},
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "soap.create", ("soap_note", str(row["id"])))
    return _soap(row)


@router.put("/api/v1/soap-notes/{note_id}")
def update_soap(note_id: uuid.UUID, body: SoapBody, staff: Staff, conn: Conn) -> SoapView:
    staff.require_any(SOAP_WRITE)
    _editable_draft(conn, note_id, staff.user_id)
    row = (
        conn.execute(
            text(
                "UPDATE soap_notes SET subjective = :s, objective = :o, assessment = :a, "  # noqa: S608 - konstan
                f"plan = :p, updated_at = now() WHERE id = :id RETURNING {_SOAP_COLUMNS}"
            ),
            {"id": note_id, **body.params()},
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "soap.update", ("soap_note", str(note_id)))
    return _soap(row)


@router.post("/api/v1/soap-notes/{note_id}/lock")
def lock_soap(note_id: uuid.UUID, staff: Staff, conn: Conn) -> SoapView:
    staff.require_any(SOAP_WRITE)
    _editable_draft(conn, note_id, staff.user_id)
    row = (
        conn.execute(
            text(
                "UPDATE soap_notes SET locked_at = now() WHERE id = :id "  # noqa: S608 - konstan
                f"RETURNING {_SOAP_COLUMNS}"
            ),
            {"id": note_id},
        )
        .mappings()
        .one()
    )
    audit.record(conn, staff, "soap.lock", ("soap_note", str(note_id)))
    return _soap(row)


@router.post("/api/v1/soap-notes/{note_id}/addenda", status_code=status.HTTP_201_CREATED)
def add_addendum(note_id: uuid.UUID, body: SoapBody, staff: Staff, conn: Conn) -> SoapView:
    staff.require_any(SOAP_WRITE)
    target = _load_soap(conn, note_id)
    root_id = target["amends_id"] or target["id"]
    root = target if root_id == target["id"] else _load_soap(conn, root_id)
    if root["locked_at"] is None:
        raise ApiError(409, "SOAP_NOT_LOCKED", "Draf belum dikunci; ubah draf secara langsung.")
    row = (
        conn.execute(
            text(
                "INSERT INTO soap_notes (encounter_id, author_id, subjective, objective, "  # noqa: S608 - konstan
                "assessment, plan, amends_id, locked_at) "
                f"VALUES (:e, :by, :s, :o, :a, :p, :root, now()) RETURNING {_SOAP_COLUMNS}"
            ),
            {"e": root["encounter_id"], "by": staff.user_id, "root": root_id, **body.params()},
        )
        .mappings()
        .one()
    )
    audit.record(
        conn, staff, "soap.addendum", ("soap_note", str(row["id"])), {"amends_id": str(root_id)}
    )
    return _soap(row)


@router.get("/api/v1/encounters/{encounter_id}/soap")
def list_soap(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> dict[str, list[SoapView]]:
    staff.require_any(READ)
    encounter_status(conn, encounter_id)
    rows = (
        conn.execute(
            text(
                f"SELECT {_SOAP_COLUMNS} FROM soap_notes WHERE encounter_id = :e "  # noqa: S608 - konstan
                "ORDER BY created_at, id"
            ),
            {"e": encounter_id},
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "soap.list", ("encounter", str(encounter_id)), {"returned": len(rows)}
    )
    return {"soap_notes": [_soap(r) for r in rows]}


# ---------- Diagnosis ICD-10 ----------

_DX_SELECT = (
    "SELECT d.id, d.encounter_id, d.icd10_code, c.display, d.rank, d.author_id, d.created_at "
    "FROM diagnoses_icd10 d JOIN icd10_codes c ON c.code = d.icd10_code"
)


@router.post("/api/v1/encounters/{encounter_id}/diagnoses", status_code=status.HTTP_201_CREATED)
def add_diagnosis(
    encounter_id: uuid.UUID, body: DiagnosisBody, staff: Staff, conn: Conn
) -> DiagnosisView:
    staff.require_any(ICD_WRITE)
    require_active(conn, encounter_id)
    code = body.icd10_code.upper()
    active = conn.execute(
        text("SELECT 1 FROM icd10_codes WHERE code = :c AND is_active"), {"c": code}
    ).scalar_one_or_none()
    if active is None:
        raise ApiError(422, "UNKNOWN_ICD10", "Kode ICD-10 tidak ada atau nonaktif di master.")
    sp = conn.begin_nested()
    try:
        new_id = conn.execute(
            text(
                "INSERT INTO diagnoses_icd10 (encounter_id, icd10_code, rank, author_id) "
                "VALUES (:e, :c, :r, :by) RETURNING id"
            ),
            {"e": encounter_id, "c": code, "r": body.rank, "by": staff.user_id},
        ).scalar_one()
    except IntegrityError as exc:
        sp.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_diagnoses_icd10_one_primary":
            raise ApiError(
                409, "PRIMARY_EXISTS", "Kunjungan ini sudah punya diagnosis utama."
            ) from None
        if constraint == "uq_diagnoses_icd10_encounter_code":
            raise ApiError(
                409, "DIAGNOSIS_EXISTS", "Kode ini sudah tercatat di kunjungan."
            ) from None
        raise
    sp.commit()
    audit.record(conn, staff, "diagnosis.add", ("diagnosis", str(new_id)), {"rank": body.rank})
    row = conn.execute(text(f"{_DX_SELECT} WHERE d.id = :id"), {"id": new_id}).mappings().one()
    return DiagnosisView(**dict(row))


@router.delete("/api/v1/diagnoses/{diagnosis_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_diagnosis(diagnosis_id: uuid.UUID, staff: Staff, conn: Conn) -> Response:
    staff.require_any(ICD_WRITE)
    encounter_id = conn.execute(
        text("SELECT encounter_id FROM diagnoses_icd10 WHERE id = :id"), {"id": diagnosis_id}
    ).scalar_one_or_none()
    if encounter_id is None:
        raise ApiError(404, "DIAGNOSIS_NOT_FOUND", "Diagnosis tidak ditemukan.")
    require_active(conn, encounter_id)
    conn.execute(text("DELETE FROM diagnoses_icd10 WHERE id = :id"), {"id": diagnosis_id})
    audit.record(conn, staff, "diagnosis.remove", ("diagnosis", str(diagnosis_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/v1/encounters/{encounter_id}/diagnoses")
def list_diagnoses(
    encounter_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[DiagnosisView]]:
    staff.require_any(READ)
    encounter_status(conn, encounter_id)
    rows = (
        conn.execute(
            text(f"{_DX_SELECT} WHERE d.encounter_id = :e ORDER BY d.rank, d.created_at"),
            {"e": encounter_id},
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "diagnosis.list", ("encounter", str(encounter_id)), {"returned": len(rows)}
    )
    return {"diagnoses": [DiagnosisView(**dict(r)) for r in rows]}
