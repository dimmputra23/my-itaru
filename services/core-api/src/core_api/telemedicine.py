"""Domain 11 Telemedicine (ADR-0024): sesi telekonsultasi, catatan SOAP, e-resep sesi, video.

Sesi dibuat dokter dari kunjungan aktif untuk dirinya sendiri (`rme.soap.write`); tindakan sesi
hanya oleh dokter sesi. E-resep lewat `pharmacy_rx.create_prescription` agar safety warnings
alergi pasien dan interaksi obat tetap wajib dikonfirmasi sebelum resep ditautkan ke sesi.
Video tanpa `TELEMED_VIDEO_BASE_URL` = 503, tanpa mock. Audit hanya id; keluhan, isi SOAP,
alasan batal, dan URL ruang tidak diaudit.
"""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.clinical_notes import encounter_status
from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff, StaffContext
from core_api.errors import ApiError, unconfigured
from core_api.patients import READ, Conn
from core_api.pharmacy_rx import RxCreate, RxView, create_prescription, load_rx

SOAP = "rme.soap.write"
RX = "rx.write"
TELEMED_READ = (READ, SOAP, RX)
ACTIVE_ENCOUNTER = ("arrived", "in-progress")

router = APIRouter(tags=["telemedicine"])
SettingsDep = Annotated[Settings, Depends(get_settings)]
TelemedStatus = Literal["scheduled", "in_progress", "completed", "cancelled"]


def _now() -> datetime:
    return datetime.now(UTC)


def _lock(conn: Connection, session_id: uuid.UUID, staff: StaffContext) -> object:
    row = conn.execute(
        text(
            "SELECT id, encounter_id, doctor_id, status, room_token FROM telemed_sessions "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": session_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "TELEMED_SESSION_NOT_FOUND", "Sesi telemedicine tidak ditemukan.")
    if row.doctor_id != staff.user_id:
        raise ApiError(403, "TELEMED_NOT_SESSION_DOCTOR", "Hanya dokter sesi yang dapat bertindak.")
    return row


def _require(row: object, *allowed: str) -> None:
    if row.status not in allowed:  # type: ignore[attr-defined]
        raise ApiError(409, "TELEMED_INVALID_STATUS", "Status sesi tidak mengizinkan aksi ini.")


# ---------- view ----------


class TelemedSessionView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    doctor_id: uuid.UUID
    doctor_name: str
    scheduled_at: datetime
    chief_complaint: str | None
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    cancel_reason: str | None
    notes_count: int


class TelemedNoteView(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    subjective: str | None
    objective: str | None
    assessment: str | None
    plan: str | None
    written_at: datetime
    author_name: str


class TelemedSessionDetail(BaseModel):
    session: TelemedSessionView
    notes: list[TelemedNoteView]
    prescriptions: list[RxView]


class TelemedVideoRoom(BaseModel):
    join_url: str


_SELECT = (
    "SELECT s.id, s.encounter_id, s.patient_id, pt.full_name AS patient_name, pt.mrn, "
    "s.doctor_id, u.full_name AS doctor_name, s.scheduled_at, s.chief_complaint, s.status, "
    "s.started_at, s.ended_at, s.cancel_reason, "
    "(SELECT count(*) FROM telemed_notes n WHERE n.session_id = s.id) AS notes_count "
    "FROM telemed_sessions s JOIN patients pt ON pt.id = s.patient_id "
    "JOIN staff_users u ON u.id = s.doctor_id"
)


def _view(conn: Connection, session_id: uuid.UUID) -> TelemedSessionView:
    row = conn.execute(text(f"{_SELECT} WHERE s.id = :id"), {"id": session_id}).mappings().first()
    if row is None:
        raise ApiError(404, "TELEMED_SESSION_NOT_FOUND", "Sesi telemedicine tidak ditemukan.")
    return TelemedSessionView(**dict(row))


# ---------- sesi ----------


class TelemedSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    scheduled_at: AwareDatetime
    chief_complaint: str | None = Field(default=None, max_length=500)


class TelemedCancel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=500)


@router.post("/api/v1/telemedicine/sessions", status_code=status.HTTP_201_CREATED)
def create_telemed_session(
    body: TelemedSessionCreate, staff: Staff, conn: Conn
) -> TelemedSessionView:
    """Jadwalkan telekonsultasi dari kunjungan aktif; dokter sesi = pembuat."""
    staff.require_any(SOAP)
    if encounter_status(conn, body.encounter_id) not in ACTIVE_ENCOUNTER:
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    try:
        with conn.begin_nested():
            session_id = conn.execute(
                text(
                    "INSERT INTO telemed_sessions (encounter_id, patient_id, doctor_id, "
                    "scheduled_at, chief_complaint, room_token) SELECT e.id, e.patient_id, :d, "
                    ":at, :cc, :tok FROM encounters e WHERE e.id = :e RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "d": staff.user_id,
                    "at": body.scheduled_at,
                    "cc": body.chief_complaint or None,
                    "tok": secrets.token_urlsafe(32),
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(
            409, "TELEMED_SESSION_OPEN_EXISTS", "Kunjungan ini sudah punya sesi telemedicine aktif."
        ) from exc
    audit.record(conn, staff, "telemed.session.create", ("telemed_session", str(session_id)), {})
    return _view(conn, session_id)


@router.get("/api/v1/telemedicine/sessions")
def list_telemed_sessions(
    staff: Staff,
    conn: Conn,
    status_: Annotated[TelemedStatus | None, Query(alias="status")] = None,
    mine: bool = False,
) -> list[TelemedSessionView]:
    """Default: sesi terbuka (terjadwal/berlangsung), urut jadwal."""
    staff.require_any(*TELEMED_READ)
    where = "s.status = :st" if status_ else "s.status IN ('scheduled', 'in_progress')"
    if mine:
        where += " AND s.doctor_id = :me"
    rows = conn.execute(
        text(f"{_SELECT} WHERE {where} ORDER BY s.scheduled_at DESC LIMIT 200"),
        {"st": status_, "me": staff.user_id},
    ).mappings()
    return [TelemedSessionView(**dict(r)) for r in rows]


@router.get("/api/v1/telemedicine/sessions/{session_id}")
def get_telemed_session(session_id: uuid.UUID, staff: Staff, conn: Conn) -> TelemedSessionDetail:
    staff.require_any(*TELEMED_READ)
    session = _view(conn, session_id)
    notes = conn.execute(
        text(
            "SELECT n.id, n.session_id, n.subjective, n.objective, n.assessment, n.plan, "
            "n.written_at, u.full_name AS author_name FROM telemed_notes n "
            "JOIN staff_users u ON u.id = n.author_id WHERE n.session_id = :id "
            "ORDER BY n.written_at, n.id"
        ),
        {"id": session_id},
    ).mappings()
    rx_ids = conn.execute(
        text(
            "SELECT prescription_id FROM telemed_prescriptions WHERE session_id = :id "
            "ORDER BY created_at, id"
        ),
        {"id": session_id},
    ).scalars()
    return TelemedSessionDetail(
        session=session,
        notes=[TelemedNoteView(**dict(n)) for n in notes],
        prescriptions=[load_rx(conn, rx) for rx in rx_ids],
    )


@router.post("/api/v1/telemedicine/sessions/{session_id}/start")
def start_telemed_session(session_id: uuid.UUID, staff: Staff, conn: Conn) -> TelemedSessionView:
    staff.require_any(SOAP)
    row = _lock(conn, session_id, staff)
    _require(row, "scheduled")
    if encounter_status(conn, row.encounter_id) not in ACTIVE_ENCOUNTER:  # type: ignore[attr-defined]
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    conn.execute(
        text("UPDATE telemed_sessions SET status = 'in_progress', started_at = :t WHERE id = :id"),
        {"t": _now(), "id": session_id},
    )
    audit.record(conn, staff, "telemed.session.start", ("telemed_session", str(session_id)), {})
    return _view(conn, session_id)


@router.post("/api/v1/telemedicine/sessions/{session_id}/complete")
def complete_telemed_session(session_id: uuid.UUID, staff: Staff, conn: Conn) -> TelemedSessionView:
    staff.require_any(SOAP)
    _require(_lock(conn, session_id, staff), "in_progress")
    has_note = conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM telemed_notes WHERE session_id = :id)"),
        {"id": session_id},
    ).scalar_one()
    if not has_note:
        raise ApiError(409, "TELEMED_NOTE_REQUIRED", "Tulis minimal satu catatan SOAP dahulu.")
    conn.execute(
        text("UPDATE telemed_sessions SET status = 'completed', ended_at = :t WHERE id = :id"),
        {"t": _now(), "id": session_id},
    )
    audit.record(conn, staff, "telemed.session.complete", ("telemed_session", str(session_id)), {})
    return _view(conn, session_id)


@router.post("/api/v1/telemedicine/sessions/{session_id}/cancel")
def cancel_telemed_session(
    session_id: uuid.UUID, body: TelemedCancel, staff: Staff, conn: Conn
) -> TelemedSessionView:
    staff.require_any(SOAP)
    _require(_lock(conn, session_id, staff), "scheduled")
    conn.execute(
        text(
            "UPDATE telemed_sessions SET status = 'cancelled', ended_at = :t, cancel_reason = :r "
            "WHERE id = :id"
        ),
        {"t": _now(), "r": body.reason, "id": session_id},
    )
    audit.record(conn, staff, "telemed.session.cancel", ("telemed_session", str(session_id)), {})
    return _view(conn, session_id)


# ---------- catatan, resep, video ----------


class TelemedNoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subjective: str | None = Field(default=None, max_length=2000)
    objective: str | None = Field(default=None, max_length=2000)
    assessment: str | None = Field(default=None, max_length=2000)
    plan: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def not_empty(self) -> "TelemedNoteCreate":
        if not any((self.subjective, self.objective, self.assessment, self.plan)):
            raise ValueError("Minimal satu bagian SOAP wajib diisi.")
        return self


@router.post(
    "/api/v1/telemedicine/sessions/{session_id}/notes", status_code=status.HTTP_201_CREATED
)
def create_telemed_note(
    session_id: uuid.UUID, body: TelemedNoteCreate, staff: Staff, conn: Conn
) -> TelemedNoteView:
    staff.require_any(SOAP)
    _require(_lock(conn, session_id, staff), "in_progress")
    note_id = conn.execute(
        text(
            "INSERT INTO telemed_notes (session_id, subjective, objective, assessment, plan, "
            "author_id) VALUES (:s, :su, :o, :a, :p, :by) RETURNING id"
        ),
        {
            "s": session_id,
            "su": body.subjective or None,
            "o": body.objective or None,
            "a": body.assessment or None,
            "p": body.plan or None,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "telemed.note.create", ("telemed_note", str(note_id)), {})
    row = (
        conn.execute(
            text(
                "SELECT n.id, n.session_id, n.subjective, n.objective, n.assessment, n.plan, "
                "n.written_at, u.full_name AS author_name FROM telemed_notes n "
                "JOIN staff_users u ON u.id = n.author_id WHERE n.id = :id"
            ),
            {"id": note_id},
        )
        .mappings()
        .one()
    )
    return TelemedNoteView(**dict(row))


@router.post(
    "/api/v1/telemedicine/sessions/{session_id}/prescriptions",
    status_code=status.HTTP_201_CREATED,
)
def create_telemed_prescription(
    session_id: uuid.UUID, body: RxCreate, staff: Staff, conn: Conn
) -> RxView:
    """E-resep sesi memakai Clinical Safety Check farmasi, lalu ditautkan."""
    staff.require_any(RX)
    row = _lock(conn, session_id, staff)
    _require(row, "in_progress")
    rx = create_prescription(row.encounter_id, body, staff, conn)  # type: ignore[attr-defined]
    conn.execute(
        text("INSERT INTO telemed_prescriptions (session_id, prescription_id) VALUES (:s, :p)"),
        {"s": session_id, "p": rx.id},
    )
    audit.record(conn, staff, "telemed.prescription.link", ("prescription", str(rx.id)), {})
    return rx


@router.post("/api/v1/telemedicine/sessions/{session_id}/video")
def telemed_video_room(
    session_id: uuid.UUID, staff: Staff, conn: Conn, settings: SettingsDep
) -> TelemedVideoRoom:
    """URL ruang video sesi berlangsung; 503 bila server video belum dikonfigurasi."""
    staff.require_any(SOAP)
    if not settings.telemed_video_configured:
        raise unconfigured("Server video telemedicine")
    row = _lock(conn, session_id, staff)
    _require(row, "in_progress")
    audit.record(conn, staff, "telemed.video.join", ("telemed_session", str(session_id)), {})
    base = settings.telemed_video_base_url.rstrip("/")
    return TelemedVideoRoom(join_url=f"{base}/myitaru-{row.room_token}")  # type: ignore[attr-defined]
