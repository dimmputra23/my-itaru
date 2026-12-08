"""Domain 19 Clinical Pathway (ADR-0032): templat, langkah per hari rawat, varians per kunjungan.

Templat dibuat beserta langkahnya (`pathway.template.manage`) dan isinya beku; revisi = templat
baru, yang lama dinonaktifkan. PPA (`rme.cppt.write`) mencatat hasil tiap langkah pada kunjungan
aktif: tercapai atau varians (jenis + alasan wajib). Satu templat per kunjungan, ditentukan oleh
catatan pertama di bawah kunci baris kunjungan. Catatan append-only. Audit hanya id/flag; alasan
varians tidak diaudit, kode ICD templat tidak pernah dikaitkan ke pasien di audit.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.models.masterdata import ICD10_PATTERN
from core_api.models.pathway import PATHWAY_CODE_PATTERN
from core_api.patients import READ, Conn

TEMPLATE = "pathway.template.manage"
RECORD = "rme.cppt.write"
PATHWAY_READ = (READ, RECORD, TEMPLATE)
ACTIVE_ENCOUNTER = ("arrived", "in-progress")

router = APIRouter(tags=["pathway"])

StepCategory = Literal[
    "asesmen",
    "laboratorium",
    "radiologi",
    "konsultasi",
    "tindakan",
    "obat",
    "nutrisi",
    "mobilisasi",
    "edukasi",
    "rencana_pulang",
]
Outcome = Literal["achieved", "variance"]
VarianceKind = Literal["pasien", "klinisi", "sistem"]


# ---------- view ----------


class PathwayStepView(BaseModel):
    id: uuid.UUID
    day_no: int
    seq: int
    category: str
    activity: str


class PathwayTemplateView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    icd10_code: str | None
    los_days: int
    is_active: bool
    step_count: int
    created_at: datetime


class PathwayTemplateDetail(BaseModel):
    template: PathwayTemplateView
    steps: list[PathwayStepView]


class PathwayRecordView(BaseModel):
    id: uuid.UUID
    step_id: uuid.UUID
    outcome: str
    variance_kind: str | None
    reason: str | None
    recorded_at: datetime
    recorded_by_name: str


class EncounterPathwayView(BaseModel):
    """Pathway kunjungan; `template` null bila belum ada catatan."""

    template: PathwayTemplateView | None
    steps: list[PathwayStepView]
    records: list[PathwayRecordView]


_TEMPLATE_SELECT = (
    "SELECT t.id, t.code, t.name, t.icd10_code, t.los_days, t.is_active, t.created_at, "
    "(SELECT count(*) FROM pathway_steps s WHERE s.template_id = t.id) AS step_count "
    "FROM pathway_templates t"
)
_STEP_SELECT = (
    "SELECT id, day_no, seq, category, activity FROM pathway_steps "
    "WHERE template_id = :id ORDER BY day_no, seq"
)


def _template_view(conn: Connection, template_id: uuid.UUID) -> PathwayTemplateView:
    row = (
        conn.execute(text(f"{_TEMPLATE_SELECT} WHERE t.id = :id"), {"id": template_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "PATHWAY_TEMPLATE_NOT_FOUND", "Templat clinical pathway tidak ada.")
    return PathwayTemplateView(**dict(row))


def _steps(conn: Connection, template_id: uuid.UUID) -> list[PathwayStepView]:
    rows = conn.execute(text(_STEP_SELECT), {"id": template_id}).mappings()
    return [PathwayStepView(**dict(r)) for r in rows]


# ---------- templat ----------


class PathwayStepInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    day_no: int = Field(ge=1, le=60)
    category: StepCategory
    activity: str = Field(min_length=1, max_length=300)


class PathwayTemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(pattern=PATHWAY_CODE_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    icd10_code: str | None = Field(default=None, pattern=ICD10_PATTERN)
    los_days: int = Field(ge=1, le=60)
    steps: list[PathwayStepInput] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def steps_within_los(self) -> "PathwayTemplateCreate":
        if any(s.day_no > self.los_days for s in self.steps):
            raise ValueError("Hari langkah melebihi lama rawat templat.")
        return self


class PathwayTemplateStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


@router.post("/api/v1/pathways/templates", status_code=status.HTTP_201_CREATED)
def create_pathway_template(
    body: PathwayTemplateCreate, staff: Staff, conn: Conn
) -> PathwayTemplateDetail:
    """Templat baru beserta langkahnya; urutan dalam satu hari mengikuti urutan input."""
    staff.require_any(TEMPLATE)
    if (
        body.icd10_code
        and not conn.execute(
            text("SELECT 1 FROM icd10_codes WHERE code = :c AND is_active"), {"c": body.icd10_code}
        ).first()
    ):
        raise ApiError(422, "ICD10_UNKNOWN", "Kode ICD-10 tidak ada atau tidak aktif.")
    try:
        with conn.begin_nested():
            template_id = conn.execute(
                text(
                    "INSERT INTO pathway_templates (code, name, icd10_code, los_days, created_by) "
                    "VALUES (:c, :n, :i, :l, :by) RETURNING id"
                ),
                {
                    "c": body.code,
                    "n": body.name,
                    "i": body.icd10_code,
                    "l": body.los_days,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "PATHWAY_CODE_EXISTS", "Kode templat sudah dipakai.") from exc
    seq: dict[int, int] = {}
    rows = []
    for s in body.steps:
        seq[s.day_no] = seq.get(s.day_no, 0) + 1
        rows.append(
            {
                "t": template_id,
                "d": s.day_no,
                "q": seq[s.day_no],
                "c": s.category,
                "a": s.activity,
            }
        )
    conn.execute(
        text(
            "INSERT INTO pathway_steps (template_id, day_no, seq, category, activity) "
            "VALUES (:t, :d, :q, :c, :a)"
        ),
        rows,
    )
    audit.record(
        conn,
        staff,
        "pathway.template.create",
        ("pathway_template", str(template_id)),
        {"steps": len(rows)},
    )
    return PathwayTemplateDetail(
        template=_template_view(conn, template_id), steps=_steps(conn, template_id)
    )


@router.post("/api/v1/pathways/templates/{template_id}/status")
def set_pathway_template_status(
    template_id: uuid.UUID, body: PathwayTemplateStatus, staff: Staff, conn: Conn
) -> PathwayTemplateView:
    """Aktif/nonaktifkan templat; templat nonaktif tidak bisa dipakai kunjungan baru."""
    staff.require_any(TEMPLATE)
    updated = conn.execute(
        text("UPDATE pathway_templates SET is_active = :a WHERE id = :id"),
        {"a": body.is_active, "id": template_id},
    ).rowcount
    if not updated:
        raise ApiError(404, "PATHWAY_TEMPLATE_NOT_FOUND", "Templat clinical pathway tidak ada.")
    audit.record(
        conn,
        staff,
        "pathway.template.status",
        ("pathway_template", str(template_id)),
        {"is_active": body.is_active},
    )
    return _template_view(conn, template_id)


@router.get("/api/v1/pathways/templates")
def list_pathway_templates(
    staff: Staff,
    conn: Conn,
    active: Annotated[bool | None, Query()] = True,
) -> list[PathwayTemplateView]:
    """Daftar templat (default aktif saja; `active` kosong = semua), urut kode."""
    staff.require_any(*PATHWAY_READ)
    rows = conn.execute(
        text(
            f"{_TEMPLATE_SELECT} WHERE CAST(:a AS boolean) IS NULL "  # noqa: S608 - konstan
            "OR t.is_active = :a ORDER BY t.code"
        ),
        {"a": active},
    ).mappings()
    return [PathwayTemplateView(**dict(r)) for r in rows]


@router.get("/api/v1/pathways/templates/{template_id}")
def get_pathway_template(template_id: uuid.UUID, staff: Staff, conn: Conn) -> PathwayTemplateDetail:
    """Templat beserta langkah urut hari & urutan."""
    staff.require_any(*PATHWAY_READ)
    return PathwayTemplateDetail(
        template=_template_view(conn, template_id), steps=_steps(conn, template_id)
    )


# ---------- kunjungan ----------


class PathwayRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    step_id: uuid.UUID
    outcome: Outcome
    variance_kind: VarianceKind | None = None
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def variance_needs_reason(self) -> "PathwayRecordCreate":
        if self.outcome == "variance" and not (self.variance_kind and self.reason):
            raise ValueError("Varians wajib jenis dan alasan.")
        if self.outcome == "achieved" and (self.variance_kind or self.reason):
            raise ValueError("Langkah tercapai tidak memakai jenis/alasan varians.")
        return self


def _encounter_template(conn: Connection, encounter_id: uuid.UUID) -> uuid.UUID | None:
    return conn.execute(
        text("SELECT template_id FROM pathway_variances WHERE encounter_id = :e LIMIT 1"),
        {"e": encounter_id},
    ).scalar_one_or_none()


@router.get("/api/v1/encounters/{encounter_id}/pathway")
def encounter_pathway(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> EncounterPathwayView:
    """Pathway kunjungan beserta langkah dan catatan hasil (urut hari/urutan)."""
    staff.require_any(*PATHWAY_READ)
    encounter_status(conn, encounter_id)
    template_id = _encounter_template(conn, encounter_id)
    if template_id is None:
        return EncounterPathwayView(template=None, steps=[], records=[])
    records = conn.execute(
        text(
            "SELECT v.id, v.step_id, v.outcome, v.variance_kind, v.reason, v.recorded_at, "
            "u.full_name AS recorded_by_name FROM pathway_variances v "
            "JOIN staff_users u ON u.id = v.recorded_by WHERE v.encounter_id = :e "
            "ORDER BY v.recorded_at"
        ),
        {"e": encounter_id},
    ).mappings()
    return EncounterPathwayView(
        template=_template_view(conn, template_id),
        steps=_steps(conn, template_id),
        records=[PathwayRecordView(**dict(r)) for r in records],
    )


@router.post("/api/v1/encounters/{encounter_id}/pathway/records", status_code=201)
def record_pathway_step(
    encounter_id: uuid.UUID, body: PathwayRecordCreate, staff: Staff, conn: Conn
) -> EncounterPathwayView:
    """Catat hasil satu langkah; catatan pertama menetapkan templat kunjungan."""
    staff.require_any(RECORD)
    # Kunci kunjungan (sebelum FOR SHARE, cegah deadlock) agar dua catatan pertama tidak
    # memilih templat berbeda.
    conn.execute(text("SELECT 1 FROM encounters WHERE id = :e FOR UPDATE"), {"e": encounter_id})
    if encounter_status(conn, encounter_id) not in ACTIVE_ENCOUNTER:
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    step = conn.execute(
        text(
            "SELECT s.template_id, t.is_active FROM pathway_steps s "
            "JOIN pathway_templates t ON t.id = s.template_id WHERE s.id = :s"
        ),
        {"s": body.step_id},
    ).one_or_none()
    if step is None:
        raise ApiError(404, "PATHWAY_STEP_NOT_FOUND", "Langkah clinical pathway tidak ada.")
    current = _encounter_template(conn, encounter_id)
    if current is None and not step.is_active:
        raise ApiError(409, "PATHWAY_TEMPLATE_INACTIVE", "Templat sudah nonaktif.")
    if current is not None and current != step.template_id:
        raise ApiError(
            409, "PATHWAY_TEMPLATE_MISMATCH", "Kunjungan sudah memakai templat pathway lain."
        )
    try:
        with conn.begin_nested():
            record_id = conn.execute(
                text(
                    "INSERT INTO pathway_variances (encounter_id, template_id, step_id, outcome, "
                    "variance_kind, reason, recorded_by, recorded_at) "
                    "VALUES (:e, :t, :s, :o, :k, :r, :by, :at) RETURNING id"
                ),
                {
                    "e": encounter_id,
                    "t": step.template_id,
                    "s": body.step_id,
                    "o": body.outcome,
                    "k": body.variance_kind,
                    "r": body.reason,
                    "by": staff.user_id,
                    "at": datetime.now(UTC),
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "PATHWAY_STEP_RECORDED", "Langkah ini sudah dicatat.") from exc
    audit.record(
        conn,
        staff,
        "pathway.step.record",
        ("pathway_variance", str(record_id)),
        {"outcome": body.outcome, "variance_kind": body.variance_kind},
    )
    return encounter_pathway(encounter_id, staff, conn)
