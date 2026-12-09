"""Portal sisi pasien (B8, ADR-0040): booking/intake/check-in mandiri, resume medis.

Identitas dari security-edge (`Patient`, tanda tangan domain `patient-v1`); pasien hanya
melihat/mengubah barisnya sendiri (baris milik pasien lain = 404). Booking, intake, dan
check-in memakai helper staf di `portal.py`. Audit hanya id; isi intake/resume tidak diaudit.
"""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import Connection, text

from core_api import audit, branch_scope
from core_api.config import Settings
from core_api.dossier_forms import FORMS
from core_api.edge_auth import Patient, PatientContext
from core_api.errors import ApiError
from core_api.patients import Conn
from core_api.portal import (
    _B_SELECT,
    Payer,
    PortalAppointmentCancel,
    PortalAppointmentView,
    PortalIntakeCreate,
    PortalIntakeView,
    SettingsDep,
    _appointment,
    _invalid_status,
    _lock_appointment,
    _PortalIn,
    _slot,
    add_intake,
    check_in,
)

router = APIRouter(tags=["patient-portal"])

# Check-in mandiri hanya di sekitar jam praktik agar kunjungan `arrived` tidak dibuat dari rumah.
CHECKIN_EARLY = timedelta(minutes=60)
RESUME_FORM = "resume_medis"


def _not_found() -> ApiError:
    return ApiError(404, "PORTAL_APPOINTMENT_NOT_FOUND", "Booking tidak ditemukan.")


def _own(conn: Connection, patient: PatientContext, appointment_id: uuid.UUID) -> object:
    row = _lock_appointment(conn, appointment_id)
    if row.patient_id != patient.patient_id:  # type: ignore[attr-defined]
        raise _not_found()
    return row


def _now_at(conn: Connection, settings: Settings, schedule_id: uuid.UUID) -> datetime:
    """Waktu kini di zona cabang poli jadwal (ADR-0034)."""
    branch = conn.execute(
        text(
            "SELECT c.branch_id FROM doctor_schedules s JOIN clinics c ON c.id = s.clinic_id "
            "WHERE s.id = :id"
        ),
        {"id": schedule_id},
    ).scalar_one_or_none()
    return datetime.now(branch_scope.zone(conn, settings, branch))


# ---------- profil & jadwal ----------


class PatientPortalProfile(BaseModel):
    full_name: str
    mrn: str
    birth_date: date


@router.get("/api/v1/patient/profile")
def get_profile(patient: Patient, conn: Conn) -> PatientPortalProfile:
    row = conn.execute(
        text("SELECT full_name, mrn, birth_date FROM patients WHERE id = :id"),
        {"id": patient.patient_id},
    ).mappings()
    return PatientPortalProfile(**dict(row.one()))


class PatientPortalSlot(BaseModel):
    doctor_schedule_id: uuid.UUID
    clinic_name: str
    doctor_name: str
    start_time: time
    end_time: time
    quota: int | None
    booked: int


@router.get("/api/v1/patient/schedules")
def list_schedules(
    patient: Patient,
    conn: Conn,
    settings: SettingsDep,
    on: Annotated[date, Query(description="Tanggal kunjungan")],
) -> list[PatientPortalSlot]:
    """Jadwal dokter yang berlaku pada tanggal itu, dengan jumlah booking aktif."""
    if on < datetime.now(branch_scope.zone(conn, settings, None)).date():
        raise ApiError(422, "PORTAL_DATE_PAST", "Tanggal booking sudah lewat.")
    rows = conn.execute(
        text(
            "SELECT s.id AS doctor_schedule_id, c.name AS clinic_name, e.full_name AS doctor_name, "
            "s.start_time, s.end_time, s.quota, "
            "(SELECT count(*) FROM online_appointments b WHERE b.doctor_schedule_id = s.id "
            "AND b.appointment_date = :on AND b.status IN ('booked', 'checked_in')) AS booked "
            "FROM doctor_schedules s JOIN clinics c ON c.id = s.clinic_id "
            "JOIN employees e ON e.id = s.employee_id "
            "WHERE s.weekday = :wd AND s.valid_from <= :on "
            "AND (s.valid_until IS NULL OR s.valid_until >= :on) AND c.is_active AND e.is_active "
            "ORDER BY c.name, s.start_time LIMIT 200"
        ),
        {"on": on, "wd": on.isoweekday()},
    ).mappings()
    return [PatientPortalSlot(**dict(r)) for r in rows]


# ---------- booking ----------


class PatientPortalBooking(_PortalIn):
    doctor_schedule_id: uuid.UUID
    appointment_date: date
    payer_type: Payer


@router.get("/api/v1/patient/appointments")
def list_my_appointments(patient: Patient, conn: Conn) -> list[PortalAppointmentView]:
    rows = conn.execute(
        text(
            f"{_B_SELECT} WHERE b.patient_id = :p "  # noqa: S608 - konstan
            "ORDER BY b.appointment_date DESC, s.start_time DESC LIMIT 100"
        ),
        {"p": patient.patient_id},
    ).mappings()
    return [PortalAppointmentView(**dict(r)) for r in rows]


@router.post("/api/v1/patient/appointments", status_code=status.HTTP_201_CREATED)
def book(
    body: PatientPortalBooking, patient: Patient, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    """Kanal `portal`; validasi slot & nomor antrean sama dengan booking staf."""
    today = _now_at(conn, settings, body.doctor_schedule_id).date()
    number = _slot(conn, body.doctor_schedule_id, body.appointment_date, patient.patient_id, today)
    appointment_id = conn.execute(
        text(
            "INSERT INTO online_appointments (patient_id, doctor_schedule_id, appointment_date, "
            "queue_number, channel, payer_type, booked_by_account) "
            "VALUES (:p, :s, :d, :q, 'portal', :pay, :acc) RETURNING id"
        ),
        {
            "p": patient.patient_id,
            "s": body.doctor_schedule_id,
            "d": body.appointment_date,
            "q": number,
            "pay": body.payer_type,
            "acc": patient.account_id,
        },
    ).scalar_one()
    audit.record(
        conn, patient, "portal.appointment.create", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


@router.post("/api/v1/patient/appointments/{appointment_id}/cancel")
def cancel_my_appointment(
    appointment_id: uuid.UUID, body: PortalAppointmentCancel, patient: Patient, conn: Conn
) -> PortalAppointmentView:
    if _own(conn, patient, appointment_id).status != "booked":  # type: ignore[attr-defined]
        raise _invalid_status()
    conn.execute(
        text(
            "UPDATE online_appointments SET status = 'cancelled', cancel_reason = :r, "
            "closed_by_account = :acc, closed_at = now() WHERE id = :id"
        ),
        {"id": appointment_id, "r": body.reason, "acc": patient.account_id},
    )
    audit.record(
        conn, patient, "portal.appointment.cancel", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


@router.post(
    "/api/v1/patient/appointments/{appointment_id}/intake", status_code=status.HTTP_201_CREATED
)
def submit_intake(
    appointment_id: uuid.UUID, body: PortalIntakeCreate, patient: Patient, conn: Conn
) -> PortalIntakeView:
    """Kuesioner keluhan awal; satu per booking, append-only."""
    return add_intake(conn, patient, _own(conn, patient, appointment_id), body)


@router.post("/api/v1/patient/appointments/{appointment_id}/check-in")
def self_check_in(
    appointment_id: uuid.UUID, patient: Patient, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    """Hari H, mulai 60 menit sebelum jam praktik sampai jam praktik selesai."""
    current = _own(conn, patient, appointment_id)
    sched = conn.execute(
        text("SELECT start_time, end_time FROM doctor_schedules WHERE id = :id"),
        {"id": current.doctor_schedule_id},  # type: ignore[attr-defined]
    ).one()
    now = _now_at(conn, settings, current.doctor_schedule_id)  # type: ignore[attr-defined]
    on = current.appointment_date  # type: ignore[attr-defined]
    opens = datetime.combine(on, sched.start_time, now.tzinfo) - CHECKIN_EARLY
    closes = datetime.combine(on, sched.end_time, now.tzinfo)
    if current.status == "booked" and not opens <= now <= closes:  # type: ignore[attr-defined]
        raise ApiError(
            422,
            "PORTAL_CHECKIN_WINDOW",
            "Check-in mandiri dibuka 60 menit sebelum jam praktik hingga praktik selesai.",
        )
    return check_in(conn, patient, appointment_id, now.date(), None)


# ---------- kunjungan & unduhan ----------


class PatientPortalVisit(BaseModel):
    id: uuid.UUID
    encounter_class: str
    status: str
    clinic_name: str | None
    started_at: datetime
    ended_at: datetime | None
    has_resume: bool


@router.get("/api/v1/patient/encounters")
def list_my_visits(patient: Patient, conn: Conn) -> list[PatientPortalVisit]:
    rows = conn.execute(
        text(
            "SELECT en.id, en.encounter_class, en.status, c.name AS clinic_name, en.started_at, "
            "en.ended_at, (en.status = 'finished' AND EXISTS (SELECT 1 FROM clinical_dossiers d "
            "WHERE d.encounter_id = en.id AND d.form_code = :f AND d.finalized_at IS NOT NULL)) "
            "AS has_resume FROM encounters en LEFT JOIN clinics c ON c.id = en.clinic_id "
            "WHERE en.patient_id = :p ORDER BY en.started_at DESC LIMIT 100"
        ),
        {"p": patient.patient_id, "f": RESUME_FORM},
    ).mappings()
    return [PatientPortalVisit(**dict(r)) for r in rows]


class PatientResumeField(BaseModel):
    label: str
    value: str


class PatientResume(BaseModel):
    encounter_id: uuid.UUID
    clinic_name: str | None
    started_at: datetime
    ended_at: datetime | None
    doctor_name: str
    finalized_at: datetime
    fields: list[PatientResumeField]


def _display(fld: Any, value: Any) -> str:
    labels = {o.code: o.label for o in fld.options}
    return labels.get(value, str(value))


@router.get("/api/v1/patient/encounters/{encounter_id}/resume")
def get_my_resume(encounter_id: uuid.UUID, patient: Patient, conn: Conn) -> PatientResume:
    """Resume medis final terbaru (addendum terakhir) dari kunjungan selesai milik pasien."""
    row = (
        conn.execute(
            text(
                "SELECT d.id, d.data, d.finalized_at, u.full_name AS doctor_name, en.started_at, "
                "en.ended_at, c.name AS clinic_name FROM encounters en "
                "JOIN clinical_dossiers d ON d.encounter_id = en.id "
                "JOIN staff_users u ON u.id = d.author_id "
                "LEFT JOIN clinics c ON c.id = en.clinic_id "
                "WHERE en.id = :e AND en.patient_id = :p AND en.status = 'finished' "
                "AND d.form_code = :f AND d.finalized_at IS NOT NULL "
                "ORDER BY d.finalized_at DESC LIMIT 1"
            ),
            {"e": encounter_id, "p": patient.patient_id, "f": RESUME_FORM},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "PORTAL_RESUME_NOT_FOUND", "Resume medis belum tersedia.")
    form = FORMS[RESUME_FORM]
    fields = [
        PatientResumeField(label=f.label, value=_display(f, row["data"][f.code]))
        for f in form.fields
        if row["data"].get(f.code) not in (None, "")
    ]
    audit.record(conn, patient, "portal.resume.read", ("clinical_dossier", str(row["id"])), {})
    return PatientResume(
        encounter_id=encounter_id,
        clinic_name=row["clinic_name"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        doctor_name=row["doctor_name"],
        finalized_at=row["finalized_at"],
        fields=fields,
    )


def _not_available(what: str) -> ApiError:
    return ApiError(501, "PORTAL_NOT_AVAILABLE", f"{what} belum tersedia di MYITARU.")


@router.get("/api/v1/patient/results", responses={501: {"description": "Belum tersedia"}})
def list_my_results(patient: Patient) -> list[dict[str, str]]:
    """Domain laboratorium/radiologi belum dibangun: jujur 501, tanpa data contoh."""
    raise _not_available("Hasil laboratorium/radiologi")


@router.get("/api/v1/patient/bills", responses={501: {"description": "Belum tersedia"}})
def list_my_bills(patient: Patient) -> list[dict[str, str]]:
    """Domain billing belum dibangun: jujur 501, tanpa data contoh."""
    raise _not_available("Tagihan")
