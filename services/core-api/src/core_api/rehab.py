"""Domain 10 Rehabilitasi Medik (ADR-0023): program terapi, sesi terapi, evaluasi sesi.

Program dibuat dari kunjungan aktif (izin `rehab.program.write`); sesi dicatat terapis pada
kunjungan aktif pasien yang sama (`rehab.session.write`), nomor urut dihitung server di bawah
kunci baris program. Sesi & evaluasi append-only. Audit hanya id/flag; tujuan, rencana,
intervensi, skor nyeri, dan catatan tidak diaudit (bisa mengungkap diagnosis).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import READ, Conn

PROGRAM = "rehab.program.write"
SESSION = "rehab.session.write"
REHAB_READ = (READ, PROGRAM, SESSION)
CLOCK_SKEW = timedelta(minutes=5)
ACTIVE_ENCOUNTER = ("arrived", "in-progress")

router = APIRouter(tags=["rehab"])

TherapyType = Literal["fisioterapi", "terapi_okupasi", "terapi_wicara"]
ProgramStatus = Literal["active", "completed", "stopped"]
MissedReason = Literal["sakit", "pemeriksaan", "menolak", "tidak_datang", "lainnya"]
Progress = Literal["membaik", "tetap", "memburuk"]
Recommendation = Literal["lanjut", "ubah_program", "selesai", "rujuk"]


def _now() -> datetime:
    return datetime.now(UTC)


def _active_encounter(conn: Connection, encounter_id: uuid.UUID) -> uuid.UUID:
    if encounter_status(conn, encounter_id) not in ACTIVE_ENCOUNTER:
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    return conn.execute(
        text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": encounter_id}
    ).scalar_one()


def _not_future(at: datetime | None) -> datetime:
    value = at or _now()
    if value > _now() + CLOCK_SKEW:
        raise ApiError(422, "TIME_IN_FUTURE", "Waktu tidak boleh di masa depan.")
    return value


def _lock_program(conn: Connection, program_id: uuid.UUID) -> object:
    row = conn.execute(
        text(
            "SELECT id, patient_id, status, planned_sessions, started_at FROM rehab_programs "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": program_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "REHAB_PROGRAM_NOT_FOUND", "Program rehabilitasi tidak ditemukan.")
    return row


def _require_open(program: object) -> None:
    if program.status != "active":  # type: ignore[attr-defined]
        raise ApiError(409, "REHAB_PROGRAM_CLOSED", "Program rehabilitasi sudah ditutup.")


# ---------- view ----------


class RehabSessionView(BaseModel):
    id: uuid.UUID
    program_id: uuid.UUID
    encounter_id: uuid.UUID
    session_no: int
    attended: bool
    missed_reason: str | None
    duration_min: int | None
    interventions: str | None
    notes: str | None
    performed_at: datetime
    therapist_name: str


class TherapyEvaluationView(BaseModel):
    id: uuid.UUID
    program_id: uuid.UUID
    session_id: uuid.UUID | None
    pain_nrs: int | None
    progress: str
    recommendation: str
    notes: str | None
    evaluated_at: datetime
    evaluated_by_name: str


class RehabProgramView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    therapy_type: str
    goals: str
    plan: str | None
    planned_sessions: int
    sessions_per_week: int
    sessions_attended: int
    sessions_missed: int
    status: str
    started_at: datetime
    ordered_by_name: str
    closed_at: datetime | None
    close_note: str | None


class RehabProgramDetail(BaseModel):
    program: RehabProgramView
    sessions: list[RehabSessionView]
    evaluations: list[TherapyEvaluationView]


_PROGRAM_SELECT = (
    "SELECT p.id, p.encounter_id, p.patient_id, pt.full_name AS patient_name, pt.mrn, "
    "p.therapy_type, p.goals, p.plan, p.planned_sessions, p.sessions_per_week, "
    "(SELECT count(*) FROM rehab_sessions s WHERE s.program_id = p.id AND s.attended) "
    "AS sessions_attended, "
    "(SELECT count(*) FROM rehab_sessions s WHERE s.program_id = p.id AND NOT s.attended) "
    "AS sessions_missed, "
    "p.status, p.started_at, u.full_name AS ordered_by_name, p.closed_at, p.close_note "
    "FROM rehab_programs p JOIN patients pt ON pt.id = p.patient_id "
    "JOIN staff_users u ON u.id = p.ordered_by"
)
_SESSION_SELECT = (
    "SELECT s.id, s.program_id, s.encounter_id, s.session_no, s.attended, s.missed_reason, "
    "s.duration_min, s.interventions, s.notes, s.performed_at, u.full_name AS therapist_name "
    "FROM rehab_sessions s JOIN staff_users u ON u.id = s.therapist_id"
)
_EVAL_SELECT = (
    "SELECT v.id, v.program_id, v.session_id, v.pain_nrs, v.progress, v.recommendation, "
    "v.notes, v.evaluated_at, u.full_name AS evaluated_by_name "
    "FROM therapy_evaluations v JOIN staff_users u ON u.id = v.evaluated_by"
)


def _program_view(conn: Connection, program_id: uuid.UUID) -> RehabProgramView:
    row = (
        conn.execute(text(f"{_PROGRAM_SELECT} WHERE p.id = :id"), {"id": program_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "REHAB_PROGRAM_NOT_FOUND", "Program rehabilitasi tidak ditemukan.")
    return RehabProgramView(**dict(row))


# ---------- program ----------


class RehabProgramCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    therapy_type: TherapyType
    goals: str = Field(min_length=1, max_length=1000)
    plan: str | None = Field(default=None, max_length=1000)
    planned_sessions: int = Field(ge=1, le=60)
    sessions_per_week: int = Field(ge=1, le=14)


class RehabProgramClose(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: Literal["completed", "stopped"]
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def stop_needs_note(self) -> "RehabProgramClose":
        if self.outcome == "stopped" and not self.note:
            raise ValueError("Alasan penghentian program wajib diisi.")
        return self


@router.post("/api/v1/rehab/programs", status_code=status.HTTP_201_CREATED)
def create_rehab_program(body: RehabProgramCreate, staff: Staff, conn: Conn) -> RehabProgramView:
    """Program rehabilitasi dari kunjungan aktif; satu program aktif per pasien per jenis."""
    staff.require_any(PROGRAM)
    patient_id = _active_encounter(conn, body.encounter_id)
    try:
        with conn.begin_nested():
            program_id = conn.execute(
                text(
                    "INSERT INTO rehab_programs (encounter_id, patient_id, therapy_type, goals, "
                    "plan, planned_sessions, sessions_per_week, started_at, ordered_by) "
                    "VALUES (:e, :p, :t, :g, :pl, :n, :f, :at, :by) RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "p": patient_id,
                    "t": body.therapy_type,
                    "g": body.goals,
                    "pl": body.plan,
                    "n": body.planned_sessions,
                    "f": body.sessions_per_week,
                    "at": _now(),
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(
            409,
            "REHAB_PROGRAM_ACTIVE_EXISTS",
            "Pasien masih memiliki program aktif untuk jenis terapi ini.",
        ) from exc
    audit.record(conn, staff, "rehab.program.create", ("rehab_program", str(program_id)), {})
    return _program_view(conn, program_id)


@router.post("/api/v1/rehab/programs/{program_id}/close")
def close_rehab_program(
    program_id: uuid.UUID, body: RehabProgramClose, staff: Staff, conn: Conn
) -> RehabProgramView:
    """Tutup program: `completed` (target tercapai) atau `stopped` (wajib alasan)."""
    staff.require_any(PROGRAM)
    _require_open(_lock_program(conn, program_id))
    conn.execute(
        text(
            "UPDATE rehab_programs SET status = :s, closed_at = :at, closed_by = :by, "
            "close_note = :n WHERE id = :id"
        ),
        {"s": body.outcome, "at": _now(), "by": staff.user_id, "n": body.note, "id": program_id},
    )
    audit.record(
        conn,
        staff,
        "rehab.program.close",
        ("rehab_program", str(program_id)),
        {"outcome": body.outcome},
    )
    return _program_view(conn, program_id)


@router.get("/api/v1/rehab/programs")
def list_rehab_programs(
    staff: Staff,
    conn: Conn,
    program_status: Annotated[ProgramStatus, Query(alias="status")] = "active",
    therapy_type: TherapyType | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[RehabProgramView]:
    """Daftar kerja program rehabilitasi per status (default aktif), terbaru dulu."""
    staff.require_any(*REHAB_READ)
    rows = conn.execute(
        text(
            f"{_PROGRAM_SELECT} WHERE p.status = :s "
            "AND (CAST(:t AS text) IS NULL OR p.therapy_type = :t) "
            "ORDER BY p.started_at DESC LIMIT :lim"
        ),
        {"s": program_status, "t": therapy_type, "lim": limit},
    ).mappings()
    return [RehabProgramView(**dict(r)) for r in rows]


@router.get("/api/v1/rehab/programs/{program_id}")
def get_rehab_program(program_id: uuid.UUID, staff: Staff, conn: Conn) -> RehabProgramDetail:
    """Program beserta seluruh sesi (urut nomor) dan evaluasi (terbaru dulu)."""
    staff.require_any(*REHAB_READ)
    program = _program_view(conn, program_id)
    p = {"id": program_id}
    sessions = conn.execute(
        text(f"{_SESSION_SELECT} WHERE s.program_id = :id ORDER BY s.session_no"), p
    ).mappings()
    evals = conn.execute(
        text(f"{_EVAL_SELECT} WHERE v.program_id = :id ORDER BY v.evaluated_at DESC"), p
    ).mappings()
    return RehabProgramDetail(
        program=program,
        sessions=[RehabSessionView(**dict(r)) for r in sessions],
        evaluations=[TherapyEvaluationView(**dict(r)) for r in evals],
    )


@router.get("/api/v1/encounters/{encounter_id}/rehab")
def encounter_rehab(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> list[RehabProgramView]:
    """Semua program rehabilitasi pasien dari kunjungan ini (aktif dulu, lalu terbaru)."""
    staff.require_any(*REHAB_READ)
    encounter_status(conn, encounter_id)
    rows = conn.execute(
        text(
            f"{_PROGRAM_SELECT} WHERE p.patient_id = "  # noqa: S608 - konstan
            "(SELECT patient_id FROM encounters WHERE id = :e) "
            "ORDER BY (p.status = 'active') DESC, p.started_at DESC"
        ),
        {"e": encounter_id},
    ).mappings()
    return [RehabProgramView(**dict(r)) for r in rows]


# ---------- sesi ----------


class RehabSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    attended: bool
    missed_reason: MissedReason | None = None
    duration_min: int | None = Field(default=None, ge=5, le=240)
    interventions: str | None = Field(default=None, min_length=1, max_length=1000)
    notes: str | None = Field(default=None, max_length=500)
    performed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def attendance_fields(self) -> "RehabSessionCreate":
        if self.attended and (self.duration_min is None or not self.interventions):
            raise ValueError("Sesi hadir wajib durasi dan intervensi.")
        if self.attended and self.missed_reason is not None:
            raise ValueError("Sesi hadir tidak memakai alasan tidak hadir.")
        if not self.attended and (self.missed_reason is None or self.duration_min is not None):
            raise ValueError("Sesi tidak hadir wajib alasan dan tanpa durasi.")
        return self


@router.post("/api/v1/rehab/programs/{program_id}/sessions", status_code=status.HTTP_201_CREATED)
def create_rehab_session(
    program_id: uuid.UUID, body: RehabSessionCreate, staff: Staff, conn: Conn
) -> RehabSessionView:
    """Catat sesi terapi; nomor urut dihitung server. Sesi hadir dibatasi target program."""
    staff.require_any(SESSION)
    program = _lock_program(conn, program_id)
    _require_open(program)
    if _active_encounter(conn, body.encounter_id) != program.patient_id:  # type: ignore[attr-defined]
        raise ApiError(409, "ENCOUNTER_PATIENT_MISMATCH", "Kunjungan bukan milik pasien program.")
    at = _not_future(body.performed_at)
    if at < program.started_at:  # type: ignore[attr-defined]
        raise ApiError(422, "SESSION_BEFORE_PROGRAM", "Sesi tidak boleh sebelum program dimulai.")
    counts = conn.execute(
        text(
            "SELECT coalesce(max(session_no), 0) AS last_no, count(*) FILTER (WHERE attended) "
            "AS attended FROM rehab_sessions WHERE program_id = :id"
        ),
        {"id": program_id},
    ).one()
    if body.attended and counts.attended >= program.planned_sessions:  # type: ignore[attr-defined]
        raise ApiError(409, "REHAB_SESSIONS_EXHAUSTED", "Jumlah sesi program sudah terpenuhi.")
    session_id = conn.execute(
        text(
            "INSERT INTO rehab_sessions (program_id, encounter_id, session_no, attended, "
            "missed_reason, duration_min, interventions, notes, performed_at, therapist_id) "
            "VALUES (:p, :e, :no, :a, :r, :d, :i, :n, :at, :by) RETURNING id"
        ),
        {
            "p": program_id,
            "e": body.encounter_id,
            "no": counts.last_no + 1,
            "a": body.attended,
            "r": body.missed_reason,
            "d": body.duration_min,
            "i": body.interventions,
            "n": body.notes,
            "at": at,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(
        conn,
        staff,
        "rehab.session.record",
        ("rehab_session", str(session_id)),
        {"attended": body.attended},
    )
    row = conn.execute(text(f"{_SESSION_SELECT} WHERE s.id = :id"), {"id": session_id})
    return RehabSessionView(**dict(row.mappings().one()))


# ---------- evaluasi ----------


class TherapyEvaluationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    session_id: uuid.UUID | None = None
    pain_nrs: int | None = Field(default=None, ge=0, le=10)
    progress: Progress
    recommendation: Recommendation
    notes: str | None = Field(default=None, max_length=1000)
    evaluated_at: AwareDatetime | None = None


@router.post("/api/v1/rehab/programs/{program_id}/evaluations", status_code=status.HTTP_201_CREATED)
def create_therapy_evaluation(
    program_id: uuid.UUID, body: TherapyEvaluationCreate, staff: Staff, conn: Conn
) -> TherapyEvaluationView:
    """Evaluasi kemajuan terapi; bila terkait sesi, sesi harus hadir & milik program ini."""
    staff.require_any(SESSION, PROGRAM)
    _require_open(_lock_program(conn, program_id))
    at = _not_future(body.evaluated_at)
    if body.session_id is not None:
        sess = conn.execute(
            text("SELECT program_id, attended FROM rehab_sessions WHERE id = :id"),
            {"id": body.session_id},
        ).one_or_none()
        if sess is None or sess.program_id != program_id:
            raise ApiError(404, "REHAB_SESSION_NOT_FOUND", "Sesi terapi tidak ditemukan.")
        if not sess.attended:
            raise ApiError(409, "REHAB_SESSION_NOT_ATTENDED", "Sesi tidak hadir tidak dievaluasi.")
    try:
        with conn.begin_nested():
            eval_id = conn.execute(
                text(
                    "INSERT INTO therapy_evaluations (program_id, session_id, pain_nrs, progress, "
                    "recommendation, notes, evaluated_at, evaluated_by) "
                    "VALUES (:p, :s, :pain, :pr, :rec, :n, :at, :by) RETURNING id"
                ),
                {
                    "p": program_id,
                    "s": body.session_id,
                    "pain": body.pain_nrs,
                    "pr": body.progress,
                    "rec": body.recommendation,
                    "n": body.notes,
                    "at": at,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "REHAB_SESSION_EVALUATED", "Sesi ini sudah dievaluasi.") from exc
    audit.record(conn, staff, "rehab.evaluate", ("therapy_evaluation", str(eval_id)), {})
    row = conn.execute(text(f"{_EVAL_SELECT} WHERE v.id = :id"), {"id": eval_id})
    return TherapyEvaluationView(**dict(row.mappings().one()))
