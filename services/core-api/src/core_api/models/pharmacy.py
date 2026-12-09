"""Domain 05 Pharmacy & Inventory (PRD §7, ADR-0018).

Stok per batch per lokasi (kode teks). Kartu stok append-only (trigger di migrasi).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base

LOCATION_PATTERN = r"^[a-z0-9_]{1,64}$"
ITEM_CODE_PATTERN = r"^[A-Za-z0-9_.-]{1,32}$"
KFA_PATTERN = r"^[0-9A-Za-z]{1,32}$"
ITEM_KINDS = ("obat", "bmhp", "alkes")
CONTROLLED = ("none", "narkotika", "psikotropika")
MOVEMENTS = (
    "receive",
    "dispense",
    "transfer_out",
    "transfer_in",
    "adjust",
    "surgery_use",
    "surgery_return",
)
RX_SETTINGS = ("ralan", "ranap")
RX_STATUSES = ("submitted", "reviewed", "rejected", "dispensed", "cancelled")
DEFECTA_STATUSES = ("draft", "ordered", "received", "cancelled")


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


def _item_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("items_catalog.id", ondelete="RESTRICT"))


class ItemCatalog(Base):
    __tablename__ = "items_catalog"
    __table_args__ = (
        CheckConstraint(f"code ~ '{ITEM_CODE_PATTERN}'", name="code_format"),
        CheckConstraint(f"kfa_code IS NULL OR kfa_code ~ '{KFA_PATTERN}'", name="kfa_format"),
        CheckConstraint(_in("kind", ITEM_KINDS), name="kind_valid"),
        CheckConstraint(_in("controlled_class", CONTROLLED), name="controlled_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_required"),
        CheckConstraint("length(btrim(uom)) > 0", name="uom_required"),
        CheckConstraint("min_stock >= 0 AND max_stock >= min_stock", name="stock_levels"),
        CheckConstraint("controlled_class = 'none' OR kind = 'obat'", name="controlled_is_drug"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    generic_name: Mapped[str | None] = mapped_column(String(200))
    dosage_form: Mapped[str | None] = mapped_column(String(64))
    strength: Mapped[str | None] = mapped_column(String(64))
    uom: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(8))
    kfa_code: Mapped[str | None] = mapped_column(String(32))
    is_fornas: Mapped[bool] = mapped_column(server_default=text("false"))
    controlled_class: Mapped[str] = mapped_column(String(16), server_default=text("'none'"))
    is_lasa: Mapped[bool] = mapped_column(server_default=text("false"))
    is_high_alert: Mapped[bool] = mapped_column(server_default=text("false"))
    min_stock: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_stock: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ItemBatch(Base):
    __tablename__ = "item_batches"
    __table_args__ = (
        CheckConstraint(f"location ~ '{LOCATION_PATTERN}'", name="location_format"),
        CheckConstraint("length(btrim(batch_no)) > 0", name="batch_no_required"),
        CheckConstraint("qty_on_hand >= 0", name="qty_not_negative"),
        Index(
            "uq_item_batches_identity",
            "item_id",
            "branch_id",
            "location",
            "batch_no",
            "expires_on",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_item_batches_fefo", "location", "item_id", "expires_on"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    item_id: Mapped[uuid.UUID] = _item_fk()
    # ADR-0033: NULL = berlaku semua cabang.
    branch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    location: Mapped[str] = mapped_column(String(64))
    batch_no: Mapped[str] = mapped_column(String(64))
    expires_on: Mapped[date] = mapped_column(Date)
    qty_on_hand: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = _now()


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (
        CheckConstraint(_in("setting", RX_SETTINGS), name="setting_valid"),
        CheckConstraint(_in("status", RX_STATUSES), name="status_valid"),
        CheckConstraint("(reviewed_by IS NULL) = (reviewed_at IS NULL)", name="review_pair"),
        CheckConstraint(
            "(dispensed_by IS NULL) = (dispensed_at IS NULL) "
            "AND (dispensed_by IS NULL) = (dispensed_location IS NULL)",
            name="dispense_triple",
        ),
        CheckConstraint(
            "status NOT IN ('reviewed', 'rejected', 'dispensed') OR reviewed_by IS NOT NULL",
            name="review_required",
        ),
        CheckConstraint(
            "(status = 'dispensed') = (dispensed_by IS NOT NULL)", name="dispense_matches_status"
        ),
        CheckConstraint(
            f"dispensed_location IS NULL OR dispensed_location ~ '{LOCATION_PATTERN}'",
            name="location_format",
        ),
        Index("ix_prescriptions_encounter", "encounter_id"),
        Index("ix_prescriptions_queue", "status", "setting", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("encounters.id", ondelete="RESTRICT")
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    prescriber_id: Mapped[uuid.UUID] = _staff_fk()
    setting: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'submitted'"))
    safety_acknowledged: Mapped[bool] = mapped_column(server_default=text("false"))
    reviewed_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    dispensed_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    dispensed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispensed_location: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _now()


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("length(btrim(signa)) > 0", name="signa_required"),
        CheckConstraint("dispensed_qty IS NULL OR dispensed_qty = quantity", name="dispensed_full"),
        # Dosis terstruktur opsional (B4, ADR-0041): satuan item per kali × kali per hari.
        CheckConstraint(
            "(dose_units IS NULL) = (times_per_day IS NULL) AND (dose_units IS NULL "
            "OR (dose_units > 0 AND times_per_day BETWEEN 1 AND 24))",
            name="dose_complete",
        ),
        Index("uq_prescription_items_item", "prescription_id", "item_id", unique=True),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    prescription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("prescriptions.id", ondelete="RESTRICT")
    )
    item_id: Mapped[uuid.UUID] = _item_fk()
    quantity: Mapped[int] = mapped_column(Integer)
    signa: Mapped[str] = mapped_column(String(200))
    instructions: Mapped[str | None] = mapped_column(String(500))
    dose_units: Mapped[float | None] = mapped_column(Numeric(10, 3))
    times_per_day: Mapped[int | None] = mapped_column(SmallInteger)
    dispensed_qty: Mapped[int | None] = mapped_column(Integer)


class DefectaOrder(Base):
    __tablename__ = "defecta_orders"
    __table_args__ = (
        CheckConstraint(f"location ~ '{LOCATION_PATTERN}'", name="location_format"),
        CheckConstraint(_in("status", DEFECTA_STATUSES), name="status_valid"),
        CheckConstraint("qty_suggested >= 0", name="suggested_not_negative"),
        CheckConstraint("qty_ordered IS NULL OR qty_ordered > 0", name="ordered_positive"),
        CheckConstraint(
            "(ordered_by IS NULL) = (ordered_at IS NULL) "
            "AND (ordered_by IS NULL) = (qty_ordered IS NULL)",
            name="order_triple",
        ),
        CheckConstraint(
            "status NOT IN ('ordered', 'received') OR ordered_by IS NOT NULL",
            name="order_required",
        ),
        CheckConstraint("(status = 'received') = (received_at IS NOT NULL)", name="received_pair"),
        Index(
            "uq_defecta_open",
            "item_id",
            "location",
            unique=True,
            postgresql_where=text("status IN ('draft', 'ordered')"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    item_id: Mapped[uuid.UUID] = _item_fk()
    location: Mapped[str] = mapped_column(String(64))
    qty_suggested: Mapped[int] = mapped_column(Integer)
    qty_ordered: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'draft'"))
    created_by: Mapped[uuid.UUID] = _staff_fk()
    created_at: Mapped[datetime] = _now()
    ordered_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StockCard(Base):
    """Mutasi stok append-only; saldo = qty batch setelah mutasi."""

    __tablename__ = "stock_cards"
    __table_args__ = (
        CheckConstraint(_in("movement", MOVEMENTS), name="movement_valid"),
        CheckConstraint("qty_delta <> 0", name="delta_nonzero"),
        CheckConstraint("balance_after >= 0", name="balance_not_negative"),
        CheckConstraint(
            "movement NOT IN ('receive', 'transfer_in', 'surgery_return') OR qty_delta > 0",
            name="inbound_positive",
        ),
        CheckConstraint(
            "movement NOT IN ('dispense', 'transfer_out', 'surgery_use') OR qty_delta < 0",
            name="outbound_negative",
        ),
        CheckConstraint(
            "(movement = 'dispense') = (prescription_item_id IS NOT NULL)", name="dispense_ref"
        ),
        CheckConstraint(
            "(movement IN ('surgery_use', 'surgery_return')) = (surgery_consumable_id IS NOT NULL)",
            name="surgery_ref",
        ),
        CheckConstraint(
            "verified_by IS NULL OR verified_by <> performed_by", name="verifier_differs"
        ),
        Index("ix_stock_cards_item_time", "item_id", "created_at"),
        Index("ix_stock_cards_batch", "batch_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    # Urutan mutasi deterministik (created_at sama untuk semua baris dalam satu transaksi).
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item_batches.id", ondelete="RESTRICT"))
    item_id: Mapped[uuid.UUID] = _item_fk()
    location: Mapped[str] = mapped_column(String(64))
    movement: Mapped[str] = mapped_column(String(16))
    qty_delta: Mapped[int] = mapped_column(Integer)
    balance_after: Mapped[int] = mapped_column(Integer)
    prescription_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prescription_items.id", ondelete="RESTRICT")
    )
    defecta_order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("defecta_orders.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(String(500))
    surgery_consumable_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("surgery_consumables.id", ondelete="RESTRICT")
    )
    performed_by: Mapped[uuid.UUID] = _staff_fk()
    verified_by: Mapped[uuid.UUID | None] = _staff_fk(nullable=True)
    created_at: Mapped[datetime] = _now()
