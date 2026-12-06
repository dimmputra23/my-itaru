"""Endpoint admin SATUSEHAT (ADR-0016): status antrean, retry, mapping IHS dan Location.

Audit hanya id/kode; IHS Number dan NIK tidak masuk audit details.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.config import Settings, get_settings
from core_api.edge_auth import Staff
from core_api.errors import ApiError, unconfigured
from core_api.models.interop import IHS_PATTERN
from core_api.patients import REGISTER, Cipher, Conn
from core_api.phi import DecryptionFailed
from core_api.satusehat import SatusehatClient, SatusehatError

router = APIRouter(tags=["satusehat"])
MANAGE = "integration.satusehat.manage"
LIST_LIMIT = 100
SettingsDep = Annotated[Settings, Depends(get_settings)]

_clients: dict[int, SatusehatClient] = {}


def get_client(settings: SettingsDep) -> SatusehatClient | None:
    """Satu klien per objek Settings agar token OAuth ter-cache antar permintaan."""
    if not settings.satusehat_configured:
        return None
    key = id(settings)
    if key not in _clients:
        _clients[key] = SatusehatClient(settings)
    return _clients[key]


Client = Annotated[SatusehatClient | None, Depends(get_client)]
QueueStatus = Literal["pending", "sent", "dead"]


class SatusehatStatus(BaseModel):
    configured: bool
    env: str
    waiting_credentials: bool
    queue: dict[str, int]


class QueueItem(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    resource_type: str
    status: str
    attempts: int
    next_attempt_at: datetime
    last_error_code: str | None
    fhir_id: str | None
    sent_at: datetime | None


class IhsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ihs_number: str = Field(pattern=IHS_PATTERN)


class LocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location_id: str = Field(pattern=IHS_PATTERN)


class Mapped(BaseModel):
    mapped: bool


@router.get("/api/v1/satusehat/status")
def satusehat_status(staff: Staff, conn: Conn, settings: SettingsDep) -> SatusehatStatus:
    staff.require_any(MANAGE)
    counts = {"pending": 0, "sent": 0, "dead": 0}
    for status, n in conn.execute(
        text("SELECT status, count(*) FROM fhir_sync_queue GROUP BY status")
    ):
        counts[status] = n
    return SatusehatStatus(
        configured=settings.satusehat_configured,
        env=settings.satusehat_env,
        waiting_credentials=not settings.satusehat_configured and counts["pending"] > 0,
        queue=counts,
    )


@router.get("/api/v1/satusehat/queue")
def list_queue(
    staff: Staff, conn: Conn, status: Annotated[QueueStatus, Query()] = "pending"
) -> dict[str, list[QueueItem]]:
    staff.require_any(MANAGE)
    rows = conn.execute(
        text(
            "SELECT id, encounter_id, resource_type, status, attempts, next_attempt_at, "
            "last_error_code, fhir_id, sent_at FROM fhir_sync_queue WHERE status = :s "
            "ORDER BY updated_at DESC LIMIT :n"
        ),
        {"s": status, "n": LIST_LIMIT},
    ).mappings()
    return {"items": [QueueItem(**dict(r)) for r in rows]}


@router.post("/api/v1/satusehat/queue/{queue_id}/retry")
def retry_queue_item(queue_id: uuid.UUID, staff: Staff, conn: Conn) -> QueueItem:
    staff.require_any(MANAGE)
    row = (
        conn.execute(
            text(
                "UPDATE fhir_sync_queue SET status = 'pending', attempts = 0, "
                "next_attempt_at = now(), updated_at = now() "
                "WHERE id = :id AND status = 'dead' RETURNING id, encounter_id, resource_type, "
                "status, attempts, next_attempt_at, last_error_code, fhir_id, sent_at"
            ),
            {"id": queue_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(
            409, "NOT_RETRYABLE", "Hanya antrean berstatus gagal (dead) yang bisa diulang."
        )
    audit.record(conn, staff, "satusehat.retry", ("fhir_sync_queue", str(queue_id)))
    return QueueItem(**dict(row))


@router.post("/api/v1/patients/{patient_id}/ihs-lookup")
def lookup_patient_ihs(
    patient_id: uuid.UUID, staff: Staff, conn: Conn, cipher: Cipher, client: Client
) -> Mapped:
    staff.require_any(MANAGE, REGISTER)
    if client is None:
        raise unconfigured("SATUSEHAT")
    blob = conn.execute(
        text("SELECT nik_ciphertext FROM patients WHERE id = :id"), {"id": patient_id}
    ).one_or_none()
    if blob is None:
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")
    if blob[0] is None:
        raise ApiError(422, "NIK_REQUIRED", "Pasien belum memiliki NIK untuk pencarian IHS.")
    try:
        nik = cipher.decrypt(blob[0])
        found = client.find_patient_ihs(nik)
    except DecryptionFailed as exc:
        raise ApiError(500, "NIK_DECRYPT_FAILED", "NIK tidak dapat dibaca.") from exc
    except SatusehatError as exc:
        raise ApiError(
            502, f"SATUSEHAT_{exc.code}", "SATUSEHAT menolak atau tidak dapat dihubungi."
        ) from exc
    if not found:
        raise ApiError(404, "IHS_NOT_FOUND", "Pasien tidak ditemukan di SATUSEHAT.")
    if len(found) > 1:
        raise ApiError(409, "IHS_AMBIGUOUS", "SATUSEHAT mengembalikan lebih dari satu pasien.")
    _upsert(
        conn,
        "INSERT INTO ihs_patient_mappings (patient_id, ihs_number, matched_by) VALUES (:k, :v, :s) "
        "ON CONFLICT (patient_id) DO UPDATE SET ihs_number = EXCLUDED.ihs_number, "
        "matched_by = EXCLUDED.matched_by, matched_at = now()",
        patient_id,
        found[0],
        staff.user_id,
    )
    audit.record(conn, staff, "satusehat.patient_mapping", ("patient", str(patient_id)))
    return Mapped(mapped=True)


@router.put("/api/v1/practitioners/{staff_user_id}/ihs")
def map_practitioner(staff_user_id: uuid.UUID, body: IhsInput, staff: Staff, conn: Conn) -> Mapped:
    staff.require_any(MANAGE)
    if (
        conn.execute(
            text("SELECT 1 FROM staff_users WHERE id = :id"), {"id": staff_user_id}
        ).one_or_none()
        is None
    ):
        raise ApiError(404, "STAFF_NOT_FOUND", "Staf tidak ditemukan.")
    _upsert(
        conn,
        "INSERT INTO ihs_practitioner_mappings (staff_user_id, ihs_number, mapped_by) "
        "VALUES (:k, :v, :s) ON CONFLICT (staff_user_id) DO UPDATE SET "
        "ihs_number = EXCLUDED.ihs_number, mapped_by = EXCLUDED.mapped_by, mapped_at = now()",
        staff_user_id,
        body.ihs_number,
        staff.user_id,
    )
    audit.record(conn, staff, "satusehat.practitioner_mapping", ("staff_user", str(staff_user_id)))
    return Mapped(mapped=True)


@router.put("/api/v1/clinics/{clinic_id}/satusehat-location")
def map_clinic_location(
    clinic_id: uuid.UUID, body: LocationInput, staff: Staff, conn: Conn
) -> Mapped:
    staff.require_any(MANAGE)
    updated = conn.execute(
        text("UPDATE clinics SET satusehat_location_id = :v WHERE id = :id"),
        {"v": body.location_id, "id": clinic_id},
    ).rowcount
    if not updated:
        raise ApiError(404, "CLINIC_NOT_FOUND", "Poli tidak ditemukan.")
    audit.record(conn, staff, "satusehat.location_mapping", ("clinic", str(clinic_id)))
    return Mapped(mapped=True)


def _upsert(conn: Conn, sql: str, key: uuid.UUID, value: str, by: uuid.UUID) -> None:
    try:
        with conn.begin_nested():
            conn.execute(text(sql), {"k": key, "v": value, "s": by})
    except IntegrityError as exc:
        raise ApiError(409, "IHS_ALREADY_MAPPED", "IHS Number sudah dipakai data lain.") from exc
