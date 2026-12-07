"""Domain 19 Clinical Pathway (PRD §7, ADR-0032).

Templat pathway (kode unik, langkah per hari rawat) tidak diubah setelah dibuat; revisi = templat
baru, yang lama dinonaktifkan. `pathway_variances` mencatat hasil tiap langkah per kunjungan
(tercapai / varians beserta jenis & alasan), satu baris per langkah, append-only (trigger).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

PATHWAY_CODE_PATTERN = r"^[A-Z0-9_-]{1,32}$"
STEP_CATEGORIES = (
    "asesmen",
    "laboratorium",
    "radiologi",
    "konsultasi",
    "tindakan",
    "obat",
    "nutrisi",
    "mobilisasi",
    "edukasi",
    "rencana_pulang",
)
OUTCOMES = ("achieved", "variance")
VARIANCE_KINDS = ("pasien", "klinisi", "sistem")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


class PathwayTemplate(Base):
    """Templat clinical pathway; isi beku setelah dibuat, hanya status aktif yang berubah."""

    __tablename__ = "pathway_templates"
    __table_args__ = (
        CheckConstraint(f"code ~ '{PATHWAY_CODE_PATTERN}'", name="code_format"),
        CheckConstraint("los_days BETWEEN 1 AND 60", name="los_range"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    icd10_code: Mapped[str | None] = mapped_column(
        ForeignKey("icd10_codes.code", ondelete="RESTRICT")
    )
    los_days: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PathwayStep(Base):
    """Langkah templat per hari rawat, berurutan; (id, template_id) jadi target FK varians."""

    __tablename__ = "pathway_steps"
    __table_args__ = (
        UniqueConstraint("template_id", "day_no", "seq", name="uq_pathway_steps_day_seq"),
        UniqueConstraint("id", "template_id", name="uq_pathway_steps_id_template"),
        CheckConstraint("day_no BETWEEN 1 AND 60", name="day_range"),
        CheckConstraint("seq >= 1", name="seq_positive"),
        CheckConstraint(_in("category", STEP_CATEGORIES), name="category_valid"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pathway_templates.id", ondelete="RESTRICT")
    )
    day_no: Mapped[int] = mapped_column(Integer)
    seq: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(16))
    activity: Mapped[str] = mapped_column(String(300))


class PathwayVariance(Base):
    """Hasil satu langkah pathway pada satu kunjungan; varians wajib jenis + alasan."""

    __tablename__ = "pathway_variances"
    __table_args__ = (
        ForeignKeyConstraint(
            ["step_id", "template_id"],
            ["pathway_steps.id", "pathway_steps.template_id"],
            name="fk_pathway_variances_step_template",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("encounter_id", "step_id", name="uq_pathway_variances_encounter_step"),
        CheckConstraint(_in("outcome", OUTCOMES), name="outcome_valid"),
        CheckConstraint(
            "(outcome = 'achieved' AND variance_kind IS NULL AND reason IS NULL) "
            f"OR (outcome = 'variance' AND {_in('variance_kind', VARIANCE_KINDS)} "
            "AND reason IS NOT NULL)",
            name="variance_rule",
        ),
        Index("ix_pathway_variances_template", "template_id", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pathway_templates.id", ondelete="RESTRICT")
    )
    step_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    outcome: Mapped[str] = mapped_column(String(10))
    variance_kind: Mapped[str | None] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(String(500))
    recorded_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
