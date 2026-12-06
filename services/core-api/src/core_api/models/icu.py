"""Domain 06 Intensive Care (PRD §7, ADR-0019).

Flowsheet append-only (trigger di migrasi); koreksi lewat `supersedes_id` / `is_void`.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

BED_PATTERN = r"^[A-Za-z0-9_.-]{1,16}$"
SOURCES = ("igd", "ok", "ranap", "rujukan", "lainnya")
DISPOSITIONS = ("ranap", "pulang", "rujuk", "meninggal", "aps")
VENT_MODES = ("vc_ac", "pc_ac", "simv", "psv", "cpap", "bipap", "hfnc", "lainnya")
INTAKE_ROUTES = ("oral", "enteral", "infus", "transfusi", "obat", "lainnya")
OUTPUT_ROUTES = ("urin", "drain", "ngt", "muntah", "feses", "perdarahan", "iwl", "lainnya")
VITAL_FIELDS = (
    "heart_rate",
    "systolic",
    "diastolic",
    "resp_rate",
    "temperature",
    "spo2",
    "gcs_e",
    "gcs_v",
    "gcs_m",
    "cvp",
    "pain_score",
)
VENT_FIELDS = (
    "mode",
    "fio2",
    "peep",
    "tidal_volume_ml",
    "set_rate",
    "pressure_support",
    "peak_pressure",
    "flow_lpm",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _range(column: str, lo: int, hi: int) -> str:
    return f"{column} IS NULL OR {column} BETWEEN {lo} AND {hi}"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _staff_fk(nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=nullable)


def _admission_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("icu_admissions.id", ondelete="RESTRICT"))


def _void_rule(values: tuple[str, ...]) -> CheckConstraint:
    empty = " AND ".join(f"{v} IS NULL" for v in values)
    return CheckConstraint(
        f"NOT is_void OR (supersedes_id IS NOT NULL AND {empty})", name="void_is_correction"
    )


class IcuAdmission(Base):
    __tablename__ = "icu_admissions"
    __table_args__ = (
        CheckConstraint(f"bed_code ~ '{BED_PATTERN}'", name="bed_format"),
        CheckConstraint(_in("source", SOURCES), name="source_valid"),
        CheckConstraint("status IN ('active', 'discharged')", name="status_valid"),
        CheckConstraint(
            f"disposition IS NULL OR {_in('disposition', DISPOSITIONS)}", name="disposition_valid"
        ),
        CheckConstraint(
            "(status = 'active' AND discharged_at IS NULL AND discharged_by IS NULL "
            "AND disposition IS NULL) OR (status = 'discharged' AND discharged_at IS NOT NULL "
            "AND discharged_by IS NOT NULL AND disposition IS NOT NULL)",
            name="discharge_complete",
        ),
        CheckConstraint(
            "discharged_at IS NULL OR discharged_at >= admitted_at", name="discharge_after_admit"
        ),
        Index(
            "uq_icu_admissions_active_encounter",
            "encounter_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_icu_admissions_active_bed",
            "bed_code",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_icu_admissions_patient", "patient_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    bed_code: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'active'"))
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    admitted_by: Mapped[uuid.UUID] = _staff_fk()
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discharged_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    disposition: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = _now()


class _Flow:
    """Kolom bersama flowsheet: episode, waktu, pencatat, koreksi."""

    id: Mapped[uuid.UUID] = _uuid_pk()
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[uuid.UUID] = _staff_fk()
    is_void: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = _now()


class IcuVitalFlow(_Flow, Base):
    __tablename__ = "icu_vital_flows"
    __table_args__ = (
        CheckConstraint(_range("heart_rate", 0, 300), name="hr_range"),
        CheckConstraint(_range("systolic", 0, 300), name="sbp_range"),
        CheckConstraint(_range("diastolic", 0, 250), name="dbp_range"),
        CheckConstraint(
            "systolic IS NULL OR diastolic IS NULL OR diastolic < systolic", name="bp_order"
        ),
        CheckConstraint("(systolic IS NULL) = (diastolic IS NULL)", name="bp_pair"),
        CheckConstraint(_range("resp_rate", 0, 80), name="rr_range"),
        CheckConstraint("temperature IS NULL OR temperature BETWEEN 25 AND 45", name="temp_range"),
        CheckConstraint(_range("spo2", 0, 100), name="spo2_range"),
        CheckConstraint(_range("gcs_e", 1, 4), name="gcs_e_range"),
        CheckConstraint(_range("gcs_v", 1, 5), name="gcs_v_range"),
        CheckConstraint(_range("gcs_m", 1, 6), name="gcs_m_range"),
        CheckConstraint(
            "(gcs_e IS NULL) = (gcs_v IS NULL) AND (gcs_v IS NULL) = (gcs_m IS NULL)",
            name="gcs_complete",
        ),
        CheckConstraint(_range("cvp", -10, 40), name="cvp_range"),
        CheckConstraint(_range("pain_score", 0, 10), name="pain_range"),
        CheckConstraint(
            "is_void OR num_nonnulls(" + ", ".join(VITAL_FIELDS) + ") > 0", name="has_value"
        ),
        _void_rule(VITAL_FIELDS),
        Index("ix_icu_vital_flows_time", "admission_id", "observed_at"),
    )

    admission_id: Mapped[uuid.UUID] = _admission_fk()
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("icu_vital_flows.id", ondelete="RESTRICT"), unique=True
    )
    heart_rate: Mapped[int | None] = mapped_column(Integer)
    systolic: Mapped[int | None] = mapped_column(Integer)
    diastolic: Mapped[int | None] = mapped_column(Integer)
    resp_rate: Mapped[int | None] = mapped_column(Integer)
    temperature: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    spo2: Mapped[int | None] = mapped_column(Integer)
    gcs_e: Mapped[int | None] = mapped_column(Integer)
    gcs_v: Mapped[int | None] = mapped_column(Integer)
    gcs_m: Mapped[int | None] = mapped_column(Integer)
    cvp: Mapped[int | None] = mapped_column(Integer)
    pain_score: Mapped[int | None] = mapped_column(Integer)


class VentilatorLog(_Flow, Base):
    __tablename__ = "ventilator_logs"
    __table_args__ = (
        CheckConstraint(f"mode IS NULL OR {_in('mode', VENT_MODES)}", name="mode_valid"),
        CheckConstraint("is_void OR mode IS NOT NULL", name="mode_required"),
        CheckConstraint(_range("fio2", 21, 100), name="fio2_range"),
        CheckConstraint(_range("peep", 0, 30), name="peep_range"),
        CheckConstraint(_range("tidal_volume_ml", 0, 2000), name="vt_range"),
        CheckConstraint(_range("set_rate", 0, 80), name="rate_range"),
        CheckConstraint(_range("pressure_support", 0, 50), name="ps_range"),
        CheckConstraint(_range("peak_pressure", 0, 80), name="pip_range"),
        CheckConstraint(_range("flow_lpm", 0, 80), name="flow_range"),
        _void_rule(VENT_FIELDS),
        Index("ix_ventilator_logs_time", "admission_id", "observed_at"),
    )

    admission_id: Mapped[uuid.UUID] = _admission_fk()
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ventilator_logs.id", ondelete="RESTRICT"), unique=True
    )
    mode: Mapped[str | None] = mapped_column(String(16))
    fio2: Mapped[int | None] = mapped_column(Integer)
    peep: Mapped[int | None] = mapped_column(Integer)
    tidal_volume_ml: Mapped[int | None] = mapped_column(Integer)
    set_rate: Mapped[int | None] = mapped_column(Integer)
    pressure_support: Mapped[int | None] = mapped_column(Integer)
    peak_pressure: Mapped[int | None] = mapped_column(Integer)
    flow_lpm: Mapped[int | None] = mapped_column(Integer)


class IcuFluidBalance(_Flow, Base):
    __tablename__ = "icu_fluid_balances"
    __table_args__ = (
        CheckConstraint(
            "direction IS NULL OR direction IN ('intake', 'output')", name="direction_valid"
        ),
        CheckConstraint(
            f"route IS NULL OR (direction = 'intake' AND {_in('route', INTAKE_ROUTES)}) "
            f"OR (direction = 'output' AND {_in('route', OUTPUT_ROUTES)})",
            name="route_valid",
        ),
        CheckConstraint(
            "is_void OR (direction IS NOT NULL AND route IS NOT NULL AND volume_ml IS NOT NULL)",
            name="entry_complete",
        ),
        CheckConstraint(_range("volume_ml", 1, 10000), name="volume_range"),
        _void_rule(("direction", "route", "volume_ml")),
        Index("ix_icu_fluid_balances_time", "admission_id", "observed_at"),
    )

    admission_id: Mapped[uuid.UUID] = _admission_fk()
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("icu_fluid_balances.id", ondelete="RESTRICT"), unique=True
    )
    direction: Mapped[str | None] = mapped_column(String(8))
    route: Mapped[str | None] = mapped_column(String(16))
    volume_ml: Mapped[int | None] = mapped_column(Integer)
