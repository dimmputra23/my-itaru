"""Endpoint kunjungan (domain 02, PRD §3 alur 1–2). Hanya lewat gateway security-edge.

Kunjungan dibuat berstatus `arrived` (pasien sudah hadir di loket/IGD). Transisi status
mengikuti FHIR Encounter; setiap akses dicatat di audit trail tanpa PHI.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, RowMapping, text

from core_api import audit, branch_scope
from core_api.clinical_notes import lock_drafts
from core_api.dossiers import finalize_drafts
from core_api.edge_auth import PatientContext, Staff, StaffContext
from core_api.errors import ApiError
from core_api.patients import READ, REGISTER, Conn
from core_api.satusehat import enqueue_encounter

router = APIRouter(tags=["encounters"])

EncounterClass = Literal["AMB", "EMER", "IMP"]
Status = Literal["planned", "arrived", "in-progress", "finished", "cancelled"]

# status asal -> status tujuan yang boleh
TRANSITIONS: dict[str, set[str]] = {
    "planned": {"arrived", "cancelled"},
    "arrived": {"in-progress", "cancelled"},
    "in-progress": {"finished"},
}
# status tujuan -> izin (salah satu)
STATUS_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "arrived": (REGISTER, "queue.poli.manage", "triage.write"),
    "cancelled": (REGISTER, "queue.poli.manage", "triage.write"),
    "in-progress": ("rme.soap.write", "rme.cppt.write"),
    "finished": ("rme.soap.write", "rme.cppt.write"),
}
LIST_LIMIT = 50


class EncounterCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: uuid.UUID
    encounter_class: EncounterClass
    payer_type: Literal["umum", "bpjs", "asuransi"]
    clinic_id: uuid.UUID | None = None
    practitioner_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status


class EncounterView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_class: str
    status: str
    clinic_id: uuid.UUID | None
    practitioner_id: uuid.UUID | None
    payer_type: str
    branch_id: uuid.UUID | None
    started_at: datetime
    ended_at: datetime | None


_COLUMNS = (
    "id, patient_id, encounter_class, status, clinic_id, practitioner_id, payer_type, "
    "branch_id, started_at, ended_at"
)

_SCOPED = branch_scope.clause("branch_id")


def _view(row: RowMapping) -> EncounterView:
    return EncounterView(**dict(row))


def _exists(conn: Connection, sql: str, value: uuid.UUID) -> bool:
    return conn.execute(text(sql), {"v": value}).scalar_one_or_none() is not None


def _not_found() -> ApiError:
    return ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")


def _can_create(staff: StaffContext, encounter_class: str) -> None:
    # Perawat triase boleh mendaftarkan pasien IGD; kelas lain lewat pendaftaran.
    allowed = (REGISTER, "triage.write") if encounter_class == "EMER" else (REGISTER,)
    staff.require_any(*allowed)


@router.post("/api/v1/encounters", status_code=status.HTTP_201_CREATED)
def create_encounter(body: EncounterCreate, staff: Staff, conn: Conn) -> EncounterView:
    _can_create(staff, body.encounter_class)
    return open_encounter(conn, body, staff, branch_scope.staff_branch(conn, staff))


def open_encounter(
    conn: Connection,
    body: EncounterCreate,
    actor: StaffContext | PatientContext,
    scope_branch: uuid.UUID | None,
) -> EncounterView:
    """Satu jalur buat kunjungan; izin/kepemilikan dicek pemanggil (staf / pasien ADR-0040)."""
    if body.encounter_class == "AMB" and body.clinic_id is None:
        raise ApiError(422, "CLINIC_REQUIRED", "Kunjungan rawat jalan wajib memilih poli.")
    if not _exists(conn, "SELECT 1 FROM patients WHERE id = :v AND is_active", body.patient_id):
        raise ApiError(422, "UNKNOWN_PATIENT", "Pasien tidak ditemukan atau nonaktif.")
    branch = branch_scope.assign(conn, scope_branch, body.branch_id)
    if body.clinic_id:
        clinic = conn.execute(
            text("SELECT branch_id FROM clinics WHERE id = :v AND is_active"), {"v": body.clinic_id}
        ).one_or_none()
        if clinic is None:
            raise ApiError(422, "UNKNOWN_CLINIC", "Poli tidak ditemukan atau nonaktif.")
        if clinic.branch_id is not None:
            if branch is None:
                branch = clinic.branch_id
            elif clinic.branch_id != branch:
                raise ApiError(422, "CLINIC_BRANCH_MISMATCH", "Poli bukan milik cabang ini.")
    if body.practitioner_id and not _exists(
        conn, "SELECT 1 FROM staff_users WHERE id = :v AND is_active", body.practitioner_id
    ):
        raise ApiError(422, "UNKNOWN_PRACTITIONER", "Tenaga medis tidak ditemukan atau nonaktif.")

    row = (
        conn.execute(
            text(
                "INSERT INTO encounters (patient_id, encounter_class, status, clinic_id, "  # noqa: S608 - konstan
                "practitioner_id, payer_type, branch_id, created_by, created_by_account) "
                "VALUES (:p, :c, 'arrived', :clinic, :pr, :payer, :br, :by, :acc) "
                f"RETURNING {_COLUMNS}"
            ),
            {
                "p": body.patient_id,
                "c": body.encounter_class,
                "clinic": body.clinic_id,
                "pr": body.practitioner_id,
                "payer": body.payer_type,
                "br": branch,
                "by": None if isinstance(actor, PatientContext) else actor.user_id,
                "acc": actor.account_id if isinstance(actor, PatientContext) else None,
            },
        )
        .mappings()
        .one()
    )
    audit.record(
        conn,
        actor,
        "encounter.create",
        ("encounter", str(row["id"])),
        {"patient_id": str(body.patient_id), "class": body.encounter_class},
    )
    return _view(row)


@router.get("/api/v1/encounters/{encounter_id}")
def get_encounter(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> EncounterView:
    staff.require_any(READ, REGISTER)
    row = (
        conn.execute(
            text(f"SELECT {_COLUMNS} FROM encounters WHERE id = :id AND {_SCOPED}"),  # noqa: S608 - konstan
            {"id": encounter_id, "scope_branch": branch_scope.staff_branch(conn, staff)},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _not_found()
    audit.record(conn, staff, "encounter.read", ("encounter", str(encounter_id)))
    return _view(row)


@router.post("/api/v1/encounters/{encounter_id}/status")
def change_status(
    encounter_id: uuid.UUID, body: StatusChange, staff: Staff, conn: Conn
) -> EncounterView:
    staff.require_any(*STATUS_PERMISSIONS.get(body.status, ()))
    current = conn.execute(
        text(f"SELECT status FROM encounters WHERE id = :id AND {_SCOPED} FOR UPDATE"),  # noqa: S608 - konstan
        {"id": encounter_id, "scope_branch": branch_scope.staff_branch(conn, staff)},
    ).scalar_one_or_none()
    if current is None:
        raise _not_found()
    if body.status not in TRANSITIONS.get(current, set()):
        raise ApiError(
            409, "INVALID_TRANSITION", "Perubahan status tidak diizinkan dari status saat ini."
        )
    row = (
        conn.execute(
            text(
                "UPDATE encounters SET status = :s, "  # noqa: S608 - konstan
                "ended_at = CASE WHEN :ends THEN now() ELSE ended_at END, "
                "in_progress_at = CASE WHEN :starts "
                "THEN coalesce(in_progress_at, now()) ELSE in_progress_at END "
                f"WHERE id = :id RETURNING {_COLUMNS}"
            ),
            {
                "s": body.status,
                "ends": body.status in ("finished", "cancelled"),
                "starts": body.status == "in-progress",
                "id": encounter_id,
            },
        )
        .mappings()
        .one()
    )
    if body.status in ("finished", "cancelled"):
        # ADR-0014/0015: draf SOAP dan dossier ikut terkunci saat kunjungan ditutup.
        lock_drafts(conn, encounter_id)
        finalize_drafts(conn, encounter_id)
    if body.status == "finished":
        # ADR-0016: antre kirim SATUSEHAT di transaksi yang sama; terkirim saat kredensial ada.
        enqueue_encounter(conn, encounter_id)
    audit.record(
        conn,
        staff,
        "encounter.status",
        ("encounter", str(encounter_id)),
        {"from": current, "to": body.status},
    )
    return _view(row)


@router.get("/api/v1/patients/{patient_id}/encounters")
def list_patient_encounters(
    patient_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[EncounterView]]:
    staff.require_any(READ, REGISTER)
    if not _exists(conn, "SELECT 1 FROM patients WHERE id = :v", patient_id):
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")
    rows = (
        conn.execute(
            text(
                f"SELECT {_COLUMNS} FROM encounters WHERE patient_id = :p AND {_SCOPED} "  # noqa: S608 - konstan
                "ORDER BY started_at DESC LIMIT :n"
            ),
            {
                "p": patient_id,
                "n": LIST_LIMIT,
                "scope_branch": branch_scope.staff_branch(conn, staff),
            },
        )
        .mappings()
        .all()
    )
    audit.record(
        conn, staff, "encounter.list", ("patient", str(patient_id)), {"returned": len(rows)}
    )
    return {"encounters": [_view(r) for r in rows]}
