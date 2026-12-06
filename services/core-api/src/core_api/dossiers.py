"""Complete Clinical Dossier per kunjungan (domain 02, ADR-0015).

Draf hanya bisa diubah penulisnya selama kunjungan `arrived`/`in-progress`. Final = terkunci
(trigger DB); koreksi lewat addendum versi lengkap. Skor dihitung server dari definisi form.
Isi form dan skor tidak masuk audit details.
"""

import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, RowMapping, text

from core_api import audit
from core_api.clinical_notes import encounter_status
from core_api.dossier_forms import (
    FORMS,
    DossierError,
    Form,
    band_label,
    catalog,
    compute,
    missing_required,
    validate,
)
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import READ, Conn

FORM_CODE = r"^[a-z][a-z0-9_]{2,39}$"

router = APIRouter(tags=["dossiers"])


class DossierData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: dict[str, Any]


class DossierCreate(DossierData):
    form_code: str = Field(pattern=FORM_CODE)


class DossierView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    form_code: str
    definition_version: int
    data: dict[str, Any]
    score: float | None
    score_band: str | None
    score_label: str | None
    missing_required: list[str]
    author_id: uuid.UUID
    amends_id: uuid.UUID | None
    finalized_at: datetime | None
    created_at: datetime
    updated_at: datetime


_COLUMNS = (
    "id, encounter_id, form_code, definition_version, data, score, score_band, author_id, "
    "amends_id, finalized_at, created_at, updated_at"
)


def _form(code: str) -> Form:
    form = FORMS.get(code)
    if form is None:
        raise ApiError(422, "UNKNOWN_FORM", "Kode form dossier tidak dikenal.")
    return form


def _prepare(form: Form, raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Kembalikan (isian ternormalisasi, parameter SQL)."""
    try:
        data = validate(form, raw)
    except DossierError as e:
        # e.field hanya kode dari definisi (kunci asing tidak dipantulkan), bukan nilai isian.
        raise ApiError(
            422, "INVALID_DOSSIER", f"Isian tidak valid pada field {e.field} ({e.reason})."
        ) from None
    score, band = compute(form, data)
    params = {"d": json.dumps(data, ensure_ascii=False), "v": form.version}
    return data, {**params, "score": score, "band": band}


def _require_complete(form: Form, data: dict[str, Any]) -> None:
    missing = missing_required(form, data)
    if missing:
        raise ApiError(
            422, "DOSSIER_INCOMPLETE", "Field wajib belum diisi: " + ", ".join(missing) + "."
        )


def _view(row: RowMapping) -> DossierView:
    d = dict(row)
    form = FORMS.get(d["form_code"])
    d["score"] = None if d["score"] is None else float(d["score"])
    d["score_label"] = band_label(form, d["score_band"]) if form else None
    d["missing_required"] = missing_required(form, d["data"]) if form else []
    return DossierView(**d)


def _require_open(conn: Connection, encounter_id: uuid.UUID) -> None:
    if encounter_status(conn, encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah ditutup; gunakan addendum.")


def _load(conn: Connection, dossier_id: uuid.UUID, lock: bool = False) -> RowMapping:
    sql = f"SELECT {_COLUMNS} FROM clinical_dossiers WHERE id = :id"  # noqa: S608 - konstan
    row = (
        conn.execute(text(sql + (" FOR UPDATE" if lock else "")), {"id": dossier_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "DOSSIER_NOT_FOUND", "Form dossier tidak ditemukan.")
    return row


def _editable(conn: Connection, staff: Staff, dossier_id: uuid.UUID) -> tuple[RowMapping, Form]:
    row = _load(conn, dossier_id, lock=True)
    form = _form(row["form_code"])
    staff.require_any(*form.write)
    if row["author_id"] != staff.user_id:
        raise ApiError(403, "NOT_AUTHOR", "Hanya penulis yang dapat mengubah draf ini.")
    if row["finalized_at"] is not None:
        raise ApiError(409, "DOSSIER_FINAL", "Form sudah final; gunakan addendum.")
    _require_open(conn, row["encounter_id"])
    return row, form


def finalize_drafts(conn: Connection, encounter_id: uuid.UUID) -> int:
    """Saat kunjungan selesai/batal: draf dikunci apa adanya; kekurangan tetap tercatat."""
    return conn.execute(
        text(
            "UPDATE clinical_dossiers SET finalized_at = now() "
            "WHERE encounter_id = :e AND finalized_at IS NULL"
        ),
        {"e": encounter_id},
    ).rowcount


@router.get("/api/v1/dossier-forms")
def list_forms(staff: Staff) -> dict[str, list[dict[str, Any]]]:
    # Definisi bukan PHI; cukup identitas staf yang sah.
    del staff
    return {"forms": catalog()}


@router.post("/api/v1/encounters/{encounter_id}/dossiers", status_code=status.HTTP_201_CREATED)
def create_dossier(
    encounter_id: uuid.UUID, body: DossierCreate, staff: Staff, conn: Conn
) -> DossierView:
    form = _form(body.form_code)
    staff.require_any(*form.write)
    _require_open(conn, encounter_id)
    _, p = _prepare(form, body.data)
    row = (
        conn.execute(
            text(
                "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, "  # noqa: S608 - konstan
                "data, score, score_band, author_id) "
                "VALUES (:e, :f, :v, CAST(:d AS jsonb), :score, :band, :by) "
                f"RETURNING {_COLUMNS}"
            ),
            {"e": encounter_id, "f": form.code, "by": staff.user_id, **p},
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        staff,
        "dossier.create",
        ("clinical_dossier", str(row["id"])),
        {"form_code": form.code},
    )
    return _view(row)


@router.put("/api/v1/dossiers/{dossier_id}")
def update_dossier(
    dossier_id: uuid.UUID, body: DossierData, staff: Staff, conn: Conn
) -> DossierView:
    _, form = _editable(conn, staff, dossier_id)
    _, p = _prepare(form, body.data)
    row = (
        conn.execute(
            text(
                "UPDATE clinical_dossiers SET data = CAST(:d AS jsonb), definition_version = :v, "  # noqa: S608 - konstan
                "score = :score, score_band = :band, updated_at = now() "
                f"WHERE id = :id RETURNING {_COLUMNS}"
            ),
            {"id": dossier_id, **p},
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        staff,
        "dossier.update",
        ("clinical_dossier", str(dossier_id)),
        {"form_code": form.code},
    )
    return _view(row)


@router.post("/api/v1/dossiers/{dossier_id}/finalize")
def finalize_dossier(dossier_id: uuid.UUID, staff: Staff, conn: Conn) -> DossierView:
    current, form = _editable(conn, staff, dossier_id)
    _require_complete(form, current["data"])
    row = (
        conn.execute(
            text(
                "UPDATE clinical_dossiers SET finalized_at = now() WHERE id = :id "  # noqa: S608 - konstan
                f"RETURNING {_COLUMNS}"
            ),
            {"id": dossier_id},
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        staff,
        "dossier.finalize",
        ("clinical_dossier", str(dossier_id)),
        {"form_code": form.code},
    )
    return _view(row)


@router.post("/api/v1/dossiers/{dossier_id}/addenda", status_code=status.HTTP_201_CREATED)
def add_addendum(dossier_id: uuid.UUID, body: DossierData, staff: Staff, conn: Conn) -> DossierView:
    target = _load(conn, dossier_id)
    form = _form(target["form_code"])
    staff.require_any(*form.write)
    root_id = target["amends_id"] or target["id"]
    root = target if root_id == target["id"] else _load(conn, root_id)
    if root["finalized_at"] is None:
        raise ApiError(409, "DOSSIER_NOT_FINAL", "Draf belum final; ubah draf secara langsung.")
    data, p = _prepare(form, body.data)
    _require_complete(form, data)
    row = (
        conn.execute(
            text(
                "INSERT INTO clinical_dossiers (encounter_id, form_code, definition_version, "  # noqa: S608 - konstan
                "data, score, score_band, author_id, amends_id, finalized_at) "
                "VALUES (:e, :f, :v, CAST(:d AS jsonb), :score, :band, :by, :root, now()) "
                f"RETURNING {_COLUMNS}"
            ),
            {"e": root["encounter_id"], "f": form.code, "by": staff.user_id, "root": root_id, **p},
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        staff,
        "dossier.addendum",
        ("clinical_dossier", str(row["id"])),
        {"form_code": form.code, "amends_id": str(root_id)},
    )
    return _view(row)


@router.get("/api/v1/encounters/{encounter_id}/dossiers")
def list_dossiers(
    encounter_id: uuid.UUID,
    staff: Staff,
    conn: Conn,
    form_code: str | None = Query(default=None, pattern=FORM_CODE),
) -> dict[str, list[DossierView]]:
    staff.require_any(READ)
    encounter_status(conn, encounter_id)
    rows = (
        conn.execute(
            text(
                f"SELECT {_COLUMNS} FROM clinical_dossiers WHERE encounter_id = :e "  # noqa: S608 - konstan
                "AND (CAST(:f AS text) IS NULL OR form_code = :f) ORDER BY created_at, id"
            ),
            {"e": encounter_id, "f": form_code},
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "dossier.list", ("encounter", str(encounter_id)), {"returned": len(rows)}
    )
    return {"dossiers": [_view(r) for r in rows]}


@router.get("/api/v1/dossiers/{dossier_id}")
def read_dossier(dossier_id: uuid.UUID, staff: Staff, conn: Conn) -> DossierView:
    staff.require_any(READ)
    row = _load(conn, dossier_id)
    audit.record(
        conn,
        staff,
        "dossier.read",
        ("clinical_dossier", str(dossier_id)),
        {"form_code": row["form_code"]},
    )
    return _view(row)
