"""Domain 08 Clinical Nutrition / Gizi (PRD §7, ADR-0021).

Skrining append-only (trigger di migrasi); koreksi = baris baru `supersedes_id`.
Asesmen gizi lengkap (ADIME) tetap di dossier `asesmen_gizi` (ADR-0015), bukan di sini.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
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

SCREEN_METHODS = ("mst", "nrs_2002", "strong_kids")
RISKS = ("rendah", "sedang", "tinggi")
DIET_CODES = (
    "biasa",
    "dm",
    "rendah_garam",
    "rendah_lemak",
    "rendah_protein",
    "tktp",
    "rendah_purin",
    "lambung",
    "hati",
    "cair_jernih",
    "puasa",
    "lainnya",
)
TEXTURES = ("biasa", "lunak", "saring", "cair")
MEAL_TIMES = ("pagi", "selingan_pagi", "siang", "selingan_sore", "malam")
SKIP_REASONS = ("puasa", "pemeriksaan", "pasien_tidak_ada", "menolak", "lainnya")
INTAKES = ("habis", "sebagian", "sedikit", "tidak_dimakan")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _staff_fk(nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=nullable)


def _encounter_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("encounters.id", ondelete="RESTRICT"))


def _patient_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))


class NutritionAssessment(Base):
    """Skrining gizi terstruktur (MST / NRS-2002 / STRONGkids); risiko dihitung server."""

    __tablename__ = "nutrition_assessments"
    __table_args__ = (
        CheckConstraint(_in("method", SCREEN_METHODS), name="method_valid"),
        CheckConstraint(
            "(method = 'mst' AND score BETWEEN 0 AND 5) "
            "OR (method = 'nrs_2002' AND score BETWEEN 0 AND 7) "
            "OR (method = 'strong_kids' AND score BETWEEN 0 AND 5)",
            name="score_range",
        ),
        CheckConstraint(_in("risk", RISKS), name="risk_valid"),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 0.3 AND 400", name="weight_range"),
        CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 20 AND 250", name="height_range"),
        Index("ix_nutrition_assessments_encounter", "encounter_id", "assessed_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter_fk()
    patient_id: Mapped[uuid.UUID] = _patient_fk()
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("nutrition_assessments.id", ondelete="RESTRICT"), unique=True
    )
    method: Mapped[str] = mapped_column(String(16))
    score: Mapped[int] = mapped_column(Integer)
    risk: Mapped[str] = mapped_column(String(8))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assessed_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()


class DietOrder(Base):
    """Order diet rawat inap; satu order aktif per kunjungan, ganti diet = order baru."""

    __tablename__ = "diet_orders"
    __table_args__ = (
        CheckConstraint(_in("diet_code", DIET_CODES), name="diet_valid"),
        CheckConstraint(_in("texture", TEXTURES), name="texture_valid"),
        CheckConstraint("status IN ('active', 'stopped')", name="status_valid"),
        CheckConstraint(
            "energy_kcal IS NULL OR energy_kcal BETWEEN 0 AND 6000", name="energy_range"
        ),
        CheckConstraint("protein_g IS NULL OR protein_g BETWEEN 0 AND 400", name="protein_range"),
        CheckConstraint(
            "(status = 'active' AND stopped_at IS NULL AND stopped_by IS NULL) "
            "OR (status = 'stopped' AND stopped_at IS NOT NULL AND stopped_by IS NOT NULL)",
            name="stop_complete",
        ),
        CheckConstraint("stopped_at IS NULL OR stopped_at >= ordered_at", name="stop_after_order"),
        Index(
            "uq_diet_orders_active_encounter",
            "encounter_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_diet_orders_encounter", "encounter_id", "ordered_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = _encounter_fk()
    patient_id: Mapped[uuid.UUID] = _patient_fk()
    diet_code: Mapped[str] = mapped_column(String(16))
    texture: Mapped[str] = mapped_column(String(8))
    energy_kcal: Mapped[int | None] = mapped_column(Integer)
    protein_g: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(8), server_default=text("'active'"))
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ordered_by: Mapped[uuid.UUID] = _staff_fk()
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    created_at: Mapped[datetime] = _now()


class MealDistribution(Base):
    """Distribusi makan per kunjungan per tanggal per waktu makan; asupan dicatat sekali."""

    __tablename__ = "meal_distributions"
    __table_args__ = (
        CheckConstraint(_in("meal_time", MEAL_TIMES), name="meal_time_valid"),
        CheckConstraint("outcome IN ('diantar', 'tidak_diantar')", name="outcome_valid"),
        CheckConstraint(
            f"(outcome = 'diantar' AND skip_reason IS NULL) OR (outcome = 'tidak_diantar' "
            f"AND {_in('skip_reason', SKIP_REASONS)})",
            name="skip_reason_rule",
        ),
        CheckConstraint(
            f"intake IS NULL OR (outcome = 'diantar' AND {_in('intake', INTAKES)})",
            name="intake_rule",
        ),
        CheckConstraint(
            "(intake IS NULL) = (intake_recorded_at IS NULL) "
            "AND (intake IS NULL) = (intake_recorded_by IS NULL)",
            name="intake_complete",
        ),
        Index(
            "uq_meal_distributions_slot",
            "encounter_id",
            "service_date",
            "meal_time",
            unique=True,
        ),
        Index("ix_meal_distributions_order", "diet_order_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    diet_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("diet_orders.id", ondelete="RESTRICT")
    )
    encounter_id: Mapped[uuid.UUID] = _encounter_fk()
    service_date: Mapped[date] = mapped_column(Date)
    meal_time: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(16))
    skip_reason: Mapped[str | None] = mapped_column(String(24))
    distributed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    distributed_by: Mapped[uuid.UUID] = _staff_fk()
    intake: Mapped[str | None] = mapped_column(String(16))
    intake_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    intake_recorded_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    created_at: Mapped[datetime] = _now()
