"""E-resep Ralan/Ranap (domain 05, ADR-0018): safety check, telaah, penyerahan FEFO, etiket.

Narkotika/psikotropika/LASA: penyerah harus apoteker berbeda dari penelaah (verifikasi ganda),
penelaah dicatat sebagai `verified_by` di kartu stok. Signa dan catatan telaah tidak diaudit.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit, branch_scope, safety
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import SettingsDep, staff_today
from core_api.patients import READ, Conn
from core_api.pharmacy import (
    LABEL,
    LIST_LIMIT,
    NARCOTIC,
    REVIEW,
    RX_WRITE,
    Location,
    move_stock,
)

MAX_ITEMS = 30
RX_READ = (REVIEW, LABEL, NARCOTIC)

router = APIRouter(tags=["prescriptions"])

WarningKind = Literal[
    "inactive",
    "narkotika",
    "psikotropika",
    "lasa",
    "high_alert",
    "allergy",
    "interaction",
    "max_dose",
]


class SafetyWarning(BaseModel):
    item_id: uuid.UUID
    code: str
    name: str
    kind: WarningKind
    detail: str | None = None


class UncheckedItem(BaseModel):
    """Item obat yang belum bisa diperiksa per zat/dosis karena data master belum ada (B4)."""

    item_id: uuid.UUID
    code: str
    name: str
    detail: str


Doses = dict[uuid.UUID, tuple[float, int]]


def safety_warnings(
    conn: Connection,
    item_ids: list[uuid.UUID],
    patient_id: uuid.UUID | None = None,
    doses: Doses | None = None,
) -> tuple[list[SafetyWarning], list[UncheckedItem]]:
    """Status/golongan/LASA/high-alert katalog + alergi, interaksi item & zat, dosis maksimum."""
    rows = conn.execute(
        text(
            "SELECT id, code, name, is_active, controlled_class, is_lasa, is_high_alert "
            "FROM items_catalog WHERE id = ANY(:ids) ORDER BY name"
        ),
        {"ids": item_ids},
    ).mappings()
    findings, rule_details = safety.clinical_findings(conn, item_ids, patient_id)
    ingredient, unchecked = safety.ingredient_findings(conn, item_ids, doses or {})
    found: list[SafetyWarning] = []
    seen: set[uuid.UUID] = set()
    for r in rows:
        seen.add(r["id"])
        kinds: list[WarningKind] = []
        if not r["is_active"]:
            kinds.append("inactive")
        if r["controlled_class"] != "none":
            kinds.append(r["controlled_class"])
        if r["is_lasa"]:
            kinds.append("lasa")
        if r["is_high_alert"]:
            kinds.append("high_alert")
        found += [
            SafetyWarning(
                item_id=r["id"],
                code=r["code"],
                name=r["name"],
                kind=k,
                detail=rule_details.get((r["id"], k)),
            )
            for k in kinds
        ]
    if len(seen) != len(set(item_ids)):
        raise ApiError(404, "ITEM_NOT_FOUND", "Ada item resep yang tidak ditemukan di katalog.")
    return (
        found + [SafetyWarning(**f) for f in findings + ingredient],
        [UncheckedItem(**u) for u in unchecked],
    )


DoseUnits = Annotated[float, Field(gt=0, le=10_000)]
TimesPerDay = Annotated[int, Field(ge=1, le=24)]


class DoseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    dose_units: DoseUnits
    times_per_day: TimesPerDay


class SafetyCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_ITEMS)
    encounter_id: uuid.UUID | None = None
    doses: list[DoseIn] = Field(default_factory=list, max_length=MAX_ITEMS)


class SafetyCheckResult(BaseModel):
    warnings: list[SafetyWarning]
    unchecked: list[UncheckedItem]


@router.post("/api/v1/pharmacy/safety-check")
def safety_check(body: SafetyCheck, staff: Staff, conn: Conn) -> SafetyCheckResult:
    """Clinical Safety Check sebelum resep disimpan (PRD §5); alergi pasien bila kunjungan diisi."""
    staff.require_any(RX_WRITE)
    patient_id = None
    if body.encounter_id is not None:
        patient_id = conn.execute(
            text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": body.encounter_id}
        ).scalar_one_or_none()
        if patient_id is None:
            raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
    doses = {d.item_id: (d.dose_units, d.times_per_day) for d in body.doses}
    warnings, unchecked = safety_warnings(conn, body.item_ids, patient_id, doses)
    return SafetyCheckResult(warnings=warnings, unchecked=unchecked)


class RxItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_id: uuid.UUID
    quantity: int = Field(gt=0, le=100_000)
    signa: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(default=None, max_length=500)
    dose_units: DoseUnits | None = None
    times_per_day: TimesPerDay | None = None

    @model_validator(mode="after")
    def dose_complete(self) -> "RxItemIn":
        if (self.dose_units is None) != (self.times_per_day is None):
            raise ValueError("dosis per kali dan frekuensi per hari diisi bersama")
        return self


class RxCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RxItemIn] = Field(min_length=1, max_length=MAX_ITEMS)
    safety_acknowledged: bool = False

    @model_validator(mode="after")
    def distinct(self) -> "RxCreate":
        ids = [i.item_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("item yang sama tidak boleh dua kali dalam satu resep")
        return self


class RxItemView(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    code: str
    name: str
    strength: str | None
    dosage_form: str | None
    uom: str
    controlled_class: str
    is_lasa: bool
    is_high_alert: bool
    quantity: int
    signa: str
    instructions: str | None
    dose_units: float | None
    times_per_day: int | None
    dispensed_qty: int | None


class RxView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    prescriber_id: uuid.UUID
    prescriber_name: str
    setting: str
    status: str
    safety_acknowledged: bool
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    dispensed_by: uuid.UUID | None
    dispensed_at: datetime | None
    dispensed_location: str | None
    created_at: datetime
    items: list[RxItemView]


_RX_SELECT = (
    "SELECT p.id, p.encounter_id, p.patient_id, p.prescriber_id, u.full_name AS prescriber_name, "
    "p.setting, p.status, p.safety_acknowledged, p.reviewed_by, p.reviewed_at, p.review_note, "
    "p.dispensed_by, p.dispensed_at, p.dispensed_location, p.created_at "
    "FROM prescriptions p JOIN staff_users u ON u.id = p.prescriber_id"
)
_ITEMS_SELECT = (
    "SELECT pi.id, pi.prescription_id, pi.item_id, i.code, i.name, i.strength, i.dosage_form, "
    "i.uom, i.controlled_class, i.is_lasa, i.is_high_alert, pi.quantity, pi.signa, "
    "pi.instructions, pi.dose_units, pi.times_per_day, pi.dispensed_qty FROM prescription_items pi "
    "JOIN items_catalog i ON i.id = pi.item_id WHERE pi.prescription_id = ANY(:ids) ORDER BY i.name"
)


def _views(conn: Connection, rows: list[RowMapping]) -> list[RxView]:
    items: dict[uuid.UUID, list[RxItemView]] = {r["id"]: [] for r in rows}
    if items:
        for it in conn.execute(text(_ITEMS_SELECT), {"ids": list(items)}).mappings():
            items[it["prescription_id"]].append(RxItemView(**dict(it)))
    return [RxView(**dict(r), items=items[r["id"]]) for r in rows]


def load_rx(conn: Connection, rx_id: uuid.UUID, lock: bool = False) -> RxView:
    if lock:
        found = conn.execute(
            text("SELECT 1 FROM prescriptions WHERE id = :id FOR UPDATE"), {"id": rx_id}
        ).scalar_one_or_none()
        if found is None:
            raise ApiError(404, "RX_NOT_FOUND", "Resep tidak ditemukan.")
    rows = list(conn.execute(text(f"{_RX_SELECT} WHERE p.id = :id"), {"id": rx_id}).mappings())
    if not rows:
        raise ApiError(404, "RX_NOT_FOUND", "Resep tidak ditemukan.")
    return _views(conn, rows)[0]


@router.post("/api/v1/encounters/{encounter_id}/prescriptions", status_code=status.HTTP_201_CREATED)
def create_prescription(
    encounter_id: uuid.UUID, body: RxCreate, staff: Staff, conn: Conn
) -> RxView:
    staff.require_any(RX_WRITE)
    if encounter_status(conn, encounter_id) not in ("arrived", "in-progress"):
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    enc = conn.execute(
        text("SELECT patient_id, encounter_class FROM encounters WHERE id = :id"),
        {"id": encounter_id},
    ).one()
    doses = {i.item_id: (i.dose_units, i.times_per_day) for i in body.items if i.dose_units}
    warnings, _ = safety_warnings(conn, [i.item_id for i in body.items], enc.patient_id, doses)
    inactive = [w.name for w in warnings if w.kind == "inactive"]
    if inactive:
        raise ApiError(409, "ITEM_INACTIVE", f"Item nonaktif: {', '.join(inactive)}.")
    if warnings and not body.safety_acknowledged:
        names = sorted({w.name for w in warnings})
        raise ApiError(
            409,
            "SAFETY_CHECK_REQUIRED",
            f"Konfirmasi Clinical Safety Check untuk: {', '.join(names)}.",
        )
    rx_id = conn.execute(
        text(
            "INSERT INTO prescriptions (encounter_id, patient_id, prescriber_id, setting, "
            "safety_acknowledged) VALUES (:e, :p, :by, :s, :ack) RETURNING id"
        ),
        {
            "e": encounter_id,
            "p": enc.patient_id,
            "by": staff.user_id,
            "s": "ranap" if enc.encounter_class == "IMP" else "ralan",
            "ack": bool(warnings),
        },
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO prescription_items (prescription_id, item_id, quantity, signa, "
            "instructions, dose_units, times_per_day) VALUES (:rx, :i, :q, :s, :ins, :du, :tpd)"
        ),
        [
            {
                "rx": rx_id,
                "i": i.item_id,
                "q": i.quantity,
                "s": i.signa,
                "ins": i.instructions,
                "du": i.dose_units,
                "tpd": i.times_per_day,
            }
            for i in body.items
        ],
    )
    audit.record(
        conn,
        staff,
        "rx.create",
        ("prescription", str(rx_id)),
        {"items": len(body.items), "safety_warnings": len(warnings)},
    )
    return load_rx(conn, rx_id)


@router.get("/api/v1/encounters/{encounter_id}/prescriptions")
def encounter_prescriptions(
    encounter_id: uuid.UUID, staff: Staff, conn: Conn
) -> dict[str, list[RxView]]:
    staff.require_any(READ, RX_WRITE, *RX_READ)
    encounter_status(conn, encounter_id)
    rows = list(
        conn.execute(
            text(f"{_RX_SELECT} WHERE p.encounter_id = :e ORDER BY p.created_at DESC"),
            {"e": encounter_id},
        ).mappings()
    )
    return {"items": _views(conn, rows)}


class QueueRow(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    patient_name: str
    mrn: str
    prescriber_name: str
    setting: str
    status: str
    item_count: int
    high_risk: bool
    reviewed_by: uuid.UUID | None
    created_at: datetime


RxStatus = Literal["submitted", "reviewed", "rejected", "dispensed", "cancelled"]


@router.get("/api/v1/pharmacy/prescriptions")
def prescription_queue(
    staff: Staff,
    conn: Conn,
    status_: Annotated[RxStatus, Query(alias="status")] = "submitted",
    setting: Literal["ralan", "ranap"] | None = None,
) -> dict[str, list[QueueRow]]:
    """Antrean e-resep apotek; `high_risk` = memuat narkotika/psikotropika/LASA."""
    staff.require_any(*RX_READ)
    rows = conn.execute(
        text(
            "SELECT p.id, p.encounter_id, pt.full_name AS patient_name, pt.mrn, "
            "u.full_name AS prescriber_name, p.setting, p.status, p.reviewed_by, p.created_at, "
            "(SELECT count(*) FROM prescription_items pi WHERE pi.prescription_id = p.id) "
            "AS item_count, EXISTS (SELECT 1 FROM prescription_items pi JOIN items_catalog i "
            "ON i.id = pi.item_id WHERE pi.prescription_id = p.id AND "
            "(i.controlled_class <> 'none' OR i.is_lasa)) AS high_risk "
            "FROM prescriptions p JOIN patients pt ON pt.id = p.patient_id "
            "JOIN staff_users u ON u.id = p.prescriber_id "
            "WHERE p.status = :s AND (CAST(:set AS text) IS NULL OR p.setting = :set) "
            "ORDER BY p.created_at LIMIT :n"
        ),
        {"s": status_, "set": setting, "n": LIST_LIMIT},
    ).mappings()
    return {"items": [QueueRow(**dict(r)) for r in rows]}


@router.get("/api/v1/pharmacy/prescriptions/{rx_id}")
def get_prescription(rx_id: uuid.UUID, staff: Staff, conn: Conn) -> RxView:
    staff.require_any(RX_WRITE, *RX_READ)
    return load_rx(conn, rx_id)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    approve: bool
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def reason_on_reject(self) -> "Review":
        if not self.approve and not self.note:
            raise ValueError("alasan penolakan wajib diisi")
        return self


@router.post("/api/v1/pharmacy/prescriptions/{rx_id}/review")
def review_prescription(rx_id: uuid.UUID, body: Review, staff: Staff, conn: Conn) -> RxView:
    """Telaah resep oleh apoteker (administratif, farmasetik, klinis)."""
    staff.require_any(REVIEW)
    rx = load_rx(conn, rx_id, lock=True)
    if rx.status != "submitted":
        raise ApiError(409, "RX_STATE", "Resep tidak menunggu telaah.")
    if rx.prescriber_id == staff.user_id:
        raise ApiError(403, "SELF_REVIEW", "Penulis resep tidak boleh menelaah resepnya sendiri.")
    new = "reviewed" if body.approve else "rejected"
    conn.execute(
        text(
            "UPDATE prescriptions SET status = :s, reviewed_by = :by, reviewed_at = now(), "
            "review_note = :note WHERE id = :id"
        ),
        {"s": new, "by": staff.user_id, "note": body.note, "id": rx_id},
    )
    audit.record(conn, staff, "pharmacy.rx.review", ("prescription", str(rx_id)), {"status": new})
    return load_rx(conn, rx_id)


class Dispense(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: Location


@router.post("/api/v1/pharmacy/prescriptions/{rx_id}/dispense")
def dispense_prescription(
    rx_id: uuid.UUID, body: Dispense, staff: Staff, conn: Conn, settings: SettingsDep
) -> RxView:
    """Serahkan seluruh item dari depo `location` dengan FEFO; stok kurang → 409, tanpa parsial."""
    staff.require_any(REVIEW)
    rx = load_rx(conn, rx_id, lock=True)
    if rx.status != "reviewed":
        raise ApiError(409, "RX_STATE", "Resep belum ditelaah atau sudah diproses.")
    controlled = any(i.controlled_class != "none" for i in rx.items)
    high_risk = controlled or any(i.is_lasa for i in rx.items)
    if controlled:
        staff.require_any(NARCOTIC)
    if high_risk and rx.reviewed_by == staff.user_id:
        raise ApiError(
            409,
            "DOUBLE_VERIFICATION_REQUIRED",
            "Resep narkotika/psikotropika/LASA wajib diserahkan apoteker selain penelaah.",
        )
    today = staff_today(conn, staff, settings)
    # Kunci dan cek semua item dulu: tidak ada mutasi sebelum seluruh stok dipastikan cukup.
    plan = []
    scope = branch_scope.staff_branch(conn, staff)
    for item in rx.items:
        batches = (
            conn.execute(
                text(
                    "SELECT id, item_id, location, batch_no, expires_on, qty_on_hand "  # noqa: S608 - konstan
                    "FROM item_batches WHERE item_id = :i AND location = :l AND qty_on_hand > 0 "
                    f"AND {branch_scope.clause('branch_id')} "
                    "AND expires_on > :today ORDER BY expires_on, batch_no FOR UPDATE"
                ),
                {"i": item.item_id, "l": body.location, "today": today, "scope_branch": scope},
            )
            .mappings()
            .all()
        )
        if sum(b["qty_on_hand"] for b in batches) < item.quantity:
            raise ApiError(
                409, "INSUFFICIENT_STOCK", f"Stok {item.name} di {body.location} tidak mencukupi."
            )
        plan.append((item, batches))
    for item, batches in plan:
        remaining = item.quantity
        verifier = rx.reviewed_by if (item.controlled_class != "none" or item.is_lasa) else None
        for batch in batches:
            if remaining == 0:
                break
            take = min(remaining, batch["qty_on_hand"])
            move_stock(
                conn,
                batch,
                -take,
                "dispense",
                staff,
                verified_by=verifier,
                prescription_item_id=item.id,
            )
            remaining -= take
        conn.execute(
            text("UPDATE prescription_items SET dispensed_qty = quantity WHERE id = :id"),
            {"id": item.id},
        )
    conn.execute(
        text(
            "UPDATE prescriptions SET status = 'dispensed', dispensed_by = :by, "
            "dispensed_at = now(), dispensed_location = :l WHERE id = :id"
        ),
        {"by": staff.user_id, "l": body.location, "id": rx_id},
    )
    audit.record(
        conn,
        staff,
        "pharmacy.rx.dispense",
        ("prescription", str(rx_id)),
        {"location": body.location, "double_verified": high_risk},
    )
    return load_rx(conn, rx_id)


@router.post("/api/v1/pharmacy/prescriptions/{rx_id}/cancel")
def cancel_prescription(rx_id: uuid.UUID, staff: Staff, conn: Conn) -> RxView:
    staff.require_any(RX_WRITE)
    rx = load_rx(conn, rx_id, lock=True)
    if rx.prescriber_id != staff.user_id:
        raise ApiError(403, "NOT_PRESCRIBER", "Hanya penulis resep yang bisa membatalkan.")
    if rx.status != "submitted":
        raise ApiError(409, "RX_STATE", "Resep yang sudah ditelaah tidak bisa dibatalkan.")
    conn.execute(
        text("UPDATE prescriptions SET status = 'cancelled' WHERE id = :id"), {"id": rx_id}
    )
    audit.record(conn, staff, "rx.cancel", ("prescription", str(rx_id)))
    return load_rx(conn, rx_id)


class LabelBatch(BaseModel):
    batch_no: str
    expires_on: date
    quantity: int


class Label(BaseModel):
    item_name: str
    strength: str | None
    dosage_form: str | None
    quantity: int
    uom: str
    signa: str
    instructions: str | None
    warnings: list[str]
    batches: list[LabelBatch]


class LabelSheet(BaseModel):
    prescription_id: uuid.UUID
    patient_name: str
    mrn: str
    birth_date: date
    prescriber_name: str
    dispensed_at: datetime
    labels: list[Label]


@router.get("/api/v1/pharmacy/prescriptions/{rx_id}/labels")
def prescription_labels(rx_id: uuid.UUID, staff: Staff, conn: Conn) -> LabelSheet:
    """Data etiket obat; dicetak peramban. Hanya resep yang sudah diserahkan."""
    staff.require_any(LABEL)
    rx = load_rx(conn, rx_id)
    if rx.status != "dispensed" or rx.dispensed_at is None:
        raise ApiError(409, "RX_STATE", "Etiket hanya untuk resep yang sudah diserahkan.")
    patient = conn.execute(
        text("SELECT full_name, mrn, birth_date FROM patients WHERE id = :id"),
        {"id": rx.patient_id},
    ).one()
    batches: dict[uuid.UUID, list[LabelBatch]] = {i.id: [] for i in rx.items}
    for b in conn.execute(
        text(
            "SELECT c.prescription_item_id, b.batch_no, b.expires_on, -c.qty_delta AS quantity "
            "FROM stock_cards c JOIN item_batches b ON b.id = c.batch_id "
            "WHERE c.prescription_item_id = ANY(:ids) ORDER BY b.expires_on"
        ),
        {"ids": list(batches)},
    ).mappings():
        batches[b["prescription_item_id"]].append(
            LabelBatch(batch_no=b["batch_no"], expires_on=b["expires_on"], quantity=b["quantity"])
        )
    labels = []
    for i in rx.items:
        warnings = []
        if i.controlled_class != "none":
            warnings.append(i.controlled_class.capitalize())
        if i.is_lasa:
            warnings.append("LASA")
        if i.is_high_alert:
            warnings.append("High Alert")
        labels.append(
            Label(
                item_name=i.name,
                strength=i.strength,
                dosage_form=i.dosage_form,
                quantity=i.quantity,
                uom=i.uom,
                signa=i.signa,
                instructions=i.instructions,
                warnings=warnings,
                batches=batches[i.id],
            )
        )
    audit.record(conn, staff, "pharmacy.label.print", ("prescription", str(rx_id)))
    return LabelSheet(
        prescription_id=rx.id,
        patient_name=patient.full_name,
        mrn=patient.mrn,
        birth_date=patient.birth_date,
        prescriber_name=rx.prescriber_name,
        dispensed_at=rx.dispensed_at,
        labels=labels,
    )
