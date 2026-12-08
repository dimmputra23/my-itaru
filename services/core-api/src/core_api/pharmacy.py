"""Farmasi & Inventori (domain 05, ADR-0018): katalog, stok batch, kartu stok, defecta.

Setiap perubahan stok lewat `move_stock`: baris batch dikunci, saldo diperbarui, kartu stok
append-only ditulis dalam transaksi yang sama. Alasan penyesuaian tidak masuk audit details.
"""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from core_api import audit, branch_scope
from core_api.config import Settings
from core_api.edge_auth import Staff, StaffContext
from core_api.errors import ApiError
from core_api.hr import SettingsDep, checked, month_range, staff_today
from core_api.models.pharmacy import ITEM_CODE_PATTERN, KFA_PATTERN, LOCATION_PATTERN
from core_api.patients import Conn

RX_WRITE = "rx.write"
REVIEW = "pharmacy.rx.review"
LABEL = "pharmacy.label.print"
STOCK = "pharmacy.stock.manage"
NARCOTIC = "pharmacy.narcotic.dispense"
DEFECTA = "pharmacy.defecta.manage"
PHARMACY_ANY = (REVIEW, LABEL, STOCK, NARCOTIC, DEFECTA)
LIST_LIMIT = 200

Location = Annotated[str, Field(pattern=LOCATION_PATTERN)]
LocationQuery = Annotated[str, Query(pattern=LOCATION_PATTERN)]
Kind = Literal["obat", "bmhp", "alkes"]
Controlled = Literal["none", "narkotika", "psikotropika"]

router = APIRouter(tags=["pharmacy"])


def month_bounds(month: str, settings: Settings) -> tuple[datetime, datetime]:
    """'YYYY-MM' → [awal bulan, awal bulan berikutnya) di zona faskes."""
    first, last = month_range(month)
    tz = ZoneInfo(settings.facility_timezone)
    return (
        datetime.combine(first, time.min, tz),
        datetime.combine(last + timedelta(days=1), time.min, tz),
    )


def like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


# ---------- katalog ----------


class ItemFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    dosage_form: str | None = Field(default=None, max_length=64)
    strength: str | None = Field(default=None, max_length=64)
    uom: str = Field(min_length=1, max_length=16)
    kind: Kind = "obat"
    kfa_code: str | None = Field(default=None, pattern=KFA_PATTERN)
    is_fornas: bool = False
    controlled_class: Controlled = "none"
    is_lasa: bool = False
    is_high_alert: bool = False
    min_stock: int = Field(default=0, ge=0, le=10_000_000)
    max_stock: int = Field(default=0, ge=0, le=10_000_000)
    is_active: bool = True


class ItemCreate(ItemFields):
    code: str = Field(pattern=ITEM_CODE_PATTERN)

    @model_validator(mode="after")
    def consistent(self) -> "ItemCreate":
        if self.max_stock < self.min_stock:
            raise ValueError("stok maksimum harus >= stok minimum")
        if self.controlled_class != "none" and self.kind != "obat":
            raise ValueError("golongan narkotika/psikotropika hanya untuk jenis obat")
        return self


class ItemUpdate(BaseModel):
    """Hanya kolom yang dikirim yang diubah; kolom wajib tidak boleh null."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    dosage_form: str | None = Field(default=None, max_length=64)
    strength: str | None = Field(default=None, max_length=64)
    uom: str | None = Field(default=None, min_length=1, max_length=16)
    kind: Kind | None = None
    kfa_code: str | None = Field(default=None, pattern=KFA_PATTERN)
    is_fornas: bool | None = None
    controlled_class: Controlled | None = None
    is_lasa: bool | None = None
    is_high_alert: bool | None = None
    min_stock: int | None = Field(default=None, ge=0, le=10_000_000)
    max_stock: int | None = Field(default=None, ge=0, le=10_000_000)
    is_active: bool | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "ItemUpdate":
        if not self.model_fields_set:
            raise ValueError("minimal satu kolom diubah")
        required = {"name", "uom", "kind", "is_fornas", "controlled_class", "is_lasa"}
        required |= {"is_high_alert", "min_stock", "max_stock", "is_active"}
        nulled = [f for f in self.model_fields_set & required if getattr(self, f) is None]
        if nulled:
            raise ValueError(f"kolom wajib tidak boleh null: {', '.join(sorted(nulled))}")
        return self


class ItemView(ItemFields):
    id: uuid.UUID
    code: str


ITEM_COLS = (
    "id, code, name, generic_name, dosage_form, strength, uom, kind, kfa_code, is_fornas, "
    "controlled_class, is_lasa, is_high_alert, min_stock, max_stock, is_active"
)
_ITEM_CONFLICT = ("ITEM_CONFLICT", "Kode item sudah dipakai atau isian tidak konsisten.")


def load_item(conn: Connection, item_id: uuid.UUID) -> RowMapping:
    row = (
        conn.execute(text(f"SELECT {ITEM_COLS} FROM items_catalog WHERE id = :id"), {"id": item_id})  # noqa: S608 - konstan
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "ITEM_NOT_FOUND", "Item tidak ditemukan.")
    return row


def is_controlled(item: RowMapping) -> bool:
    return item["controlled_class"] != "none"


@router.post("/api/v1/pharmacy/items", status_code=status.HTTP_201_CREATED)
def create_item(body: ItemCreate, staff: Staff, conn: Conn) -> ItemView:
    staff.require_any(STOCK)
    values = body.model_dump()
    cols = ", ".join(values)
    row = checked(
        conn,
        f"INSERT INTO items_catalog ({cols}) VALUES ({', '.join(':' + c for c in values)}) "  # noqa: S608 - nama kolom dari model
        f"RETURNING {ITEM_COLS}",
        values,
        *_ITEM_CONFLICT,
    )
    audit.record(conn, staff, "pharmacy.item.create", ("item", str(row["id"])))
    return ItemView(**dict(row))


@router.patch("/api/v1/pharmacy/items/{item_id}")
def update_item(item_id: uuid.UUID, body: ItemUpdate, staff: Staff, conn: Conn) -> ItemView:
    staff.require_any(STOCK)
    load_item(conn, item_id)
    values = body.model_dump(include=body.model_fields_set)
    sets = ", ".join(f"{c} = :{c}" for c in values)
    row = checked(
        conn,
        f"UPDATE items_catalog SET {sets}, updated_at = now() WHERE id = :id RETURNING {ITEM_COLS}",  # noqa: S608 - nama kolom dari model
        {**values, "id": item_id},
        *_ITEM_CONFLICT,
    )
    audit.record(
        conn, staff, "pharmacy.item.update", ("item", str(item_id)), {"fields": sorted(values)}
    )
    return ItemView(**dict(row))


@router.get("/api/v1/pharmacy/items")
def list_items(
    staff: Staff,
    conn: Conn,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    include_inactive: bool = False,
) -> dict[str, list[ItemView]]:
    """Katalog untuk dokter (e-resep) dan farmasi; item nonaktif hanya untuk pengelola stok."""
    # Petugas OK memilih BMHP operasi dan isi paket (ADR-0020).
    staff.require_any(RX_WRITE, *PHARMACY_ANY, "ok.schedule.manage", "ok.package.manage")
    if include_inactive:
        staff.require_any(STOCK)
    clauses = ["(:all OR is_active)"]
    params: dict[str, object] = {"all": include_inactive, "n": LIST_LIMIT}
    if q:
        clauses.append("(name ILIKE :q OR generic_name ILIKE :q OR code ILIKE :q)")
        params["q"] = like(q)
    rows = conn.execute(
        text(
            f"SELECT {ITEM_COLS} FROM items_catalog WHERE {' AND '.join(clauses)} "  # noqa: S608 - klausa konstan
            "ORDER BY name LIMIT :n"
        ),
        params,
    ).mappings()
    return {"items": [ItemView(**dict(r)) for r in rows]}


# ---------- stok ----------


def move_stock(
    conn: Connection,
    batch: RowMapping,
    delta: int,
    movement: str,
    staff: StaffContext,
    *,
    verified_by: uuid.UUID | None = None,
    prescription_item_id: uuid.UUID | None = None,
    defecta_order_id: uuid.UUID | None = None,
    surgery_consumable_id: uuid.UUID | None = None,
    note: str | None = None,
) -> int:
    """Ubah saldo batch yang SUDAH dikunci pemanggil dan tulis kartu stok. Kembalikan saldo baru."""
    balance = batch["qty_on_hand"] + delta
    if balance < 0:
        raise ApiError(409, "INSUFFICIENT_STOCK", "Stok batch tidak mencukupi.")
    conn.execute(
        text("UPDATE item_batches SET qty_on_hand = :q WHERE id = :id"),
        {"q": balance, "id": batch["id"]},
    )
    conn.execute(
        text(
            "INSERT INTO stock_cards (batch_id, item_id, location, movement, qty_delta, "
            "balance_after, prescription_item_id, defecta_order_id, surgery_consumable_id, note, "
            "performed_by, verified_by) "
            "VALUES (:b, :i, :l, :m, :d, :bal, :rx, :df, :sc, :note, :by, :ver)"
        ),
        {
            "b": batch["id"],
            "i": batch["item_id"],
            "l": batch["location"],
            "m": movement,
            "d": delta,
            "bal": balance,
            "rx": prescription_item_id,
            "df": defecta_order_id,
            "sc": surgery_consumable_id,
            "note": note,
            "by": staff.user_id,
            "ver": verified_by,
        },
    )
    return balance


BATCH_COLS = "id, item_id, branch_id, location, batch_no, expires_on, qty_on_hand"


def lock_batch(conn: Connection, batch_id: uuid.UUID) -> RowMapping:
    row = (
        conn.execute(
            text(f"SELECT {BATCH_COLS} FROM item_batches WHERE id = :id FOR UPDATE"),  # noqa: S608 - konstan
            {"id": batch_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "BATCH_NOT_FOUND", "Batch tidak ditemukan.")
    return row


def lock_scoped_batch(conn: Connection, staff: StaffContext, batch_id: uuid.UUID) -> RowMapping:
    """Seperti `lock_batch`, tetapi batch cabang lain dianggap tidak ada (ADR-0033)."""
    batch = lock_batch(conn, batch_id)
    if not branch_scope.visible(branch_scope.staff_branch(conn, staff), batch["branch_id"]):
        raise ApiError(404, "BATCH_NOT_FOUND", "Batch tidak ditemukan.")
    return batch


def upsert_batch(
    conn: Connection,
    item_id: uuid.UUID,
    location: str,
    batch_no: str,
    expires_on: date,
    branch_id: uuid.UUID | None,
) -> RowMapping:
    """Batch tujuan (dibuat bila belum ada), terkunci untuk mutasi."""
    params = {"i": item_id, "br": branch_id, "l": location, "b": batch_no, "e": expires_on}
    conn.execute(
        text(
            "INSERT INTO item_batches (item_id, branch_id, location, batch_no, expires_on) "
            "VALUES (:i, :br, :l, :b, :e) "
            "ON CONFLICT (item_id, branch_id, location, batch_no, expires_on) DO NOTHING"
        ),
        params,
    )
    return (
        conn.execute(
            text(
                f"SELECT {BATCH_COLS} FROM item_batches WHERE item_id = :i AND location = :l "  # noqa: S608 - konstan
                "AND batch_no = :b AND expires_on = :e "
                "AND branch_id IS NOT DISTINCT FROM CAST(:br AS uuid) FOR UPDATE"
            ),
            params,
        )
        .mappings()
        .one()
    )


class BatchView(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    uom: str
    branch_id: uuid.UUID | None
    location: str
    batch_no: str
    expires_on: date
    qty_on_hand: int
    expired: bool


class Receive(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_id: uuid.UUID
    location: Location
    batch_no: str = Field(min_length=1, max_length=64)
    expires_on: date
    quantity: int = Field(gt=0, le=10_000_000)
    defecta_order_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class Transfer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: uuid.UUID
    to_location: Location
    quantity: int = Field(gt=0, le=10_000_000)


class Adjust(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    batch_id: uuid.UUID
    quantity_delta: int = Field(ge=-10_000_000, le=10_000_000)
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def nonzero(self) -> "Adjust":
        if self.quantity_delta == 0:
            raise ValueError("selisih penyesuaian tidak boleh 0")
        return self


class MoveResult(BaseModel):
    batch_id: uuid.UUID
    balance: int


@router.post("/api/v1/pharmacy/stock/receive", status_code=status.HTTP_201_CREATED)
def receive_stock(body: Receive, staff: Staff, conn: Conn, settings: SettingsDep) -> MoveResult:
    staff.require_any(STOCK)
    item = load_item(conn, body.item_id)
    if not item["is_active"]:
        raise ApiError(409, "ITEM_INACTIVE", "Item nonaktif tidak bisa diterima.")
    if body.expires_on <= staff_today(conn, staff, settings):
        raise ApiError(409, "BATCH_EXPIRED", "Batch sudah kedaluwarsa.")
    if body.defecta_order_id is not None:
        order = (
            conn.execute(
                text(
                    "SELECT item_id, location, status FROM defecta_orders WHERE id = :id FOR UPDATE"
                ),
                {"id": body.defecta_order_id},
            )
            .mappings()
            .one_or_none()
        )
        if order is None:
            raise ApiError(404, "DEFECTA_NOT_FOUND", "Defecta tidak ditemukan.")
        if order["status"] != "ordered":
            raise ApiError(409, "DEFECTA_NOT_ORDERED", "Defecta belum dipesan atau sudah selesai.")
        if order["item_id"] != body.item_id or order["location"] != body.location:
            raise ApiError(409, "DEFECTA_MISMATCH", "Item/lokasi tidak sama dengan defecta.")
        conn.execute(
            text(
                "UPDATE defecta_orders SET status = 'received', received_at = now() WHERE id = :id"
            ),
            {"id": body.defecta_order_id},
        )
    branch = branch_scope.assign(conn, branch_scope.staff_branch(conn, staff), body.branch_id)
    batch = upsert_batch(conn, body.item_id, body.location, body.batch_no, body.expires_on, branch)
    balance = move_stock(
        conn, batch, body.quantity, "receive", staff, defecta_order_id=body.defecta_order_id
    )
    audit.record(
        conn,
        staff,
        "pharmacy.stock.receive",
        ("item_batch", str(batch["id"])),
        {
            "quantity": body.quantity,
            "defecta_order_id": body.defecta_order_id and str(body.defecta_order_id),
        },
    )
    return MoveResult(batch_id=batch["id"], balance=balance)


@router.post("/api/v1/pharmacy/stock/transfer")
def transfer_stock(body: Transfer, staff: Staff, conn: Conn) -> MoveResult:
    """Mutasi antar gudang/depo: batch sumber berkurang, batch sama di tujuan bertambah."""
    staff.require_any(STOCK)
    source = lock_scoped_batch(conn, staff, body.batch_id)
    if source["location"] == body.to_location:
        raise ApiError(409, "SAME_LOCATION", "Lokasi tujuan sama dengan asal.")
    item = load_item(conn, source["item_id"])
    if is_controlled(item):
        staff.require_any(NARCOTIC)
    move_stock(conn, source, -body.quantity, "transfer_out", staff)
    target = upsert_batch(
        conn,
        source["item_id"],
        body.to_location,
        source["batch_no"],
        source["expires_on"],
        source["branch_id"],
    )
    balance = move_stock(conn, target, body.quantity, "transfer_in", staff)
    audit.record(
        conn,
        staff,
        "pharmacy.stock.transfer",
        ("item_batch", str(source["id"])),
        {"to_batch": str(target["id"]), "quantity": body.quantity},
    )
    return MoveResult(batch_id=target["id"], balance=balance)


@router.post("/api/v1/pharmacy/stock/adjust")
def adjust_stock(body: Adjust, staff: Staff, conn: Conn) -> MoveResult:
    """Koreksi stok opname/rusak; obat terkendali butuh izin narkotika."""
    staff.require_any(STOCK)
    batch = lock_scoped_batch(conn, staff, body.batch_id)
    if is_controlled(load_item(conn, batch["item_id"])):
        staff.require_any(NARCOTIC)
    balance = move_stock(conn, batch, body.quantity_delta, "adjust", staff, note=body.reason)
    audit.record(
        conn,
        staff,
        "pharmacy.stock.adjust",
        ("item_batch", str(batch["id"])),
        {"quantity_delta": body.quantity_delta},
    )
    return MoveResult(batch_id=batch["id"], balance=balance)


_BATCH_SELECT = (
    "SELECT b.id, b.item_id, i.code AS item_code, i.name AS item_name, i.uom, b.branch_id, "
    "b.location, "
    "b.batch_no, b.expires_on, b.qty_on_hand, b.expires_on <= :today AS expired "
    "FROM item_batches b JOIN items_catalog i ON i.id = b.item_id"
)


@router.get("/api/v1/pharmacy/stock")
def list_stock(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    location: LocationQuery | None = None,
    item_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(min_length=2, max_length=100)] = None,
    include_empty: bool = False,
) -> dict[str, list[BatchView]]:
    staff.require_any(*PHARMACY_ANY)
    clauses = ["(:empty OR b.qty_on_hand > 0)", branch_scope.clause("b.branch_id")]
    params: dict[str, object] = {
        "scope_branch": branch_scope.staff_branch(conn, staff),
        "today": staff_today(conn, staff, settings),
        "empty": include_empty,
        "n": LIST_LIMIT,
    }
    if location:
        clauses.append("b.location = :loc")
        params["loc"] = location
    if item_id:
        clauses.append("b.item_id = :item")
        params["item"] = item_id
    if q:
        clauses.append("(i.name ILIKE :q OR i.code ILIKE :q OR i.generic_name ILIKE :q)")
        params["q"] = like(q)
    rows = conn.execute(
        text(
            f"{_BATCH_SELECT} WHERE {' AND '.join(clauses)} "
            "ORDER BY i.name, b.location, b.expires_on LIMIT :n"
        ),
        params,
    ).mappings()
    return {"items": [BatchView(**dict(r)) for r in rows]}


@router.get("/api/v1/pharmacy/stock/expiring")
def expiring_stock(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    days: Annotated[int, Query(ge=1, le=730)] = 90,
) -> dict[str, list[BatchView]]:
    """Batch bersaldo yang sudah atau akan kedaluwarsa dalam `days` hari."""
    staff.require_any(*PHARMACY_ANY)
    today = staff_today(conn, staff, settings)
    rows = conn.execute(
        text(
            f"{_BATCH_SELECT} WHERE b.qty_on_hand > 0 AND b.expires_on <= :limit "
            f"AND {branch_scope.clause('b.branch_id')} ORDER BY b.expires_on, i.name LIMIT :n"
        ),
        {
            "today": today,
            "limit": today + timedelta(days=days),
            "n": LIST_LIMIT,
            "scope_branch": branch_scope.staff_branch(conn, staff),
        },
    ).mappings()
    return {"items": [BatchView(**dict(r)) for r in rows]}


class StockCardView(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    batch_no: str
    location: str
    movement: str
    qty_delta: int
    balance_after: int
    prescription_item_id: uuid.UUID | None
    defecta_order_id: uuid.UUID | None
    note: str | None
    performed_by: uuid.UUID
    performer_name: str
    verified_by: uuid.UUID | None
    created_at: datetime


@router.get("/api/v1/pharmacy/stock-cards")
def stock_cards(
    item_id: uuid.UUID,
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    location: LocationQuery | None = None,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> dict[str, list[StockCardView]]:
    staff.require_any(*PHARMACY_ANY)
    load_item(conn, item_id)
    clauses = ["c.item_id = :item", branch_scope.clause("b.branch_id")]
    params: dict[str, object] = {
        "item": item_id,
        "n": 500,
        "scope_branch": branch_scope.staff_branch(conn, staff),
    }
    if location:
        clauses.append("c.location = :loc")
        params["loc"] = location
    if month:
        start, end = month_bounds(month, settings)
        clauses.append("c.created_at >= :start AND c.created_at < :end")
        params |= {"start": start, "end": end}
    rows = conn.execute(
        text(
            "SELECT c.id, c.batch_id, b.batch_no, c.location, c.movement, c.qty_delta, "  # noqa: S608 - klausa konstan
            "c.balance_after, c.prescription_item_id, c.defecta_order_id, c.note, "
            "c.performed_by, u.full_name AS performer_name, c.verified_by, c.created_at "
            "FROM stock_cards c JOIN item_batches b ON b.id = c.batch_id "
            "JOIN staff_users u ON u.id = c.performed_by "
            f"WHERE {' AND '.join(clauses)} ORDER BY c.seq DESC LIMIT :n"  # noqa: S608 - klausa konstan
        ),
        params,
    ).mappings()
    return {"items": [StockCardView(**dict(r)) for r in rows]}


class ControlledRow(BaseModel):
    item_id: uuid.UUID
    code: str
    name: str
    controlled_class: str
    uom: str
    opening: int
    received: int
    issued: int
    closing: int


@router.get("/api/v1/pharmacy/reports/controlled")
def controlled_report(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    location: LocationQuery | None = None,
) -> dict[str, list[ControlledRow]]:
    """Rekap bulanan narkotika/psikotropika dari kartu stok (masuk = delta positif)."""
    staff.require_any(NARCOTIC, STOCK)
    start, end = month_bounds(month, settings)
    rows = conn.execute(
        text(
            "SELECT i.id AS item_id, i.code, i.name, i.controlled_class, i.uom, "
            "COALESCE(SUM(c.qty_delta) FILTER (WHERE c.created_at < :start), 0) AS opening, "
            "COALESCE(SUM(c.qty_delta) FILTER (WHERE c.created_at >= :start "
            "AND c.created_at < :end AND c.qty_delta > 0), 0) AS received, "
            "COALESCE(-SUM(c.qty_delta) FILTER (WHERE c.created_at >= :start "
            "AND c.created_at < :end AND c.qty_delta < 0), 0) AS issued, "
            "COALESCE(SUM(c.qty_delta) FILTER (WHERE c.created_at < :end), 0) AS closing "
            "FROM items_catalog i LEFT JOIN stock_cards c ON c.item_id = i.id "
            "AND (CAST(:loc AS text) IS NULL OR c.location = :loc) "
            "WHERE i.controlled_class <> 'none' "
            "GROUP BY i.id ORDER BY i.controlled_class, i.name"
        ),
        {"start": start, "end": end, "loc": location},
    ).mappings()
    return {"items": [ControlledRow(**dict(r)) for r in rows]}


# ---------- defecta ----------


class DefectaSuggestion(BaseModel):
    item_id: uuid.UUID
    code: str
    name: str
    uom: str
    location: str
    on_hand: int
    min_stock: int
    max_stock: int
    suggested: int
    open_order_id: uuid.UUID | None


def _on_hand_sql() -> str:
    return (
        "COALESCE((SELECT SUM(b.qty_on_hand) FROM item_batches b WHERE b.item_id = i.id "
        "AND b.location = :loc AND b.expires_on > :today), 0)"
    )


@router.get("/api/v1/pharmacy/defecta/suggestions")
def defecta_suggestions(
    location: LocationQuery, staff: Staff, conn: Conn, settings: SettingsDep
) -> dict[str, list[DefectaSuggestion]]:
    """Item aktif dengan stok belum kedaluwarsa di bawah minimum; usulan = maks − stok."""
    staff.require_any(DEFECTA)
    rows = conn.execute(
        text(
            "SELECT * FROM (SELECT i.id AS item_id, i.code, i.name, i.uom, "  # noqa: S608 - konstan
            f"CAST(:loc AS text) AS location, {_on_hand_sql()} AS on_hand, "
            "i.min_stock, i.max_stock, (SELECT d.id FROM defecta_orders d WHERE d.item_id = i.id "
            "AND d.location = :loc AND d.status IN ('draft', 'ordered')) AS open_order_id "
            "FROM items_catalog i WHERE i.is_active AND i.min_stock > 0) s "
            "WHERE on_hand < min_stock ORDER BY name LIMIT :n"
        ),
        {"loc": location, "today": staff_today(conn, staff, settings), "n": LIST_LIMIT},
    ).mappings()
    return {
        "items": [
            DefectaSuggestion(**dict(r), suggested=max(r["max_stock"] - r["on_hand"], 0))
            for r in rows
        ]
    }


class DefectaCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    location: Location


class DefectaOrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qty_ordered: int = Field(gt=0, le=10_000_000)


class DefectaView(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    code: str
    name: str
    uom: str
    location: str
    qty_suggested: int
    qty_ordered: int | None
    status: str
    created_at: datetime
    ordered_at: datetime | None
    received_at: datetime | None


_DEFECTA_SELECT = (
    "SELECT d.id, d.item_id, i.code, i.name, i.uom, d.location, d.qty_suggested, "
    "d.qty_ordered, d.status, d.created_at, d.ordered_at, d.received_at "
    "FROM defecta_orders d JOIN items_catalog i ON i.id = d.item_id"
)


def _defecta(conn: Connection, order_id: uuid.UUID) -> DefectaView:
    row = (
        conn.execute(text(f"{_DEFECTA_SELECT} WHERE d.id = :id"), {"id": order_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "DEFECTA_NOT_FOUND", "Defecta tidak ditemukan.")
    return DefectaView(**dict(row))


@router.post("/api/v1/pharmacy/defecta", status_code=status.HTTP_201_CREATED)
def create_defecta(
    body: DefectaCreate, staff: Staff, conn: Conn, settings: SettingsDep
) -> DefectaView:
    """Draf defecta; jumlah usulan dihitung server dari stok saat ini, bukan dari klien."""
    staff.require_any(DEFECTA)
    item = load_item(conn, body.item_id)
    if not item["is_active"]:
        raise ApiError(409, "ITEM_INACTIVE", "Item nonaktif.")
    on_hand = conn.execute(
        text(f"SELECT {_on_hand_sql()} FROM items_catalog i WHERE i.id = :id"),  # noqa: S608 - konstan
        {"id": body.item_id, "loc": body.location, "today": staff_today(conn, staff, settings)},
    ).scalar_one()
    row = checked(
        conn,
        "INSERT INTO defecta_orders (item_id, location, qty_suggested, created_by) "
        "VALUES (:i, :l, :q, :by) RETURNING id",
        {
            "i": body.item_id,
            "l": body.location,
            "q": max(item["max_stock"] - on_hand, 0),
            "by": staff.user_id,
        },
        "DEFECTA_OPEN_EXISTS",
        "Sudah ada defecta terbuka untuk item dan lokasi ini.",
    )
    audit.record(conn, staff, "pharmacy.defecta.create", ("defecta_order", str(row["id"])))
    return _defecta(conn, row["id"])


@router.get("/api/v1/pharmacy/defecta")
def list_defecta(
    staff: Staff,
    conn: Conn,
    status_: Annotated[
        Literal["draft", "ordered", "received", "cancelled"] | None, Query(alias="status")
    ] = None,
    location: LocationQuery | None = None,
) -> dict[str, list[DefectaView]]:
    staff.require_any(DEFECTA, STOCK)
    rows = conn.execute(
        text(
            f"{_DEFECTA_SELECT} WHERE (CAST(:s AS text) IS NULL OR d.status = :s) "
            "AND (CAST(:loc AS text) IS NULL OR d.location = :loc) "
            "ORDER BY d.created_at DESC LIMIT :n"
        ),
        {"s": status_, "loc": location, "n": LIST_LIMIT},
    ).mappings()
    return {"items": [DefectaView(**dict(r)) for r in rows]}


def _transition(
    conn: Connection, order_id: uuid.UUID, frm: str, sql: str, params: dict[str, object]
) -> None:
    current = conn.execute(
        text("SELECT status FROM defecta_orders WHERE id = :id FOR UPDATE"), {"id": order_id}
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "DEFECTA_NOT_FOUND", "Defecta tidak ditemukan.")
    if current not in frm.split(","):
        raise ApiError(409, "DEFECTA_STATE", "Status defecta tidak mengizinkan aksi ini.")
    conn.execute(text(sql), {**params, "id": order_id})


@router.post("/api/v1/pharmacy/defecta/{order_id}/order")
def order_defecta(
    order_id: uuid.UUID, body: DefectaOrderBody, staff: Staff, conn: Conn
) -> DefectaView:
    staff.require_any(DEFECTA)
    _transition(
        conn,
        order_id,
        "draft",
        "UPDATE defecta_orders SET status = 'ordered', qty_ordered = :q, ordered_by = :by, "
        "ordered_at = now() WHERE id = :id",
        {"q": body.qty_ordered, "by": staff.user_id},
    )
    audit.record(
        conn,
        staff,
        "pharmacy.defecta.order",
        ("defecta_order", str(order_id)),
        {"qty_ordered": body.qty_ordered},
    )
    return _defecta(conn, order_id)


@router.post("/api/v1/pharmacy/defecta/{order_id}/cancel")
def cancel_defecta(order_id: uuid.UUID, staff: Staff, conn: Conn) -> DefectaView:
    staff.require_any(DEFECTA)
    _transition(
        conn,
        order_id,
        "draft,ordered",
        "UPDATE defecta_orders SET status = 'cancelled' WHERE id = :id",
        {},
    )
    audit.record(conn, staff, "pharmacy.defecta.cancel", ("defecta_order", str(order_id)))
    return _defecta(conn, order_id)
