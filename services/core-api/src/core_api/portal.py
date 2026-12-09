"""Domain 13 Patient Portal (ADR-0026), sisi staf: akun & kartu digital, booking poli,
check-in (manual / pindai kartu), pre-visit intake, recovery check-in.

Tanpa izin baru. Audit hanya id; card_token, keluhan, alergi, obat, catatan, kondisi, nyeri
tidak diaudit. Sisi pasien di `patient_portal.py` (ADR-0040) memakai helper di sini.
"""

import secrets
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit, branch_scope
from core_api.api_management import WaMessageView, queue_wa_message
from core_api.config import Settings, get_settings
from core_api.edge_auth import PatientContext, Staff, StaffContext
from core_api.encounters import EncounterCreate, open_encounter
from core_api.errors import ApiError, unconfigured
from core_api.hr import staff_today
from core_api.patients import READ, REGISTER, Conn

QUEUE = "queue.poli.manage"
BOOK_READ = (REGISTER, QUEUE, READ)
INTAKE_WRITE = (REGISTER, "triage.write")
INTAKE_READ = (*INTAKE_WRITE, READ)
RECOVERY_WRITE = ("nursing.care.write", "crm.manage")
RECOVERY_READ = (*RECOVERY_WRITE, READ)

router = APIRouter(tags=["portal"])
SettingsDep = Annotated[Settings, Depends(get_settings)]

BookingChannel = Literal["loket", "telepon", "whatsapp"]
Payer = Literal["umum", "bpjs", "asuransi"]
AppointmentStatus = Literal["booked", "checked_in", "cancelled", "no_show"]
Condition = Literal["membaik", "sama", "memburuk"]
Adherence = Literal["teratur", "terlewat", "berhenti", "tidak_ada_obat"]
CheckinChannel = Literal["telepon", "whatsapp", "kunjungan"]


class _PortalIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _invalid_status() -> ApiError:
    return ApiError(409, "PORTAL_INVALID_STATUS", "Status tidak mengizinkan aksi ini.")


Actor = StaffContext | PatientContext


def actor_ids(actor: Actor) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """(staff_users.id, patient_accounts.id) untuk kolom pelaku berpasangan (ADR-0040)."""
    if isinstance(actor, PatientContext):
        return None, actor.account_id
    return actor.user_id, None


# ---------- akun & kartu digital ----------


class PortalAccountView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    status: str
    card_token: str
    verified_by_name: str
    verified_at: datetime
    suspended_at: datetime | None


class PortalAccountCreate(_PortalIn):
    patient_id: uuid.UUID


_A_SELECT = (
    "SELECT a.id, a.patient_id, pt.full_name AS patient_name, pt.mrn, a.status, a.card_token, "
    "u.full_name AS verified_by_name, a.verified_at, a.suspended_at FROM patient_accounts a "
    "JOIN patients pt ON pt.id = a.patient_id JOIN staff_users u ON u.id = a.verified_by"
)


def _account(conn: Connection, where: str, value: uuid.UUID) -> PortalAccountView:
    row = conn.execute(text(f"{_A_SELECT} WHERE {where} = :v"), {"v": value}).mappings().first()
    if row is None:
        raise ApiError(404, "PORTAL_ACCOUNT_NOT_FOUND", "Akun portal tidak ditemukan.")
    return PortalAccountView(**dict(row))


@router.post("/api/v1/portal/accounts", status_code=status.HTTP_201_CREATED)
def create_account(body: PortalAccountCreate, staff: Staff, conn: Conn) -> PortalAccountView:
    """Buat akun setelah verifikasi identitas di loket; pasien wajib aktif & punya nomor HP."""
    staff.require_any(REGISTER)
    patient = conn.execute(
        text("SELECT phone FROM patients WHERE id = :id AND is_active"), {"id": body.patient_id}
    ).one_or_none()
    if patient is None:
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan atau nonaktif.")
    if not patient.phone:
        raise ApiError(422, "PORTAL_PHONE_REQUIRED", "Nomor HP pasien wajib diisi untuk OTP.")
    try:
        with conn.begin_nested():
            account_id = conn.execute(
                text(
                    "INSERT INTO patient_accounts (patient_id, card_token, verified_by) "
                    "VALUES (:p, :t, :by) RETURNING id"
                ),
                {"p": body.patient_id, "t": secrets.token_urlsafe(32), "by": staff.user_id},
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "PORTAL_ACCOUNT_EXISTS", "Pasien ini sudah punya akun portal.") from exc
    audit.record(conn, staff, "portal.account.create", ("patient_account", str(account_id)), {})
    return _account(conn, "a.id", account_id)


@router.get("/api/v1/portal/accounts/by-patient/{patient_id}")
def get_account_by_patient(patient_id: uuid.UUID, staff: Staff, conn: Conn) -> PortalAccountView:
    staff.require_any(REGISTER)
    return _account(conn, "a.patient_id", patient_id)


_ACCOUNT_ACTIONS = {
    "suspend": ("active", "status = 'suspended', suspended_at = now()"),
    "activate": ("suspended", "status = 'active', suspended_at = NULL"),
    "reissue-card": (None, "card_token = :t"),
}


@router.post("/api/v1/portal/accounts/{account_id}/{action}")
def account_action(
    account_id: uuid.UUID,
    action: Literal["suspend", "activate", "reissue-card"],
    staff: Staff,
    conn: Conn,
) -> PortalAccountView:
    """Bekukan/aktifkan akun atau terbitkan ulang kartu (token lama langsung tak berlaku)."""
    staff.require_any(REGISTER)
    current = conn.execute(
        text("SELECT status FROM patient_accounts WHERE id = :id FOR UPDATE"), {"id": account_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "PORTAL_ACCOUNT_NOT_FOUND", "Akun portal tidak ditemukan.")
    required, assignment = _ACCOUNT_ACTIONS[action]
    if required is not None and current != required:
        raise _invalid_status()
    conn.execute(
        text(f"UPDATE patient_accounts SET {assignment} WHERE id = :id"),  # noqa: S608 - konstan
        {"id": account_id, "t": secrets.token_urlsafe(32)},
    )
    audit.record(
        conn,
        staff,
        f"portal.account.{action.replace('-', '_')}",
        ("patient_account", str(account_id)),
        {},
    )
    return _account(conn, "a.id", account_id)


# ---------- booking ----------


class PortalAppointmentView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    doctor_schedule_id: uuid.UUID
    clinic_id: uuid.UUID
    clinic_name: str
    doctor_name: str
    start_time: time
    end_time: time
    appointment_date: date
    queue_number: int
    channel: str
    payer_type: str
    status: str
    encounter_id: uuid.UUID | None
    cancel_reason: str | None
    has_intake: bool
    booked_at: datetime


class PortalAppointmentCreate(_PortalIn):
    patient_id: uuid.UUID
    doctor_schedule_id: uuid.UUID
    appointment_date: date
    channel: BookingChannel
    payer_type: Payer


class PortalAppointmentReschedule(_PortalIn):
    doctor_schedule_id: uuid.UUID
    appointment_date: date


class PortalAppointmentCancel(_PortalIn):
    reason: str = Field(min_length=1, max_length=500)


class PortalCardCheckin(_PortalIn):
    card_token: str = Field(min_length=1, max_length=64)


_B_SELECT = (
    "SELECT b.id, b.patient_id, pt.full_name AS patient_name, pt.mrn, b.doctor_schedule_id, "
    "s.clinic_id, c.name AS clinic_name, e.full_name AS doctor_name, s.start_time, s.end_time, "
    "b.appointment_date, b.queue_number, b.channel, b.payer_type, b.status, b.encounter_id, "
    "b.cancel_reason, EXISTS (SELECT 1 FROM previsit_intakes i WHERE i.appointment_id = b.id) "
    "AS has_intake, b.booked_at FROM online_appointments b "
    "JOIN patients pt ON pt.id = b.patient_id "
    "JOIN doctor_schedules s ON s.id = b.doctor_schedule_id "
    "JOIN clinics c ON c.id = s.clinic_id JOIN employees e ON e.id = s.employee_id"
)


def _appointment(conn: Connection, appointment_id: uuid.UUID) -> PortalAppointmentView:
    row = conn.execute(text(f"{_B_SELECT} WHERE b.id = :id"), {"id": appointment_id}).mappings()
    return PortalAppointmentView(**dict(row.one()))


def _lock_appointment(conn: Connection, appointment_id: uuid.UUID) -> object:
    row = conn.execute(
        text(
            "SELECT id, patient_id, doctor_schedule_id, appointment_date, payer_type, status "
            "FROM online_appointments WHERE id = :id FOR UPDATE"
        ),
        {"id": appointment_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "PORTAL_APPOINTMENT_NOT_FOUND", "Booking tidak ditemukan.")
    return row


def _slot(
    conn: Connection,
    schedule_id: uuid.UUID,
    on: date,
    patient_id: uuid.UUID,
    today: date,
    exclude: uuid.UUID | None = None,
) -> int:
    """Validasi slot di bawah kunci jadwal; kembalikan nomor antrean berikutnya."""
    if on < today:
        raise ApiError(422, "PORTAL_DATE_PAST", "Tanggal booking sudah lewat.")
    sched = conn.execute(
        text(
            "SELECT weekday, quota, valid_from, valid_until FROM doctor_schedules "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": schedule_id},
    ).one_or_none()
    if sched is None:
        raise ApiError(404, "SCHEDULE_NOT_FOUND", "Jadwal dokter tidak ditemukan.")
    if (
        sched.weekday != on.isoweekday()
        or on < sched.valid_from
        or (sched.valid_until is not None and on > sched.valid_until)
    ):
        raise ApiError(422, "PORTAL_SCHEDULE_UNAVAILABLE", "Jadwal tidak berlaku pada tanggal itu.")
    params = {"s": schedule_id, "d": on, "p": patient_id, "x": exclude}
    stats = conn.execute(
        text(
            "SELECT count(*) FILTER (WHERE status IN ('booked', 'checked_in') "
            "AND id IS DISTINCT FROM :x) AS active, "
            "count(*) FILTER (WHERE status IN ('booked', 'checked_in') AND patient_id = :p "
            "AND id IS DISTINCT FROM :x) AS mine, "
            "COALESCE(max(queue_number), 0) AS last FROM online_appointments "
            "WHERE doctor_schedule_id = :s AND appointment_date = :d"
        ),
        params,
    ).one()
    if stats.mine:
        raise ApiError(409, "PORTAL_DUPLICATE_BOOKING", "Pasien sudah punya booking di jadwal ini.")
    if sched.quota is not None and stats.active >= sched.quota:
        raise ApiError(409, "PORTAL_QUOTA_FULL", "Kuota jadwal pada tanggal itu sudah penuh.")
    return stats.last + 1


@router.post("/api/v1/portal/appointments", status_code=status.HTTP_201_CREATED)
def create_appointment(
    body: PortalAppointmentCreate, staff: Staff, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    staff.require_any(REGISTER)
    active = conn.execute(
        text("SELECT 1 FROM patients WHERE id = :id AND is_active"), {"id": body.patient_id}
    ).first()
    if active is None:
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan atau nonaktif.")
    number = _slot(
        conn,
        body.doctor_schedule_id,
        body.appointment_date,
        body.patient_id,
        staff_today(conn, staff, settings),
    )
    appointment_id = conn.execute(
        text(
            "INSERT INTO online_appointments (patient_id, doctor_schedule_id, appointment_date, "
            "queue_number, channel, payer_type, booked_by) "
            "VALUES (:p, :s, :d, :q, :ch, :pay, :by) RETURNING id"
        ),
        {
            "p": body.patient_id,
            "s": body.doctor_schedule_id,
            "d": body.appointment_date,
            "q": number,
            "ch": body.channel,
            "pay": body.payer_type,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(
        conn, staff, "portal.appointment.create", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


@router.get("/api/v1/portal/appointments")
def list_appointments(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    on: Annotated[date | None, Query(description="Tanggal; default hari ini")] = None,
    clinic_id: uuid.UUID | None = None,
    status_: Annotated[AppointmentStatus | None, Query(alias="status")] = None,
) -> list[PortalAppointmentView]:
    """Antrean booking per tanggal, urut jam praktik lalu nomor antrean."""
    staff.require_any(*BOOK_READ)
    clauses = ["b.appointment_date = :on"]
    params: dict[str, object] = {"on": on or staff_today(conn, staff, settings)}
    if clinic_id:
        clauses.append("s.clinic_id = :c")
        params["c"] = clinic_id
    if status_:
        clauses.append("b.status = :st")
        params["st"] = status_
    rows = conn.execute(
        text(
            f"{_B_SELECT} WHERE {' AND '.join(clauses)} "  # noqa: S608 - konstan
            "ORDER BY s.start_time, c.name, b.queue_number LIMIT 500"
        ),
        params,
    ).mappings()
    return [PortalAppointmentView(**dict(r)) for r in rows]


@router.post("/api/v1/portal/appointments/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: uuid.UUID,
    body: PortalAppointmentReschedule,
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
) -> PortalAppointmentView:
    """Pindah jadwal/tanggal selama masih `booked`; nomor antrean baru."""
    staff.require_any(REGISTER, QUEUE)
    current = _lock_appointment(conn, appointment_id)
    if current.status != "booked":  # type: ignore[attr-defined]
        raise _invalid_status()
    number = _slot(
        conn,
        body.doctor_schedule_id,
        body.appointment_date,
        current.patient_id,  # type: ignore[attr-defined]
        staff_today(conn, staff, settings),
        exclude=appointment_id,
    )
    conn.execute(
        text(
            "UPDATE online_appointments SET doctor_schedule_id = :s, appointment_date = :d, "
            "queue_number = :q WHERE id = :id"
        ),
        {
            "id": appointment_id,
            "s": body.doctor_schedule_id,
            "d": body.appointment_date,
            "q": number,
        },
    )
    audit.record(
        conn,
        staff,
        "portal.appointment.reschedule",
        ("online_appointment", str(appointment_id)),
        {},
    )
    return _appointment(conn, appointment_id)


@router.post("/api/v1/portal/appointments/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: uuid.UUID, body: PortalAppointmentCancel, staff: Staff, conn: Conn
) -> PortalAppointmentView:
    staff.require_any(REGISTER, QUEUE)
    if _lock_appointment(conn, appointment_id).status != "booked":  # type: ignore[attr-defined]
        raise _invalid_status()
    conn.execute(
        text(
            "UPDATE online_appointments SET status = 'cancelled', cancel_reason = :r, "
            "closed_by = :by, closed_at = now() WHERE id = :id"
        ),
        {"id": appointment_id, "r": body.reason, "by": staff.user_id},
    )
    audit.record(
        conn, staff, "portal.appointment.cancel", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


@router.post("/api/v1/portal/appointments/{appointment_id}/no-show")
def no_show_appointment(
    appointment_id: uuid.UUID, staff: Staff, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    """Tandai tidak hadir; hanya untuk booking hari ini atau yang sudah lewat."""
    staff.require_any(REGISTER, QUEUE)
    current = _lock_appointment(conn, appointment_id)
    if current.status != "booked":  # type: ignore[attr-defined]
        raise _invalid_status()
    if current.appointment_date > staff_today(conn, staff, settings):  # type: ignore[attr-defined]
        raise ApiError(422, "PORTAL_NOT_YET_DUE", "Booking belum jatuh tempo.")
    conn.execute(
        text(
            "UPDATE online_appointments SET status = 'no_show', closed_by = :by, "
            "closed_at = now() WHERE id = :id"
        ),
        {"id": appointment_id, "by": staff.user_id},
    )
    audit.record(
        conn, staff, "portal.appointment.no_show", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


def _check_in(
    conn: Connection, staff: StaffContext, appointment_id: uuid.UUID, today: date
) -> PortalAppointmentView:
    staff.require_any(REGISTER)
    return check_in(conn, staff, appointment_id, today, branch_scope.staff_branch(conn, staff))


def check_in(
    conn: Connection,
    actor: Actor,
    appointment_id: uuid.UUID,
    today: date,
    scope_branch: uuid.UUID | None,
) -> PortalAppointmentView:
    """Buat kunjungan AMB lewat open_encounter (poli & dokter dari jadwal)."""
    current = _lock_appointment(conn, appointment_id)
    if current.status != "booked":  # type: ignore[attr-defined]
        raise _invalid_status()
    if current.appointment_date != today:  # type: ignore[attr-defined]
        raise ApiError(422, "PORTAL_NOT_TODAY", "Check-in hanya pada tanggal booking.")
    sched = conn.execute(
        text(
            "SELECT s.clinic_id, e.staff_user_id FROM doctor_schedules s "
            "JOIN employees e ON e.id = s.employee_id WHERE s.id = :id"
        ),
        {"id": current.doctor_schedule_id},  # type: ignore[attr-defined]
    ).one()
    encounter = open_encounter(
        conn,
        EncounterCreate(
            patient_id=current.patient_id,  # type: ignore[attr-defined]
            encounter_class="AMB",
            payer_type=current.payer_type,  # type: ignore[attr-defined]
            clinic_id=sched.clinic_id,
            practitioner_id=sched.staff_user_id,
        ),
        actor,
        scope_branch,
    )
    by, acc = actor_ids(actor)
    conn.execute(
        text(
            "UPDATE online_appointments SET status = 'checked_in', encounter_id = :e, "
            "closed_by = :by, closed_by_account = :acc, closed_at = now() WHERE id = :id"
        ),
        {"id": appointment_id, "e": encounter.id, "by": by, "acc": acc},
    )
    audit.record(
        conn, actor, "portal.appointment.check_in", ("online_appointment", str(appointment_id)), {}
    )
    return _appointment(conn, appointment_id)


@router.post("/api/v1/portal/appointments/{appointment_id}/check-in")
def check_in_appointment(
    appointment_id: uuid.UUID, staff: Staff, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    return _check_in(conn, staff, appointment_id, staff_today(conn, staff, settings))


@router.post("/api/v1/portal/check-in")
def check_in_by_card(
    body: PortalCardCheckin, staff: Staff, conn: Conn, settings: SettingsDep
) -> PortalAppointmentView:
    """Pindai QR kartu di loket/kiosk: tepat satu booking `booked` hari ini."""
    staff.require_any(REGISTER)
    today = staff_today(conn, staff, settings)
    patient_id = conn.execute(
        text("SELECT patient_id FROM patient_accounts WHERE card_token = :t AND status = 'active'"),
        {"t": body.card_token},
    ).scalar_one_or_none()
    if patient_id is None:
        raise ApiError(404, "PORTAL_CARD_INVALID", "Kartu tidak dikenal atau akun dibekukan.")
    ids = list(
        conn.execute(
            text(
                "SELECT id FROM online_appointments WHERE patient_id = :p "
                "AND appointment_date = :d AND status = 'booked'"
            ),
            {"p": patient_id, "d": today},
        ).scalars()
    )
    if not ids:
        raise ApiError(404, "PORTAL_NO_APPOINTMENT_TODAY", "Tidak ada booking untuk hari ini.")
    if len(ids) > 1:
        raise ApiError(
            409, "PORTAL_AMBIGUOUS_APPOINTMENT", "Ada lebih dari satu booking; pilih manual."
        )
    return _check_in(conn, staff, ids[0], today)


# ---------- pre-visit intake ----------


class PortalIntakeCreate(_PortalIn):
    chief_complaint: str = Field(min_length=1, max_length=1000)
    symptom_days: int | None = Field(default=None, ge=0, le=3650)
    allergies: str | None = Field(default=None, max_length=500)
    current_medications: str | None = Field(default=None, max_length=1000)


class PortalIntakeView(BaseModel):
    id: uuid.UUID
    appointment_id: uuid.UUID
    patient_id: uuid.UUID
    chief_complaint: str
    symptom_days: int | None
    allergies: str | None
    current_medications: str | None
    recorded_by_name: str
    recorded_at: datetime


_I_SELECT = (
    "SELECT i.id, i.appointment_id, i.patient_id, i.chief_complaint, i.symptom_days, "
    "i.allergies, i.current_medications, "
    "COALESCE(u.full_name, 'Pasien (portal)') AS recorded_by_name, i.recorded_at "
    "FROM previsit_intakes i LEFT JOIN staff_users u ON u.id = i.recorded_by"
)


@router.post(
    "/api/v1/portal/appointments/{appointment_id}/intake", status_code=status.HTTP_201_CREATED
)
def create_intake(
    appointment_id: uuid.UUID, body: PortalIntakeCreate, staff: Staff, conn: Conn
) -> PortalIntakeView:
    """Satu intake per booking (append-only), sebelum/saat check-in."""
    staff.require_any(*INTAKE_WRITE)
    return add_intake(conn, staff, _lock_appointment(conn, appointment_id), body)


def add_intake(
    conn: Connection, actor: Actor, current: object, body: PortalIntakeCreate
) -> PortalIntakeView:
    """`current` = baris `_lock_appointment` (sudah terkunci, kepemilikan dicek pemanggil)."""
    if current.status not in ("booked", "checked_in"):  # type: ignore[attr-defined]
        raise _invalid_status()
    by, acc = actor_ids(actor)
    try:
        with conn.begin_nested():
            intake_id = conn.execute(
                text(
                    "INSERT INTO previsit_intakes (appointment_id, patient_id, chief_complaint, "
                    "symptom_days, allergies, current_medications, recorded_by, "
                    "recorded_by_account) VALUES (:a, :p, :cc, :sd, :al, :med, :by, :acc) "
                    "RETURNING id"
                ),
                {
                    "a": current.id,  # type: ignore[attr-defined]
                    "p": current.patient_id,  # type: ignore[attr-defined]
                    "cc": body.chief_complaint,
                    "sd": body.symptom_days,
                    "al": body.allergies,
                    "med": body.current_medications,
                    "by": by,
                    "acc": acc,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "PORTAL_INTAKE_EXISTS", "Booking ini sudah punya intake.") from exc
    audit.record(conn, actor, "portal.intake.create", ("previsit_intake", str(intake_id)), {})
    row = conn.execute(text(f"{_I_SELECT} WHERE i.id = :id"), {"id": intake_id}).mappings()
    return PortalIntakeView(**dict(row.one()))


@router.get("/api/v1/encounters/{encounter_id}/intake")
def get_encounter_intake(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> PortalIntakeView:
    """Layar perawat/dokter: intake dari booking yang menghasilkan kunjungan ini."""
    staff.require_any(*INTAKE_READ)
    row = (
        conn.execute(
            text(
                f"{_I_SELECT} JOIN online_appointments b ON b.id = i.appointment_id "
                "WHERE b.encounter_id = :id"
            ),
            {"id": encounter_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError(404, "PORTAL_INTAKE_NOT_FOUND", "Kunjungan ini tidak punya intake.")
    return PortalIntakeView(**dict(row))


# ---------- recovery check-in ----------


class RecoveryCheckinCreate(_PortalIn):
    encounter_id: uuid.UUID
    condition: Condition
    pain_score: int | None = Field(default=None, ge=0, le=10)
    medication_adherence: Adherence
    note: str | None = Field(default=None, max_length=1000)
    channel: CheckinChannel


class RecoveryCheckinView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    condition: str
    pain_score: int | None
    medication_adherence: str
    note: str | None
    channel: str
    recorded_by_name: str
    recorded_at: datetime


class MedicationReminderRequest(_PortalIn):
    consent_confirmed: Literal[True]
    idempotency_key: uuid.UUID


_R_SELECT = (
    "SELECT r.id, r.encounter_id, r.patient_id, pt.full_name AS patient_name, pt.mrn, "
    "r.condition, r.pain_score, r.medication_adherence, r.note, r.channel, "
    "u.full_name AS recorded_by_name, r.recorded_at FROM recovery_checkins r "
    "JOIN patients pt ON pt.id = r.patient_id JOIN staff_users u ON u.id = r.recorded_by"
)


@router.post("/api/v1/portal/recovery-checkins", status_code=status.HTTP_201_CREATED)
def create_recovery_checkin(
    body: RecoveryCheckinCreate, staff: Staff, conn: Conn
) -> RecoveryCheckinView:
    """Catat pemantauan pemulihan; hanya kunjungan `finished` (append-only)."""
    staff.require_any(*RECOVERY_WRITE)
    enc = conn.execute(
        text("SELECT patient_id, status FROM encounters WHERE id = :id"), {"id": body.encounter_id}
    ).one_or_none()
    if enc is None:
        raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
    if enc.status != "finished":
        raise ApiError(409, "PORTAL_ENCOUNTER_NOT_FINISHED", "Kunjungan belum selesai.")
    checkin_id = conn.execute(
        text(
            "INSERT INTO recovery_checkins (encounter_id, patient_id, condition, pain_score, "
            "medication_adherence, note, channel, recorded_by) "
            "VALUES (:e, :p, :c, :pain, :adh, :n, :ch, :by) RETURNING id"
        ),
        {
            "e": body.encounter_id,
            "p": enc.patient_id,
            "c": body.condition,
            "pain": body.pain_score,
            "adh": body.medication_adherence,
            "n": body.note,
            "ch": body.channel,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(conn, staff, "portal.recovery.create", ("recovery_checkin", str(checkin_id)), {})
    row = conn.execute(text(f"{_R_SELECT} WHERE r.id = :id"), {"id": checkin_id}).mappings()
    return RecoveryCheckinView(**dict(row.one()))


@router.get("/api/v1/portal/recovery-checkins")
def list_recovery_checkins(
    staff: Staff,
    conn: Conn,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    condition: Condition | None = None,
    encounter_id: uuid.UUID | None = None,
) -> list[RecoveryCheckinView]:
    """Check-in terbaru (default 7 hari), `memburuk` di atas."""
    staff.require_any(*RECOVERY_READ)
    clauses = ["r.recorded_at >= now() - :span"]
    params: dict[str, object] = {"span": timedelta(days=days)}
    if condition:
        clauses.append("r.condition = :c")
        params["c"] = condition
    if encounter_id:
        clauses.append("r.encounter_id = :e")
        params["e"] = encounter_id
    rows = conn.execute(
        text(
            f"{_R_SELECT} WHERE {' AND '.join(clauses)} "  # noqa: S608 - konstan
            "ORDER BY (r.condition = 'memburuk') DESC, r.recorded_at DESC LIMIT 200"
        ),
        params,
    ).mappings()
    return [RecoveryCheckinView(**dict(r)) for r in rows]


@router.post(
    "/api/v1/portal/encounters/{encounter_id}/medication-reminders",
    status_code=status.HTTP_202_ACCEPTED,
)
def enqueue_medication_reminder(
    encounter_id: uuid.UUID,
    body: MedicationReminderRequest,
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
) -> WaMessageView:
    """Antrekan satu pengingat generik untuk resep yang telah diserahkan."""
    staff.require_any(*RECOVERY_WRITE)
    if not settings.wa_gateway_configured:
        raise unconfigured("WA Gateway")

    encounter = conn.execute(
        text(
            "SELECT e.patient_id, e.status, p.phone, p.is_active, "
            "EXISTS (SELECT 1 FROM prescriptions rx "
            "JOIN prescription_items ri ON ri.prescription_id = rx.id "
            "WHERE rx.encounter_id = e.id AND rx.patient_id = e.patient_id "
            "AND rx.status = 'dispensed') AS has_dispensed_medicine "
            "FROM encounters e JOIN patients p ON p.id = e.patient_id WHERE e.id = :id"
        ),
        {"id": encounter_id},
    ).one_or_none()
    if encounter is None:
        raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
    if encounter.status != "finished":
        raise ApiError(409, "PORTAL_ENCOUNTER_NOT_FINISHED", "Kunjungan belum selesai.")
    if not encounter.is_active:
        raise ApiError(409, "PORTAL_PATIENT_INACTIVE", "Pasien tidak aktif.")
    if not encounter.has_dispensed_medicine:
        raise ApiError(
            409,
            "PORTAL_NO_DISPENSED_MEDICATION",
            "Tidak ada obat yang telah diserahkan pada kunjungan ini.",
        )
    if not encounter.phone:
        raise ApiError(409, "PORTAL_PATIENT_PHONE_MISSING", "Pasien belum memiliki nomor WA.")

    return queue_wa_message(
        conn,
        staff,
        recipient=encounter.phone,
        message_text=(
            "Pengingat dari fasilitas kesehatan: silakan minum obat sesuai petunjuk pada resep. "
            "Jika Anda memiliki pertanyaan, hubungi fasilitas kesehatan."
        ),
        idempotency_key=body.idempotency_key,
        audit_action="portal.medication_reminder.enqueue",
        audit_details={"encounter_id": str(encounter_id), "consent_confirmed": True},
    )
