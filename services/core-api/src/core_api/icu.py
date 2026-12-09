"""Domain 06 ICU (ADR-0019): admisi, flowsheet vital, ventilator, balance cairan.

Flowsheet append-only; koreksi = baris baru `supersedes_id`, `is_void` menarik baris lama.
Audit hanya id, jenis, dan penanda koreksi. Nilai klinis, bed, disposisi tidak diaudit.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from core_api import audit, branch_scope
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import SettingsDep
from core_api.models.icu import BED_PATTERN, VENT_FIELDS, VITAL_FIELDS
from core_api.patients import READ, Conn

ADMIT = "icu.admission.manage"
VENT = "icu.ventilator.write"
VITALS = "vitals.write"
FLUID = "fluid_balance.write"
ICU_READ = (READ, ADMIT, VENT, VITALS, FLUID)
LIST_LIMIT = 200
FLOW_LIMIT = 500
CLOCK_SKEW = timedelta(minutes=5)
FLUID_DAY_START = time(7)
SHIFTS = (("pagi", 7, 14), ("siang", 14, 21), ("malam", 21, 31))

router = APIRouter(tags=["icu"])

Source = Literal["igd", "ok", "ranap", "rujukan", "lainnya"]
Disposition = Literal["ranap", "pulang", "rujuk", "meninggal", "aps"]
VentMode = Literal["vc_ac", "pc_ac", "simv", "psv", "cpap", "bipap", "hfnc", "lainnya"]
IntakeRoute = Literal["oral", "enteral", "infus", "transfusi", "obat", "lainnya"]
OutputRoute = Literal["urin", "drain", "ngt", "muntah", "feses", "perdarahan", "iwl", "lainnya"]
INTAKE = set(IntakeRoute.__args__)
OUTPUT = set(OutputRoute.__args__)


def _now() -> datetime:
    return datetime.now(UTC)


def _not_future(at: datetime) -> None:
    if at > _now() + CLOCK_SKEW:
        raise ApiError(422, "TIME_IN_FUTURE", "Waktu tidak boleh di masa depan.")


# ---------- admisi ----------


class AdmissionView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    bed_code: str
    source: str
    status: str
    admitted_at: datetime
    admitted_by_name: str
    discharged_at: datetime | None
    disposition: str | None
    last_vital_at: datetime | None
    ventilator_mode: str | None
    last_ventilator_at: datetime | None


def _current(table: str, alias: str) -> str:
    return (
        f"NOT {alias}.is_void AND NOT EXISTS (SELECT 1 FROM {table} x "  # noqa: S608 - konstan
        f"WHERE x.supersedes_id = {alias}.id)"
    )


_ADMISSION_SELECT = (
    "SELECT a.id, a.encounter_id, a.patient_id, pt.full_name AS patient_name, pt.mrn, "  # noqa: S608 - konstan
    "a.bed_code, a.source, a.status, a.admitted_at, u.full_name AS admitted_by_name, "
    "a.discharged_at, a.disposition, "
    "(SELECT max(v.observed_at) FROM icu_vital_flows v WHERE v.admission_id = a.id AND "
    f"{_current('icu_vital_flows', 'v')}) AS last_vital_at, "
    "lv.mode AS ventilator_mode, lv.observed_at AS last_ventilator_at "
    "FROM icu_admissions a JOIN patients pt ON pt.id = a.patient_id "
    "JOIN staff_users u ON u.id = a.admitted_by "
    "LEFT JOIN LATERAL (SELECT g.mode, g.observed_at FROM ventilator_logs g "
    f"WHERE g.admission_id = a.id AND {_current('ventilator_logs', 'g')} "
    "ORDER BY g.observed_at DESC LIMIT 1) lv ON true"
)


def load_admission(conn: Connection, admission_id: uuid.UUID) -> AdmissionView:
    row = (
        conn.execute(text(f"{_ADMISSION_SELECT} WHERE a.id = :id"), {"id": admission_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "ICU_ADMISSION_NOT_FOUND", "Episode ICU tidak ditemukan.")
    return AdmissionView(**dict(row))


class AdmissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    bed_code: str = Field(pattern=BED_PATTERN)
    source: Source
    admitted_at: AwareDatetime | None = None


@router.post("/api/v1/icu/admissions", status_code=status.HTTP_201_CREATED)
def admit(body: AdmissionCreate, staff: Staff, conn: Conn) -> AdmissionView:
    """Admisi ICU untuk kunjungan rawat inap aktif; satu episode aktif per kunjungan dan bed."""
    staff.require_any(ADMIT)
    if encounter_status(conn, body.encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    enc = conn.execute(
        text("SELECT patient_id, encounter_class FROM encounters WHERE id = :id"),
        {"id": body.encounter_id},
    ).one()
    if enc.encounter_class != "IMP":
        raise ApiError(
            409, "ENCOUNTER_NOT_INPATIENT", "Admisi ICU hanya untuk kunjungan rawat inap."
        )
    admitted_at = body.admitted_at or _now()
    _not_future(admitted_at)
    busy = conn.execute(
        text(
            "SELECT bool_or(encounter_id = :e) AS enc, bool_or(bed_code = :b) AS bed "
            "FROM icu_admissions WHERE status = 'active' AND (encounter_id = :e OR bed_code = :b)"
        ),
        {"e": body.encounter_id, "b": body.bed_code},
    ).one()
    if busy.enc:
        raise ApiError(
            409, "ICU_ALREADY_ADMITTED", "Pasien sudah dirawat di ICU pada kunjungan ini."
        )
    if busy.bed:
        raise ApiError(409, "ICU_BED_OCCUPIED", "Bed ICU sedang terisi.")
    try:
        with conn.begin_nested():
            admission_id = conn.execute(
                text(
                    "INSERT INTO icu_admissions (encounter_id, patient_id, bed_code, source, "
                    "admitted_at, admitted_by) VALUES (:e, :p, :b, :s, :at, :by) RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "p": enc.patient_id,
                    "b": body.bed_code,
                    "s": body.source,
                    "at": admitted_at,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "ICU_CONFLICT", "Bed atau kunjungan baru saja diadmisi.") from exc
    audit.record(conn, staff, "icu.admit", ("icu_admission", str(admission_id)), {})
    return load_admission(conn, admission_id)


@router.get("/api/v1/icu/admissions")
def census(
    staff: Staff,
    conn: Conn,
    status_: Annotated[Literal["active", "discharged"], Query(alias="status")] = "active",
) -> dict[str, list[AdmissionView]]:
    """Sensus ICU: aktif urut bed, atau pulang terbaru."""
    staff.require_any(*ICU_READ)
    order = "a.bed_code" if status_ == "active" else "a.discharged_at DESC"
    rows = conn.execute(
        text(f"{_ADMISSION_SELECT} WHERE a.status = :s ORDER BY {order} LIMIT :n"),
        {"s": status_, "n": LIST_LIMIT},
    ).mappings()
    return {"items": [AdmissionView(**dict(r)) for r in rows]}


@router.get("/api/v1/icu/admissions/{admission_id}")
def get_admission(admission_id: uuid.UUID, staff: Staff, conn: Conn) -> AdmissionView:
    staff.require_any(*ICU_READ)
    return load_admission(conn, admission_id)


class Discharge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    disposition: Disposition
    discharged_at: AwareDatetime | None = None


@router.post("/api/v1/icu/admissions/{admission_id}/discharge")
def discharge(admission_id: uuid.UUID, body: Discharge, staff: Staff, conn: Conn) -> AdmissionView:
    staff.require_any(ADMIT)
    row = conn.execute(
        text("SELECT status, admitted_at FROM icu_admissions WHERE id = :id FOR UPDATE"),
        {"id": admission_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "ICU_ADMISSION_NOT_FOUND", "Episode ICU tidak ditemukan.")
    if row.status != "active":
        raise ApiError(409, "ICU_NOT_ACTIVE", "Episode ICU sudah ditutup.")
    at = body.discharged_at or _now()
    _not_future(at)
    if at < row.admitted_at:
        raise ApiError(422, "TIME_BEFORE_ADMISSION", "Waktu pulang sebelum waktu admisi ICU.")
    conn.execute(
        text(
            "UPDATE icu_admissions SET status = 'discharged', discharged_at = :at, "
            "discharged_by = :by, disposition = :d WHERE id = :id"
        ),
        {"at": at, "by": staff.user_id, "d": body.disposition, "id": admission_id},
    )
    audit.record(conn, staff, "icu.discharge", ("icu_admission", str(admission_id)), {})
    return load_admission(conn, admission_id)


# ---------- flowsheet ----------


@dataclass(frozen=True)
class FlowKind:
    table: str
    fields: tuple[str, ...]
    permission: str
    action: str


VITAL = FlowKind("icu_vital_flows", VITAL_FIELDS, VITALS, "icu.vital.create")
VENTILATOR = FlowKind("ventilator_logs", VENT_FIELDS, VENT, "icu.ventilator.create")
FLUID_KIND = FlowKind(
    "icu_fluid_balances", ("direction", "route", "volume_ml"), FLUID, "icu.fluid.create"
)


class FlowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observed_at: AwareDatetime
    supersedes_id: uuid.UUID | None = None
    is_void: bool = False

    def values(self) -> dict[str, object]:
        return self.model_dump(exclude={"observed_at", "supersedes_id", "is_void"})

    @model_validator(mode="after")
    def void_rules(self) -> "FlowIn":
        filled = [k for k, v in self.values().items() if v is not None]
        if self.is_void:
            if self.supersedes_id is None:
                raise ValueError("pembatalan wajib merujuk baris yang dibatalkan")
            if filled:
                raise ValueError("pembatalan tidak boleh berisi nilai")
        elif not filled:
            raise ValueError("isi minimal satu nilai")
        return self


class VitalIn(FlowIn):
    heart_rate: int | None = Field(default=None, ge=0, le=300)
    systolic: int | None = Field(default=None, ge=0, le=300)
    diastolic: int | None = Field(default=None, ge=0, le=250)
    resp_rate: int | None = Field(default=None, ge=0, le=80)
    temperature: Decimal | None = Field(default=None, ge=25, le=45, max_digits=3, decimal_places=1)
    spo2: int | None = Field(default=None, ge=0, le=100)
    gcs_e: int | None = Field(default=None, ge=1, le=4)
    gcs_v: int | None = Field(default=None, ge=1, le=5)
    gcs_m: int | None = Field(default=None, ge=1, le=6)
    cvp: int | None = Field(default=None, ge=-10, le=40)
    pain_score: int | None = Field(default=None, ge=0, le=10)

    @model_validator(mode="after")
    def pairs(self) -> "VitalIn":
        if (self.systolic is None) != (self.diastolic is None):
            raise ValueError("tekanan darah wajib sistolik dan diastolik")
        if self.systolic is not None and self.diastolic >= self.systolic:
            raise ValueError("diastolik harus lebih kecil dari sistolik")
        if len({v is None for v in (self.gcs_e, self.gcs_v, self.gcs_m)}) > 1:
            raise ValueError("GCS wajib lengkap E, V, dan M")
        return self


class VentilatorIn(FlowIn):
    mode: VentMode | None = None
    fio2: int | None = Field(default=None, ge=21, le=100)
    peep: int | None = Field(default=None, ge=0, le=30)
    tidal_volume_ml: int | None = Field(default=None, ge=0, le=2000)
    set_rate: int | None = Field(default=None, ge=0, le=80)
    pressure_support: int | None = Field(default=None, ge=0, le=50)
    peak_pressure: int | None = Field(default=None, ge=0, le=80)
    flow_lpm: int | None = Field(default=None, ge=0, le=80)

    @model_validator(mode="after")
    def mode_required(self) -> "VentilatorIn":
        if not self.is_void and self.mode is None:
            raise ValueError("mode ventilasi wajib diisi")
        return self


class FluidIn(FlowIn):
    direction: Literal["intake", "output"] | None = None
    route: str | None = Field(default=None, max_length=16)
    volume_ml: int | None = Field(default=None, ge=1, le=10_000)

    @model_validator(mode="after")
    def complete(self) -> "FluidIn":
        if self.is_void:
            return self
        if self.direction is None or self.route is None or self.volume_ml is None:
            raise ValueError("arah, rute, dan volume wajib diisi")
        if self.route not in (INTAKE if self.direction == "intake" else OUTPUT):
            raise ValueError("rute tidak sesuai arah cairan")
        return self


class FlowMeta(BaseModel):
    id: uuid.UUID
    observed_at: datetime
    recorded_by_name: str
    supersedes_id: uuid.UUID | None
    created_at: datetime


class VitalView(FlowMeta):
    heart_rate: int | None
    systolic: int | None
    diastolic: int | None
    resp_rate: int | None
    temperature: Decimal | None
    spo2: int | None
    gcs_e: int | None
    gcs_v: int | None
    gcs_m: int | None
    cvp: int | None
    pain_score: int | None
    map: int | None
    gcs_total: int | None


class VentilatorView(FlowMeta):
    mode: str
    fio2: int | None
    peep: int | None
    tidal_volume_ml: int | None
    set_rate: int | None
    pressure_support: int | None
    peak_pressure: int | None
    flow_lpm: int | None


class FluidView(FlowMeta):
    direction: str
    route: str
    volume_ml: int


def _writable(conn: Connection, admission_id: uuid.UUID) -> datetime:
    row = conn.execute(
        text(
            "SELECT encounter_id, status, admitted_at FROM icu_admissions WHERE id = :id FOR SHARE"
        ),
        {"id": admission_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "ICU_ADMISSION_NOT_FOUND", "Episode ICU tidak ditemukan.")
    if row.status != "active":
        raise ApiError(409, "ICU_NOT_ACTIVE", "Episode ICU sudah ditutup.")
    if encounter_status(conn, row.encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    return row.admitted_at


def _select(kind: FlowKind) -> str:
    cols = ", ".join(f"t.{c}" for c in kind.fields)
    return (
        f"SELECT t.id, t.observed_at, u.full_name AS recorded_by_name, t.supersedes_id, "  # noqa: S608 - konstan
        f"t.created_at, {cols} FROM {kind.table} t JOIN staff_users u ON u.id = t.recorded_by "
        f"WHERE t.admission_id = :a AND {_current(kind.table, 't')}"
    )


def _create(
    kind: FlowKind, admission_id: uuid.UUID, body: FlowIn, staff: Staff, conn: Connection
) -> RowMapping:
    staff.require_any(kind.permission)
    admitted_at = _writable(conn, admission_id)
    _not_future(body.observed_at)
    if body.observed_at < admitted_at:
        raise ApiError(422, "TIME_BEFORE_ADMISSION", "Waktu observasi sebelum admisi ICU.")
    if body.supersedes_id is not None:
        target = conn.execute(
            text(
                f"SELECT 1 FROM {kind.table} t WHERE t.id = :s AND t.admission_id = :a "  # noqa: S608 - konstan
                f"AND {_current(kind.table, 't')} FOR UPDATE"
            ),
            {"s": body.supersedes_id, "a": admission_id},
        ).scalar_one_or_none()
        if target is None:
            raise ApiError(
                409, "FLOW_NOT_CORRECTABLE", "Baris tidak ditemukan atau sudah dikoreksi."
            )
    values = body.values()
    cols = ", ".join(values)
    params = ", ".join(f":{c}" for c in values)
    row_id = conn.execute(
        text(
            f"INSERT INTO {kind.table} (admission_id, observed_at, recorded_by, supersedes_id, "  # noqa: S608 - konstan
            f"is_void, {cols}) VALUES (:a, :at, :by, :s, :void, {params}) RETURNING id"
        ),
        {
            "a": admission_id,
            "at": body.observed_at,
            "by": staff.user_id,
            "s": body.supersedes_id,
            "void": body.is_void,
            **values,
        },
    ).scalar_one()
    audit.record(
        conn,
        staff,
        kind.action,
        ("icu_admission", str(admission_id)),
        {"row_id": str(row_id), "correction": body.supersedes_id is not None, "void": body.is_void},
    )
    if body.is_void:
        return {}
    return (
        conn.execute(text(f"{_select(kind)} AND t.id = :id"), {"a": admission_id, "id": row_id})
        .mappings()
        .one()
    )


def _list(
    kind: FlowKind,
    admission_id: uuid.UUID,
    conn: Connection,
    since: datetime | None,
    until: datetime | None,
) -> list[RowMapping]:
    load_admission(conn, admission_id)
    until = until or _now() + CLOCK_SKEW
    since = since or until - timedelta(hours=24)
    return list(
        conn.execute(
            text(
                f"{_select(kind)} AND t.observed_at >= :since AND t.observed_at < :until "
                "ORDER BY t.observed_at DESC, t.created_at DESC LIMIT :n"
            ),
            {"a": admission_id, "since": since, "until": until, "n": FLOW_LIMIT},
        ).mappings()
    )


def _vital(row: RowMapping) -> VitalView:
    sbp, dbp = row["systolic"], row["diastolic"]
    gcs = (row["gcs_e"], row["gcs_v"], row["gcs_m"])
    return VitalView(
        **dict(row),
        map=round((sbp + 2 * dbp) / 3) if sbp is not None else None,
        gcs_total=sum(gcs) if None not in gcs else None,
    )


Since = Annotated[AwareDatetime | None, Query(description="Default: 24 jam sebelum `until`")]
Until = Annotated[AwareDatetime | None, Query(description="Default: sekarang")]
Created = dict[str, object]


@router.post("/api/v1/icu/admissions/{admission_id}/vitals", status_code=status.HTTP_201_CREATED)
def create_vital(
    admission_id: uuid.UUID, body: VitalIn, staff: Staff, conn: Conn
) -> VitalView | None:
    """Catat vital per jam; `supersedes_id` mengoreksi, `is_void` membatalkan (hasil `null`)."""
    row = _create(VITAL, admission_id, body, staff, conn)
    return _vital(row) if row else None


@router.get("/api/v1/icu/admissions/{admission_id}/vitals")
def list_vitals(
    admission_id: uuid.UUID, staff: Staff, conn: Conn, since: Since = None, until: Until = None
) -> dict[str, list[VitalView]]:
    staff.require_any(*ICU_READ)
    return {"items": [_vital(r) for r in _list(VITAL, admission_id, conn, since, until)]}


@router.post(
    "/api/v1/icu/admissions/{admission_id}/ventilator", status_code=status.HTTP_201_CREATED
)
def create_ventilator(
    admission_id: uuid.UUID, body: VentilatorIn, staff: Staff, conn: Conn
) -> VentilatorView | None:
    row = _create(VENTILATOR, admission_id, body, staff, conn)
    return VentilatorView(**dict(row)) if row else None


@router.get("/api/v1/icu/admissions/{admission_id}/ventilator")
def list_ventilator(
    admission_id: uuid.UUID, staff: Staff, conn: Conn, since: Since = None, until: Until = None
) -> dict[str, list[VentilatorView]]:
    staff.require_any(*ICU_READ)
    rows = _list(VENTILATOR, admission_id, conn, since, until)
    return {"items": [VentilatorView(**dict(r)) for r in rows]}


@router.post("/api/v1/icu/admissions/{admission_id}/fluids", status_code=status.HTTP_201_CREATED)
def create_fluid(
    admission_id: uuid.UUID, body: FluidIn, staff: Staff, conn: Conn
) -> FluidView | None:
    row = _create(FLUID_KIND, admission_id, body, staff, conn)
    return FluidView(**dict(row)) if row else None


@router.get("/api/v1/icu/admissions/{admission_id}/fluids")
def list_fluids(
    admission_id: uuid.UUID, staff: Staff, conn: Conn, since: Since = None, until: Until = None
) -> dict[str, list[FluidView]]:
    staff.require_any(*ICU_READ)
    rows = _list(FLUID_KIND, admission_id, conn, since, until)
    return {"items": [FluidView(**dict(r)) for r in rows]}


class RouteTotal(BaseModel):
    direction: str
    route: str
    volume_ml: int


class ShiftTotal(BaseModel):
    shift: Literal["pagi", "siang", "malam"]
    intake_ml: int
    output_ml: int
    balance_ml: int


class FluidSummary(BaseModel):
    day: date
    window_start: datetime
    window_end: datetime
    intake_ml: int
    output_ml: int
    balance_ml: int
    shifts: list[ShiftTotal]
    routes: list[RouteTotal]


@router.get("/api/v1/icu/admissions/{admission_id}/fluid-balance")
def fluid_balance(
    admission_id: uuid.UUID,
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    day: Annotated[
        date | None, Query(description="Hari cairan 07:00–07:00; default berjalan")
    ] = None,
) -> FluidSummary:
    """Rekap balance cairan per hari cairan dan shift (zona faskes, ADR-0019)."""
    staff.require_any(*ICU_READ)
    branch = conn.execute(
        text(
            "SELECT e.branch_id FROM icu_admissions a JOIN encounters e ON e.id = a.encounter_id "
            "WHERE a.id = :id"
        ),
        {"id": admission_id},
    ).scalar_one_or_none()
    tz = branch_scope.zone(conn, settings, branch)
    if day is None:
        local = datetime.now(tz)
        day = local.date() - timedelta(days=1 if local.time() < FLUID_DAY_START else 0)
    start = datetime.combine(day, FLUID_DAY_START, tz)
    end = datetime.combine(day + timedelta(days=1), FLUID_DAY_START, tz)
    rows = _list(FLUID_KIND, admission_id, conn, start, end)
    shifts = {name: [0, 0] for name, _, _ in SHIFTS}
    routes: dict[tuple[str, str], int] = {}
    for r in rows:
        hour = (r["observed_at"] - start).total_seconds() // 3600 + 7
        name = next(n for n, lo, hi in SHIFTS if lo <= hour < hi)
        shifts[name][r["direction"] == "output"] += r["volume_ml"]
        key = (r["direction"], r["route"])
        routes[key] = routes.get(key, 0) + r["volume_ml"]
    intake = sum(v[0] for v in shifts.values())
    output = sum(v[1] for v in shifts.values())
    return FluidSummary(
        day=day,
        window_start=start,
        window_end=end,
        intake_ml=intake,
        output_ml=output,
        balance_ml=intake - output,
        shifts=[
            ShiftTotal(shift=n, intake_ml=i, output_ml=o, balance_ml=i - o)
            for n, (i, o) in shifts.items()
        ],
        routes=[
            RouteTotal(direction=d, route=rt, volume_ml=v) for (d, rt), v in sorted(routes.items())
        ],
    )
