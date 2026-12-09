"""Domain 15 Patient Safety (PRD §7, ADR-0028).

Alergi pasien, interaksi obat, aturan LASA/high-alert, dan pelaporan insiden keselamatan pasien.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    PrimaryKeyConstraint,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

ALLERGEN_KINDS = ("obat", "makanan", "lingkungan", "lainnya")
ALLERGY_SEVERITIES = ("ringan", "sedang", "berat")
INTERACTION_SEVERITIES = ("minor", "moderat", "mayor", "kontraindikasi")
RULE_KINDS = ("lasa", "high_alert")
# Kode KFA zat aktif (sama dengan pola `items_catalog.kfa_code`).
KFA_PATTERN = r"^[0-9A-Za-z]{1,32}$"
# Jenis insiden PMK 11/2017: KTD, KNC, KTC, KPC, sentinel.
INCIDENT_TYPES = ("ktd", "knc", "ktc", "kpc", "sentinel")
GRADINGS = ("biru", "hijau", "kuning", "merah")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _fk(target: str, nullable: bool = False) -> Mapped:
    return mapped_column(ForeignKey(target, ondelete="RESTRICT"), nullable=nullable)


class PatientAllergy(Base):
    """Alergi pasien; alergi obat bisa ditautkan ke item katalog untuk Clinical Safety Check."""

    __tablename__ = "patient_allergies"
    __table_args__ = (
        CheckConstraint(_in("allergen_kind", ALLERGEN_KINDS), name="kind_valid"),
        CheckConstraint(_in("severity", ALLERGY_SEVERITIES), name="severity_valid"),
        CheckConstraint("item_id IS NULL OR allergen_kind = 'obat'", name="item_is_drug"),
        CheckConstraint("length(btrim(allergen)) > 0", name="allergen_required"),
        CheckConstraint(
            "(status = 'active' AND inactivated_at IS NULL) OR (status = 'inactive' "
            "AND inactivated_by IS NOT NULL AND inactivated_at IS NOT NULL)",
            name="lifecycle",
        ),
        Index("ix_patient_allergies_patient", "patient_id", "status"),
        Index(
            "uq_patient_allergies_active_item",
            "patient_id",
            "item_id",
            unique=True,
            postgresql_where=text("status = 'active' AND item_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    patient_id: Mapped[uuid.UUID] = _fk("patients.id")
    allergen_kind: Mapped[str] = mapped_column(String(12))
    item_id: Mapped[uuid.UUID | None] = _fk("items_catalog.id", nullable=True)
    allergen: Mapped[str] = mapped_column(String(200))
    reaction: Mapped[str | None] = mapped_column(String(500))
    severity: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(10), server_default=text("'active'"))
    recorded_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    recorded_at: Mapped[datetime] = _now()
    inactivated_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    inactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DrugInteraction(Base):
    """Pasangan item obat yang berinteraksi; disimpan berurutan (item_a_id < item_b_id)."""

    __tablename__ = "drug_interactions"
    __table_args__ = (
        CheckConstraint("item_a_id < item_b_id", name="ordered_pair"),
        CheckConstraint(_in("severity", INTERACTION_SEVERITIES), name="severity_valid"),
        CheckConstraint("length(btrim(description)) > 0", name="description_required"),
        Index("uq_drug_interactions_pair", "item_a_id", "item_b_id", unique=True),
        Index("ix_drug_interactions_item_b", "item_b_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    item_a_id: Mapped[uuid.UUID] = _fk("items_catalog.id")
    item_b_id: Mapped[uuid.UUID] = _fk("items_catalog.id")
    severity: Mapped[str] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(String(1000))
    recommendation: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    created_at: Mapped[datetime] = _now()


class ActiveIngredient(Base):
    """Master zat aktif per kode KFA + batas dosis maksimum dewasa (B4, ADR-0041)."""

    __tablename__ = "active_ingredients"
    __table_args__ = (
        CheckConstraint(f"code ~ '{KFA_PATTERN}'", name="code_format"),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint(
            "(max_per_dose IS NULL OR max_per_dose > 0) "
            "AND (max_per_day IS NULL OR max_per_day > 0)",
            name="limits_positive",
        ),
        CheckConstraint(
            "max_per_dose IS NULL OR max_per_day IS NULL OR max_per_dose <= max_per_day",
            name="dose_within_day",
        ),
        CheckConstraint(
            "(dose_unit IS NOT NULL) = (max_per_dose IS NOT NULL OR max_per_day IS NOT NULL)",
            name="unit_with_limit",
        ),
    )

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    max_per_dose: Mapped[float | None] = mapped_column(Numeric(14, 4))
    max_per_day: Mapped[float | None] = mapped_column(Numeric(14, 4))
    dose_unit: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    created_at: Mapped[datetime] = _now()


class ItemIngredient(Base):
    """Kandungan zat aktif per item katalog; kekuatan per satuan item (mis. 500 mg/tablet)."""

    __tablename__ = "item_ingredients"
    __table_args__ = (
        PrimaryKeyConstraint("item_id", "ingredient_code"),
        CheckConstraint("amount IS NULL OR amount > 0", name="amount_positive"),
        CheckConstraint("(amount IS NULL) = (unit IS NULL)", name="amount_with_unit"),
        Index("ix_item_ingredients_ingredient", "ingredient_code"),
    )

    item_id: Mapped[uuid.UUID] = _fk("items_catalog.id")
    ingredient_code: Mapped[str] = _fk("active_ingredients.code")
    amount: Mapped[float | None] = mapped_column(Numeric(14, 4))
    unit: Mapped[str | None] = mapped_column(String(16))


class IngredientInteraction(Base):
    """Pasangan zat aktif yang berinteraksi; disimpan berurutan (ingredient_a < ingredient_b)."""

    __tablename__ = "ingredient_interactions"
    __table_args__ = (
        CheckConstraint("ingredient_a < ingredient_b", name="ordered_pair"),
        CheckConstraint(_in("severity", INTERACTION_SEVERITIES), name="severity_valid"),
        CheckConstraint("length(btrim(description)) > 0", name="description_required"),
        Index("uq_ingredient_interactions_pair", "ingredient_a", "ingredient_b", unique=True),
        Index("ix_ingredient_interactions_b", "ingredient_b"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    ingredient_a: Mapped[str] = _fk("active_ingredients.code")
    ingredient_b: Mapped[str] = _fk("active_ingredients.code")
    severity: Mapped[str] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(String(1000))
    recommendation: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    created_at: Mapped[datetime] = _now()


class LasaHighAlertRule(Base):
    """Aturan LASA (wajib pasangan item mirip) atau high-alert per item, dengan instruksi."""

    __tablename__ = "lasa_high_alert_rules"
    __table_args__ = (
        CheckConstraint(_in("rule_kind", RULE_KINDS), name="kind_valid"),
        CheckConstraint(
            "(rule_kind = 'lasa' AND paired_item_id IS NOT NULL AND paired_item_id <> item_id) "
            "OR (rule_kind = 'high_alert' AND paired_item_id IS NULL)",
            name="pairing",
        ),
        CheckConstraint("length(btrim(instruction)) > 0", name="instruction_required"),
        Index("ix_lasa_high_alert_rules_item", "item_id"),
        Index("ix_lasa_high_alert_rules_paired", "paired_item_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    item_id: Mapped[uuid.UUID] = _fk("items_catalog.id")
    rule_kind: Mapped[str] = mapped_column(String(10))
    paired_item_id: Mapped[uuid.UUID | None] = _fk("items_catalog.id", nullable=True)
    instruction: Mapped[str] = mapped_column(String(500))
    requires_double_check: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    created_at: Mapped[datetime] = _now()


class SafetyIncident(Base):
    """Laporan insiden keselamatan pasien (IKP); sentinel selalu grading merah."""

    __tablename__ = "safety_incidents"
    __table_args__ = (
        CheckConstraint(_in("incident_type", INCIDENT_TYPES), name="type_valid"),
        CheckConstraint(f"grading IS NULL OR {_in('grading', GRADINGS)}", name="grading_valid"),
        CheckConstraint("incident_type <> 'sentinel' OR grading = 'merah'", name="sentinel_is_red"),
        CheckConstraint("status IN ('reported', 'investigating', 'closed')", name="status_valid"),
        CheckConstraint(
            "(status = 'reported' AND handled_by IS NULL AND closed_at IS NULL) "
            "OR (status = 'investigating' AND handled_by IS NOT NULL AND grading IS NOT NULL "
            "AND closed_at IS NULL) "
            "OR (status = 'closed' AND handled_by IS NOT NULL AND grading IS NOT NULL "
            "AND resolution IS NOT NULL AND closed_at IS NOT NULL)",
            name="lifecycle",
        ),
        CheckConstraint("length(btrim(description)) > 0", name="description_required"),
        # RCA lengkap (keduanya + penyusun) atau kosong sama sekali.
        CheckConstraint(
            "(rca_root_cause IS NULL AND rca_action_plan IS NULL AND rca_by IS NULL "
            "AND rca_at IS NULL) OR (length(btrim(rca_root_cause)) > 0 "
            "AND length(btrim(rca_action_plan)) > 0 AND rca_by IS NOT NULL AND rca_at IS NOT NULL)",
            name="rca_complete",
        ),
        # Grading merah wajib RCA sebelum ditutup (PMK 11/2017).
        CheckConstraint(
            "status <> 'closed' OR grading <> 'merah' OR rca_at IS NOT NULL", name="red_needs_rca"
        ),
        Index("ix_safety_incidents_status", "status", "reported_at"),
        Index("ix_safety_incidents_reporter", "reported_by"),
        Index("ix_safety_incidents_patient", "patient_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    incident_type: Mapped[str] = mapped_column(String(10))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str] = mapped_column(String(200))
    patient_id: Mapped[uuid.UUID | None] = _fk("patients.id", nullable=True)
    encounter_id: Mapped[uuid.UUID | None] = _fk("encounters.id", nullable=True)
    description: Mapped[str] = mapped_column(String(2000))
    immediate_action: Mapped[str | None] = mapped_column(String(1000))
    grading: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(14), server_default=text("'reported'"))
    reported_by: Mapped[uuid.UUID] = _fk("staff_users.id")
    reported_at: Mapped[datetime] = _now()
    handled_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(2000))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rca_root_cause: Mapped[str | None] = mapped_column(String(2000))
    rca_action_plan: Mapped[str | None] = mapped_column(String(2000))
    rca_by: Mapped[uuid.UUID | None] = _fk("staff_users.id", nullable=True)
    rca_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
