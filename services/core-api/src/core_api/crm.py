"""Domain 12 Patient Relations / CRM (ADR-0025): keluhan, tindak lanjut, survei kepuasan.

Tulis = `crm.manage`; baca juga `dashboard.executive.read`. Audit hanya id; uraian keluhan,
penyelesaian, catatan tindak lanjut, komentar, dan skor tidak diaudit.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import facility_today
from core_api.patients import Conn

MANAGE = "crm.manage"
CRM_READ = (MANAGE, "dashboard.executive.read")

router = APIRouter(tags=["crm"])
SettingsDep = Annotated[Settings, Depends(get_settings)]

Channel = Literal["langsung", "telepon", "whatsapp", "email", "kotak_saran", "portal"]
Category = Literal[
    "pelayanan_medis", "keperawatan", "administrasi", "fasilitas", "biaya", "farmasi", "lainnya"
]
Severity = Literal["rendah", "sedang", "tinggi"]
ComplaintStatus = Literal["open", "in_progress", "resolved", "closed"]
Purpose = Literal["keluhan", "pasca_rawat", "kontrol", "lainnya"]
Method = Literal["telepon", "whatsapp", "kunjungan", "email"]
FollowupStatus = Literal["planned", "done", "cancelled"]
SurveyChannel = Literal["petugas", "kiosk", "whatsapp", "portal"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _encounter_patient(conn: Connection, encounter_id: uuid.UUID) -> object:
    row = conn.execute(
        text("SELECT patient_id, status FROM encounters WHERE id = :id"), {"id": encounter_id}
    ).one_or_none()
    if row is None:
        raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
    return row


# ---------- keluhan ----------


class ComplaintView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID | None
    patient_name: str | None
    mrn: str | None
    encounter_id: uuid.UUID | None
    channel: str
    category: str
    severity: str
    description: str
    status: str
    received_at: datetime
    received_by_name: str
    handled_by_name: str | None
    resolution: str | None
    resolved_at: datetime | None
    closed_at: datetime | None


class FollowupView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID | None
    patient_name: str | None
    mrn: str | None
    complaint_id: uuid.UUID | None
    encounter_id: uuid.UUID | None
    purpose: str
    method: str
    due_date: date
    status: str
    outcome: str | None
    notes: str | None
    created_by_name: str
    completed_at: datetime | None


class ComplaintDetail(BaseModel):
    complaint: ComplaintView
    followups: list[FollowupView]


_C_SELECT = (
    "SELECT c.id, c.patient_id, pt.full_name AS patient_name, pt.mrn, c.encounter_id, c.channel, "
    "c.category, c.severity, c.description, c.status, c.received_at, "
    "r.full_name AS received_by_name, h.full_name AS handled_by_name, c.resolution, "
    "c.resolved_at, c.closed_at FROM patient_complaints c "
    "LEFT JOIN patients pt ON pt.id = c.patient_id JOIN staff_users r ON r.id = c.received_by "
    "LEFT JOIN staff_users h ON h.id = c.handled_by"
)
_F_SELECT = (
    "SELECT f.id, f.patient_id, pt.full_name AS patient_name, pt.mrn, f.complaint_id, "
    "f.encounter_id, f.purpose, f.method, f.due_date, f.status, f.outcome, f.notes, "
    "u.full_name AS created_by_name, f.completed_at FROM crm_followups f "
    "LEFT JOIN patients pt ON pt.id = f.patient_id JOIN staff_users u ON u.id = f.created_by"
)


def _complaint(conn: Connection, complaint_id: uuid.UUID) -> ComplaintView:
    row = conn.execute(text(f"{_C_SELECT} WHERE c.id = :id"), {"id": complaint_id}).mappings()
    found = row.first()
    if found is None:
        raise ApiError(404, "CRM_COMPLAINT_NOT_FOUND", "Keluhan tidak ditemukan.")
    return ComplaintView(**dict(found))


def _lock_complaint(conn: Connection, complaint_id: uuid.UUID) -> object:
    row = conn.execute(
        text("SELECT id, patient_id, status FROM patient_complaints WHERE id = :id FOR UPDATE"),
        {"id": complaint_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "CRM_COMPLAINT_NOT_FOUND", "Keluhan tidak ditemukan.")
    return row


def _invalid_status() -> ApiError:
    return ApiError(409, "CRM_INVALID_STATUS", "Status tidak mengizinkan aksi ini.")


class ComplaintCreate(_In):
    patient_id: uuid.UUID | None = None
    encounter_id: uuid.UUID | None = None
    channel: Channel
    category: Category
    severity: Severity
    description: str = Field(min_length=1, max_length=2000)


class ComplaintResolve(_In):
    resolution: str = Field(min_length=1, max_length=2000)


@router.post("/api/v1/crm/complaints", status_code=status.HTTP_201_CREATED)
def create_complaint(body: ComplaintCreate, staff: Staff, conn: Conn) -> ComplaintView:
    """Catat keluhan; bila kunjungan diisi, pasien diambil dari kunjungan."""
    staff.require_any(MANAGE)
    patient_id = body.patient_id
    if body.encounter_id is not None:
        enc_patient = _encounter_patient(conn, body.encounter_id).patient_id  # type: ignore[attr-defined]
        if patient_id is not None and patient_id != enc_patient:
            raise ApiError(422, "CRM_PATIENT_MISMATCH", "Pasien tidak sesuai dengan kunjungan.")
        patient_id = enc_patient
    elif (
        patient_id is not None
        and conn.execute(text("SELECT 1 FROM patients WHERE id = :id"), {"id": patient_id}).first()
        is None
    ):
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")
    complaint_id = conn.execute(
        text(
            "INSERT INTO patient_complaints (patient_id, encounter_id, channel, category, "
            "severity, description, received_by) VALUES (:p, :e, :ch, :cat, :sev, :d, :by) "
            "RETURNING id"
        ),
        {
            "p": patient_id,
            "e": body.encounter_id,
            "ch": body.channel,
            "cat": body.category,
            "sev": body.severity,
            "d": body.description,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "crm.complaint.create", ("patient_complaint", str(complaint_id)), {})
    return _complaint(conn, complaint_id)


@router.get("/api/v1/crm/complaints")
def list_complaints(
    staff: Staff,
    conn: Conn,
    status_: Annotated[ComplaintStatus | None, Query(alias="status")] = None,
) -> list[ComplaintView]:
    """Default: keluhan terbuka (open/in_progress), tingkat tinggi dulu lalu terlama."""
    staff.require_any(*CRM_READ)
    where = "c.status = :st" if status_ else "c.status IN ('open', 'in_progress')"
    rows = conn.execute(
        text(
            f"{_C_SELECT} WHERE {where} ORDER BY "  # noqa: S608 - konstan
            "CASE c.severity WHEN 'tinggi' THEN 0 WHEN 'sedang' THEN 1 ELSE 2 END, "
            "c.received_at LIMIT 200"
        ),
        {"st": status_},
    ).mappings()
    return [ComplaintView(**dict(r)) for r in rows]


@router.get("/api/v1/crm/complaints/{complaint_id}")
def get_complaint(complaint_id: uuid.UUID, staff: Staff, conn: Conn) -> ComplaintDetail:
    staff.require_any(*CRM_READ)
    complaint = _complaint(conn, complaint_id)
    rows = conn.execute(
        text(f"{_F_SELECT} WHERE f.complaint_id = :id ORDER BY f.due_date, f.created_at"),
        {"id": complaint_id},
    ).mappings()
    return ComplaintDetail(complaint=complaint, followups=[FollowupView(**dict(r)) for r in rows])


@router.post("/api/v1/crm/complaints/{complaint_id}/start")
def start_complaint(complaint_id: uuid.UUID, staff: Staff, conn: Conn) -> ComplaintView:
    staff.require_any(MANAGE)
    if _lock_complaint(conn, complaint_id).status != "open":  # type: ignore[attr-defined]
        raise _invalid_status()
    conn.execute(
        text(
            "UPDATE patient_complaints SET status = 'in_progress', handled_by = :by WHERE id = :id"
        ),
        {"id": complaint_id, "by": staff.user_id},
    )
    audit.record(conn, staff, "crm.complaint.start", ("patient_complaint", str(complaint_id)), {})
    return _complaint(conn, complaint_id)


@router.post("/api/v1/crm/complaints/{complaint_id}/resolve")
def resolve_complaint(
    complaint_id: uuid.UUID, body: ComplaintResolve, staff: Staff, conn: Conn
) -> ComplaintView:
    staff.require_any(MANAGE)
    if _lock_complaint(conn, complaint_id).status not in ("open", "in_progress"):  # type: ignore[attr-defined]
        raise _invalid_status()
    conn.execute(
        text(
            "UPDATE patient_complaints SET status = 'resolved', resolution = :r, "
            "handled_by = COALESCE(handled_by, :by), resolved_at = now() WHERE id = :id"
        ),
        {"id": complaint_id, "r": body.resolution, "by": staff.user_id},
    )
    audit.record(conn, staff, "crm.complaint.resolve", ("patient_complaint", str(complaint_id)), {})
    return _complaint(conn, complaint_id)


@router.post("/api/v1/crm/complaints/{complaint_id}/close")
def close_complaint(complaint_id: uuid.UUID, staff: Staff, conn: Conn) -> ComplaintView:
    """Tutup keluhan selesai; ditolak bila masih ada tindak lanjut terjadwal."""
    staff.require_any(MANAGE)
    if _lock_complaint(conn, complaint_id).status != "resolved":  # type: ignore[attr-defined]
        raise _invalid_status()
    pending = conn.execute(
        text("SELECT 1 FROM crm_followups WHERE complaint_id = :id AND status = 'planned'"),
        {"id": complaint_id},
    ).first()
    if pending is not None:
        raise ApiError(
            409, "CRM_FOLLOWUP_PENDING", "Masih ada tindak lanjut terjadwal untuk keluhan ini."
        )
    conn.execute(
        text("UPDATE patient_complaints SET status = 'closed', closed_at = now() WHERE id = :id"),
        {"id": complaint_id},
    )
    audit.record(conn, staff, "crm.complaint.close", ("patient_complaint", str(complaint_id)), {})
    return _complaint(conn, complaint_id)


# ---------- tindak lanjut ----------


class FollowupCreate(_In):
    complaint_id: uuid.UUID | None = None
    encounter_id: uuid.UUID | None = None
    purpose: Purpose
    method: Method
    due_date: date

    @model_validator(mode="after")
    def _parent(self) -> "FollowupCreate":
        if (self.purpose == "keluhan") != (self.complaint_id is not None) or (
            (self.complaint_id is None) == (self.encounter_id is None)
        ):
            raise ValueError("tujuan 'keluhan' wajib complaint_id; lainnya wajib encounter_id")
        return self


class FollowupComplete(_In):
    outcome: Literal["tercapai", "tidak_tercapai"]
    notes: str | None = Field(default=None, max_length=1000)


class FollowupCancel(_In):
    reason: str = Field(min_length=1, max_length=1000)


def _followup(conn: Connection, followup_id: uuid.UUID) -> FollowupView:
    row = conn.execute(text(f"{_F_SELECT} WHERE f.id = :id"), {"id": followup_id}).mappings()
    return FollowupView(**dict(row.one()))


@router.post("/api/v1/crm/followups", status_code=status.HTTP_201_CREATED)
def create_followup(body: FollowupCreate, staff: Staff, conn: Conn) -> FollowupView:
    staff.require_any(MANAGE)
    if body.complaint_id is not None:
        complaint = _lock_complaint(conn, body.complaint_id)
        if complaint.status == "closed":  # type: ignore[attr-defined]
            raise _invalid_status()
        patient_id = complaint.patient_id  # type: ignore[attr-defined]
    else:
        patient_id = _encounter_patient(conn, body.encounter_id).patient_id  # type: ignore[arg-type,attr-defined]
    followup_id = conn.execute(
        text(
            "INSERT INTO crm_followups (patient_id, complaint_id, encounter_id, purpose, method, "
            "due_date, created_by) VALUES (:p, :c, :e, :pu, :m, :d, :by) RETURNING id"
        ),
        {
            "p": patient_id,
            "c": body.complaint_id,
            "e": body.encounter_id,
            "pu": body.purpose,
            "m": body.method,
            "d": body.due_date,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "crm.followup.create", ("crm_followup", str(followup_id)), {})
    return _followup(conn, followup_id)


@router.get("/api/v1/crm/followups")
def list_followups(
    staff: Staff,
    conn: Conn,
    status_: Annotated[FollowupStatus, Query(alias="status")] = "planned",
) -> list[FollowupView]:
    """Default: terjadwal, jatuh tempo terdekat dulu."""
    staff.require_any(*CRM_READ)
    order = "f.due_date, f.created_at" if status_ == "planned" else "f.completed_at DESC"
    rows = conn.execute(
        text(f"{_F_SELECT} WHERE f.status = :st ORDER BY {order} LIMIT 200"),  # noqa: S608 - konstan
        {"st": status_},
    ).mappings()
    return [FollowupView(**dict(r)) for r in rows]


def _close_followup(
    conn: Connection, staff: Staff, followup_id: uuid.UUID, outcome: str | None, notes: str | None
) -> FollowupView:
    current = conn.execute(
        text("SELECT status FROM crm_followups WHERE id = :id FOR UPDATE"), {"id": followup_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "CRM_FOLLOWUP_NOT_FOUND", "Tindak lanjut tidak ditemukan.")
    if current != "planned":
        raise _invalid_status()
    conn.execute(
        text(
            "UPDATE crm_followups SET status = :st, outcome = :o, notes = :n, "
            "completed_at = now(), completed_by = :by WHERE id = :id"
        ),
        {
            "id": followup_id,
            "st": "done" if outcome else "cancelled",
            "o": outcome,
            "n": notes or None,
            "by": staff.user_id,
        },
    )
    action = "crm.followup.complete" if outcome else "crm.followup.cancel"
    audit.record(conn, staff, action, ("crm_followup", str(followup_id)), {})
    return _followup(conn, followup_id)


@router.post("/api/v1/crm/followups/{followup_id}/complete")
def complete_followup(
    followup_id: uuid.UUID, body: FollowupComplete, staff: Staff, conn: Conn
) -> FollowupView:
    staff.require_any(MANAGE)
    return _close_followup(conn, staff, followup_id, body.outcome, body.notes)


@router.post("/api/v1/crm/followups/{followup_id}/cancel")
def cancel_followup(
    followup_id: uuid.UUID, body: FollowupCancel, staff: Staff, conn: Conn
) -> FollowupView:
    staff.require_any(MANAGE)
    return _close_followup(conn, staff, followup_id, None, body.reason)


# ---------- survei kepuasan ----------


class SurveyCreate(_In):
    encounter_id: uuid.UUID
    overall_score: int = Field(ge=1, le=5)
    nps: int | None = Field(default=None, ge=0, le=10)
    comment: str | None = Field(default=None, max_length=1000)
    channel: SurveyChannel


class SurveyView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    overall_score: int
    nps: int | None
    comment: str | None
    channel: str
    recorded_at: datetime


class CrmSummary(BaseModel):
    date_from: date
    date_to: date
    surveys: int
    avg_score: float | None
    nps: float | None
    complaints_by_status: dict[str, int]


_S_SELECT = (
    "SELECT s.id, s.encounter_id, s.patient_id, pt.full_name AS patient_name, pt.mrn, "
    "s.overall_score, s.nps, s.comment, s.channel, s.recorded_at FROM satisfaction_surveys s "
    "JOIN patients pt ON pt.id = s.patient_id"
)


def _range(
    settings: Settings, date_from: date | None, date_to: date | None
) -> tuple[date, date, str]:
    end = date_to or facility_today(settings)
    start = date_from or end - timedelta(days=29)
    if start > end:
        raise ApiError(422, "CRM_INVALID_RANGE", "Tanggal awal melewati tanggal akhir.")
    return start, end, settings.facility_timezone


_IN_RANGE = "({col} AT TIME ZONE :tz)::date BETWEEN :start AND :end"


@router.post("/api/v1/crm/surveys", status_code=status.HTTP_201_CREATED)
def create_survey(body: SurveyCreate, staff: Staff, conn: Conn) -> SurveyView:
    """Survei kepuasan untuk kunjungan selesai; satu per kunjungan."""
    staff.require_any(MANAGE)
    enc = _encounter_patient(conn, body.encounter_id)
    if enc.status != "finished":  # type: ignore[attr-defined]
        raise ApiError(409, "ENCOUNTER_NOT_FINISHED", "Survei hanya untuk kunjungan yang selesai.")
    try:
        with conn.begin_nested():
            survey_id = conn.execute(
                text(
                    "INSERT INTO satisfaction_surveys (encounter_id, patient_id, overall_score, "
                    "nps, comment, channel, recorded_by) VALUES (:e, :p, :s, :n, :c, :ch, :by) "
                    "RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "p": enc.patient_id,  # type: ignore[attr-defined]
                    "s": body.overall_score,
                    "n": body.nps,
                    "c": body.comment or None,
                    "ch": body.channel,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(
            409, "CRM_SURVEY_EXISTS", "Kunjungan ini sudah punya survei kepuasan."
        ) from exc
    audit.record(conn, staff, "crm.survey.create", ("satisfaction_survey", str(survey_id)), {})
    row = conn.execute(text(f"{_S_SELECT} WHERE s.id = :id"), {"id": survey_id}).mappings()
    return SurveyView(**dict(row.one()))


@router.get("/api/v1/crm/surveys")
def list_surveys(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[SurveyView]:
    staff.require_any(*CRM_READ)
    start, end, tz = _range(settings, date_from, date_to)
    rows = conn.execute(
        text(
            f"{_S_SELECT} WHERE {_IN_RANGE.format(col='s.recorded_at')} "  # noqa: S608 - konstan
            "ORDER BY s.recorded_at DESC LIMIT 200"
        ),
        {"tz": tz, "start": start, "end": end},
    ).mappings()
    return [SurveyView(**dict(r)) for r in rows]


@router.get("/api/v1/crm/summary")
def crm_summary(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    date_from: date | None = None,
    date_to: date | None = None,
) -> CrmSummary:
    """Rata-rata skor, NPS (% promotor 9–10 − % detraktor 0–6), keluhan per status."""
    staff.require_any(*CRM_READ)
    start, end, tz = _range(settings, date_from, date_to)
    params = {"tz": tz, "start": start, "end": end}
    s = conn.execute(
        text(
            "SELECT count(*) AS n, avg(overall_score)::float AS avg_score, "  # noqa: S608 - konstan
            "(100.0 * (count(*) FILTER (WHERE nps >= 9) - count(*) FILTER (WHERE nps <= 6)) "
            "/ NULLIF(count(nps), 0))::float AS nps FROM satisfaction_surveys "
            f"WHERE {_IN_RANGE.format(col='recorded_at')}"  # noqa: S608 - konstan
        ),
        params,
    ).one()
    by_status = conn.execute(
        text(
            "SELECT status, count(*) FROM patient_complaints "  # noqa: S608 - konstan
            f"WHERE {_IN_RANGE.format(col='received_at')} GROUP BY status"  # noqa: S608 - konstan
        ),
        params,
    ).all()
    return CrmSummary(
        date_from=start,
        date_to=end,
        surveys=s.n,
        avg_score=None if s.avg_score is None else round(s.avg_score, 2),
        nps=None if s.nps is None else round(s.nps, 1),
        complaints_by_status=dict(by_status),
    )
