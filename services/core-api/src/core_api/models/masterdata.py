"""Master ICD-10, ICD-9-CM, wilayah, poli (ADR-0010-c). Non-PHI; dinonaktifkan, tidak dihapus."""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

ICD10_PATTERN = r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,2})?$"
ICD9CM_PATTERN = r"^[0-9]{2}(\.[0-9]{1,2})?$"
REGION_PATTERN = r"^[0-9]{2}(\.[0-9]{2}(\.[0-9]{2}(\.[0-9]{4})?)?)?$"
CLINIC_CODE_PATTERN = r"^[A-Za-z0-9_-]{1,32}$"
BPJS_POLI_PATTERN = r"^[A-Z0-9]{1,16}$"


def _active() -> Mapped[bool]:
    return mapped_column(server_default=text("true"))


class Icd10Code(Base):
    __tablename__ = "icd10_codes"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    display: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = _active()
    source_version: Mapped[str] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(f"code ~ '{ICD10_PATTERN}'", name="code_format"),
        CheckConstraint("length(btrim(display)) > 0", name="display_required"),
    )


class Icd9cmCode(Base):
    __tablename__ = "icd9cm_codes"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    display: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = _active()
    source_version: Mapped[str] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(f"code ~ '{ICD9CM_PATTERN}'", name="code_format"),
        CheckConstraint("length(btrim(display)) > 0", name="display_required"),
    )


class Region(Base):
    """Kode Kemendagri: 1 provinsi, 2 kab/kota, 3 kecamatan, 4 desa/kelurahan."""

    __tablename__ = "regions"

    code: Mapped[str] = mapped_column(String(13), primary_key=True)
    level: Mapped[int] = mapped_column(SmallInteger)
    parent_code: Mapped[str | None] = mapped_column(ForeignKey("regions.code", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = _active()
    source_version: Mapped[str] = mapped_column(String(64))

    __table_args__ = (
        Index("ix_regions_parent_code", "parent_code"),
        CheckConstraint(f"code ~ '{REGION_PATTERN}'", name="code_format"),
        CheckConstraint(
            "level = 1 + length(code) - length(replace(code, '.', ''))", name="level_matches_code"
        ),
        CheckConstraint(
            "(level = 1 AND parent_code IS NULL) OR "
            r"(level > 1 AND parent_code = regexp_replace(code, '\.[0-9]+$', ''))",
            name="parent_matches_code",
        ),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
    )


class Clinic(Base):
    """Poli per faskes; diisi admin (impor CSV sekarang, layar admin menyusul)."""

    __tablename__ = "clinics"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    bpjs_poli_code: Mapped[str | None] = mapped_column(String(16))
    # ADR-0016: id Location SATUSEHAT, diisi admin dari portal SATUSEHAT.
    satusehat_location_id: Mapped[str | None] = mapped_column(String(64))
    # ADR-0033: NULL = berlaku semua cabang.
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    is_active: Mapped[bool] = _active()

    __table_args__ = (
        CheckConstraint(f"code ~ '{CLINIC_CODE_PATTERN}'", name="code_format"),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint(
            f"bpjs_poli_code IS NULL OR bpjs_poli_code ~ '{BPJS_POLI_PATTERN}'",
            name="bpjs_poli_code_format",
        ),
    )
