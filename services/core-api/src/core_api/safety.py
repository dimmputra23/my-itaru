"""Domain 15 Patient Safety (ADR-0028): alergi, interaksi obat, aturan LASA/high-alert, insiden.

Alergi tulis = peran klinis (dokter, perawat, apoteker); baca juga `patient.read`.
Master interaksi & LASA/high-alert = `safety.rules.manage` (apoteker); baca juga penulis resep
dan penelaah. Insiden: semua staf terautentikasi boleh melapor dan melihat laporannya sendiri;
`safety.incident.manage` (kepala unit/Tim KPRS) melihat semua, memberi grading, dan menutup.
Audit hanya id/status; nama alergen, reaksi, uraian insiden tidak diaudit.
B4 (ADR-0041): master zat aktif (kode KFA) + batas dosis maksimum, kandungan zat per item, dan
interaksi per zat; tanpa data → `unchecked` (belum ada data), bukan peringatan karangan.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, Row, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import Conn

RULES = "safety.rules.manage"
INCIDENT = "safety.incident.manage"
RX_WRITE = "rx.write"
REVIEW = "pharmacy.rx.review"
ALLERGY_WRITE = (RX_WRITE, "triage.write", "vitals.write", "nursing.care.write", REVIEW)
ALLERGY_READ = (*ALLERGY_WRITE, "patient.read")
RULES_READ = (RULES, RX_WRITE, REVIEW)

router = APIRouter(tags=["patient-safety"])

AllergenKind = Literal["obat", "makanan", "lingkungan", "lainnya"]
AllergySeverity = Literal["ringan", "sedang", "berat"]
InteractionSeverity = Literal["minor", "moderat", "mayor", "kontraindikasi"]
RuleKind = Literal["lasa", "high_alert"]
IncidentType = Literal["ktd", "knc", "ktc", "kpc", "sentinel"]
Grading = Literal["biru", "hijau", "kuning", "merah"]
IncidentStatus = Literal["reported", "investigating", "closed"]


class _SafetyIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _constraint(exc: IntegrityError) -> str | None:
    return getattr(exc.orig.diag, "constraint_name", None)  # type: ignore[union-attr]


def _drug(conn: Connection, item_id: uuid.UUID) -> dict:
    row = (
        conn.execute(
            text("SELECT id, name, generic_name, kind FROM items_catalog WHERE id = :id"),
            {"id": item_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError(404, "ITEM_NOT_FOUND", "Item tidak ditemukan di katalog.")
    if row["kind"] != "obat":
        raise ApiError(422, "SAFETY_ITEM_NOT_DRUG", "Item harus berjenis obat.")
    return dict(row)


# ---------- alergi pasien ----------


class AllergyView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    allergen_kind: str
    item_id: uuid.UUID | None
    item_name: str | None
    allergen: str
    reaction: str | None
    severity: str
    status: str
    recorded_by_name: str
    recorded_at: datetime
    inactivated_at: datetime | None


class AllergyCreate(_SafetyIn):
    allergen_kind: AllergenKind
    item_id: uuid.UUID | None = None
    allergen: str | None = Field(default=None, min_length=1, max_length=200)
    reaction: str | None = Field(default=None, max_length=500)
    severity: AllergySeverity


_A_SELECT = (
    "SELECT a.id, a.patient_id, a.allergen_kind, a.item_id, i.name AS item_name, a.allergen, "
    "a.reaction, a.severity, a.status, u.full_name AS recorded_by_name, a.recorded_at, "
    "a.inactivated_at FROM patient_allergies a JOIN staff_users u ON u.id = a.recorded_by "
    "LEFT JOIN items_catalog i ON i.id = a.item_id"
)


def _allergy(conn: Connection, allergy_id: uuid.UUID) -> AllergyView:
    row = conn.execute(text(f"{_A_SELECT} WHERE a.id = :id"), {"id": allergy_id}).mappings()
    found = row.first()
    if found is None:
        raise ApiError(404, "ALLERGY_NOT_FOUND", "Data alergi tidak ditemukan.")
    return AllergyView(**dict(found))


def _require_patient(conn: Connection, patient_id: uuid.UUID) -> None:
    if (
        conn.execute(text("SELECT 1 FROM patients WHERE id = :id"), {"id": patient_id}).first()
        is None
    ):
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")


@router.get("/api/v1/patients/{patient_id}/allergies")
def list_allergies(
    patient_id: uuid.UUID,
    staff: Staff,
    conn: Conn,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[AllergyView]:
    """Alergi aktif dulu (berat → ringan), lalu terbaru."""
    staff.require_any(*ALLERGY_READ)
    _require_patient(conn, patient_id)
    where = "" if include_inactive else " AND a.status = 'active'"
    rows = conn.execute(
        text(
            f"{_A_SELECT} WHERE a.patient_id = :p{where} ORDER BY a.status, "  # noqa: S608 - konstan
            "array_position(ARRAY['berat','sedang','ringan']::text[], a.severity::text), "
            "a.recorded_at DESC"
        ),
        {"p": patient_id},
    ).mappings()
    return [AllergyView(**dict(r)) for r in rows]


@router.post("/api/v1/patients/{patient_id}/allergies", status_code=status.HTTP_201_CREATED)
def create_allergy(
    patient_id: uuid.UUID, body: AllergyCreate, staff: Staff, conn: Conn
) -> AllergyView:
    """Catat alergi. Alergi obat dengan item katalog: nama alergen default = nama generik item."""
    staff.require_any(*ALLERGY_WRITE)
    _require_patient(conn, patient_id)
    allergen = body.allergen
    if body.item_id is not None:
        if body.allergen_kind != "obat":
            raise ApiError(422, "ALLERGY_ITEM_NOT_DRUG", "Item katalog hanya untuk alergi obat.")
        item = _drug(conn, body.item_id)
        allergen = allergen or item["generic_name"] or item["name"]
    if not allergen:
        raise ApiError(422, "ALLERGY_ALLERGEN_REQUIRED", "Nama alergen wajib diisi.")
    try:
        with conn.begin_nested():
            allergy_id = conn.execute(
                text(
                    "INSERT INTO patient_allergies (patient_id, allergen_kind, item_id, allergen, "
                    "reaction, severity, recorded_by) VALUES (:p, :k, :i, :a, :r, :s, :by) "
                    "RETURNING id"
                ),
                {
                    "p": patient_id,
                    "k": body.allergen_kind,
                    "i": body.item_id,
                    "a": allergen,
                    "r": body.reaction,
                    "s": body.severity,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        if _constraint(exc) != "uq_patient_allergies_active_item":
            raise
        raise ApiError(409, "ALLERGY_DUPLICATE", "Alergi obat ini sudah tercatat aktif.") from exc
    audit.record(conn, staff, "allergy.create", ("patient_allergy", str(allergy_id)), {})
    return _allergy(conn, allergy_id)


@router.post("/api/v1/patient-allergies/{allergy_id}/inactivate")
def inactivate_allergy(allergy_id: uuid.UUID, staff: Staff, conn: Conn) -> AllergyView:
    """Nonaktifkan (salah input/tidak alergi lagi); riwayat tetap tersimpan."""
    staff.require_any(*ALLERGY_WRITE)
    done = conn.execute(
        text(
            "UPDATE patient_allergies SET status = 'inactive', inactivated_by = :by, "
            "inactivated_at = now() WHERE id = :id AND status = 'active' RETURNING id"
        ),
        {"id": allergy_id, "by": staff.user_id},
    ).first()
    if done is None:
        _allergy(conn, allergy_id)  # 404 bila tidak ada
        raise ApiError(409, "ALLERGY_ALREADY_INACTIVE", "Alergi sudah nonaktif.")
    audit.record(conn, staff, "allergy.inactivate", ("patient_allergy", str(allergy_id)), {})
    return _allergy(conn, allergy_id)


# ---------- interaksi obat ----------


class InteractionView(BaseModel):
    id: uuid.UUID
    item_a_id: uuid.UUID
    item_a_name: str
    item_b_id: uuid.UUID
    item_b_name: str
    severity: str
    description: str
    recommendation: str | None
    is_active: bool
    created_at: datetime


class InteractionCreate(_SafetyIn):
    item_a_id: uuid.UUID
    item_b_id: uuid.UUID
    severity: InteractionSeverity
    description: str = Field(min_length=1, max_length=1000)
    recommendation: str | None = Field(default=None, max_length=500)


class InteractionUpdate(_SafetyIn):
    severity: InteractionSeverity | None = None
    description: str | None = Field(default=None, min_length=1, max_length=1000)
    recommendation: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


_I_SELECT = (
    "SELECT d.id, d.item_a_id, a.name AS item_a_name, d.item_b_id, b.name AS item_b_name, "
    "d.severity, d.description, d.recommendation, d.is_active, d.created_at "
    "FROM drug_interactions d JOIN items_catalog a ON a.id = d.item_a_id "
    "JOIN items_catalog b ON b.id = d.item_b_id"
)


def _interaction(conn: Connection, interaction_id: uuid.UUID) -> InteractionView:
    row = conn.execute(text(f"{_I_SELECT} WHERE d.id = :id"), {"id": interaction_id}).mappings()
    found = row.first()
    if found is None:
        raise ApiError(404, "INTERACTION_NOT_FOUND", "Interaksi obat tidak ditemukan.")
    return InteractionView(**dict(found))


def _patch(
    conn: Connection, table: str, row_id: uuid.UUID, changes: dict, required: tuple[str, ...]
) -> None:
    for key in required:
        if key in changes and changes[key] is None:
            raise ApiError(422, "SAFETY_FIELD_REQUIRED", "Nilai wajib diisi.")
    if changes:
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        conn.execute(text(f"UPDATE {table} SET {sets} WHERE id = :id"), {**changes, "id": row_id})  # noqa: S608 - tabel konstan, kolom dari model tervalidasi


@router.get("/api/v1/safety/drug-interactions")
def list_interactions(
    staff: Staff,
    conn: Conn,
    item_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[InteractionView]:
    staff.require_any(*RULES_READ)
    where = "" if item_id is None else " WHERE :i IN (d.item_a_id, d.item_b_id)"
    rows = conn.execute(
        text(f"{_I_SELECT}{where} ORDER BY d.is_active DESC, a.name, b.name"),  # noqa: S608 - konstan
        {"i": item_id},
    ).mappings()
    return [InteractionView(**dict(r)) for r in rows]


@router.post("/api/v1/safety/drug-interactions", status_code=status.HTTP_201_CREATED)
def create_interaction(body: InteractionCreate, staff: Staff, conn: Conn) -> InteractionView:
    """Pasangan disimpan berurutan sehingga A–B dan B–A dianggap sama."""
    staff.require_any(RULES)
    if body.item_a_id == body.item_b_id:
        raise ApiError(422, "INTERACTION_SAME_ITEM", "Kedua obat harus berbeda.")
    _drug(conn, body.item_a_id)
    _drug(conn, body.item_b_id)
    a, b = sorted((body.item_a_id, body.item_b_id), key=str)
    try:
        with conn.begin_nested():
            interaction_id = conn.execute(
                text(
                    "INSERT INTO drug_interactions (item_a_id, item_b_id, severity, description, "
                    "recommendation, created_by) VALUES (:a, :b, :s, :d, :r, :by) RETURNING id"
                ),
                {
                    "a": a,
                    "b": b,
                    "s": body.severity,
                    "d": body.description,
                    "r": body.recommendation,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        if _constraint(exc) != "uq_drug_interactions_pair":
            raise
        raise ApiError(409, "INTERACTION_DUPLICATE", "Pasangan interaksi sudah ada.") from exc
    audit.record(
        conn, staff, "drug_interaction.create", ("drug_interaction", str(interaction_id)), {}
    )
    return _interaction(conn, interaction_id)


@router.patch("/api/v1/safety/drug-interactions/{interaction_id}")
def update_interaction(
    interaction_id: uuid.UUID, body: InteractionUpdate, staff: Staff, conn: Conn
) -> InteractionView:
    staff.require_any(RULES)
    _interaction(conn, interaction_id)
    changes = body.model_dump(exclude_unset=True)
    _patch(
        conn, "drug_interactions", interaction_id, changes, ("severity", "description", "is_active")
    )
    if changes:
        audit.record(
            conn,
            staff,
            "drug_interaction.update",
            ("drug_interaction", str(interaction_id)),
            {"fields": sorted(changes)},
        )
    return _interaction(conn, interaction_id)


# ---------- aturan LASA / high-alert ----------


class RuleView(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_name: str
    rule_kind: str
    paired_item_id: uuid.UUID | None
    paired_item_name: str | None
    instruction: str
    requires_double_check: bool
    is_active: bool
    created_at: datetime


class RuleCreate(_SafetyIn):
    item_id: uuid.UUID
    rule_kind: RuleKind
    paired_item_id: uuid.UUID | None = None
    instruction: str = Field(min_length=1, max_length=500)
    requires_double_check: bool = True


class RuleUpdate(_SafetyIn):
    instruction: str | None = Field(default=None, min_length=1, max_length=500)
    requires_double_check: bool | None = None
    is_active: bool | None = None


_R_SELECT = (
    "SELECT r.id, r.item_id, i.name AS item_name, r.rule_kind, r.paired_item_id, "
    "p.name AS paired_item_name, r.instruction, r.requires_double_check, r.is_active, r.created_at "
    "FROM lasa_high_alert_rules r JOIN items_catalog i ON i.id = r.item_id "
    "LEFT JOIN items_catalog p ON p.id = r.paired_item_id"
)


def _rule(conn: Connection, rule_id: uuid.UUID) -> RuleView:
    row = conn.execute(text(f"{_R_SELECT} WHERE r.id = :id"), {"id": rule_id}).mappings().first()
    if row is None:
        raise ApiError(404, "SAFETY_RULE_NOT_FOUND", "Aturan LASA/high-alert tidak ditemukan.")
    return RuleView(**dict(row))


@router.get("/api/v1/safety/lasa-rules")
def list_rules(
    staff: Staff,
    conn: Conn,
    rule_kind: Annotated[RuleKind | None, Query()] = None,
) -> list[RuleView]:
    staff.require_any(*RULES_READ)
    where = "" if rule_kind is None else " WHERE r.rule_kind = :k"
    rows = conn.execute(
        text(f"{_R_SELECT}{where} ORDER BY r.is_active DESC, i.name"),  # noqa: S608 - konstan
        {"k": rule_kind},
    ).mappings()
    return [RuleView(**dict(r)) for r in rows]


@router.post("/api/v1/safety/lasa-rules", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleCreate, staff: Staff, conn: Conn) -> RuleView:
    """Buat aturan dan tandai item katalog (`is_lasa`/`is_high_alert`) untuk verifikasi ganda."""
    staff.require_any(RULES)
    _drug(conn, body.item_id)
    if body.rule_kind == "lasa":
        if body.paired_item_id is None or body.paired_item_id == body.item_id:
            raise ApiError(422, "SAFETY_RULE_PAIR_REQUIRED", "LASA wajib pasangan obat lain.")
        _drug(conn, body.paired_item_id)
    elif body.paired_item_id is not None:
        raise ApiError(422, "SAFETY_RULE_PAIR_FORBIDDEN", "High-alert tidak memakai pasangan.")
    rule_id = conn.execute(
        text(
            "INSERT INTO lasa_high_alert_rules (item_id, rule_kind, paired_item_id, instruction, "
            "requires_double_check, created_by) VALUES (:i, :k, :p, :ins, :dc, :by) RETURNING id"
        ),
        {
            "i": body.item_id,
            "k": body.rule_kind,
            "p": body.paired_item_id,
            "ins": body.instruction,
            "dc": body.requires_double_check,
            "by": staff.user_id,
        },
    ).scalar_one()
    # shortcut: penanda katalog hanya dinyalakan, tidak dimatikan otomatis saat aturan nonaktif.
    flag = "is_lasa" if body.rule_kind == "lasa" else "is_high_alert"
    conn.execute(
        text(f"UPDATE items_catalog SET {flag} = true WHERE id = ANY(:ids)"),  # noqa: S608 - konstan
        {"ids": [i for i in (body.item_id, body.paired_item_id) if i is not None]},
    )
    audit.record(conn, staff, "safety_rule.create", ("lasa_high_alert_rule", str(rule_id)), {})
    return _rule(conn, rule_id)


@router.patch("/api/v1/safety/lasa-rules/{rule_id}")
def update_rule(rule_id: uuid.UUID, body: RuleUpdate, staff: Staff, conn: Conn) -> RuleView:
    staff.require_any(RULES)
    _rule(conn, rule_id)
    changes = body.model_dump(exclude_unset=True)
    _patch(
        conn,
        "lasa_high_alert_rules",
        rule_id,
        changes,
        ("instruction", "requires_double_check", "is_active"),
    )
    if changes:
        audit.record(
            conn,
            staff,
            "safety_rule.update",
            ("lasa_high_alert_rule", str(rule_id)),
            {"fields": sorted(changes)},
        )
    return _rule(conn, rule_id)


# ---------- zat aktif (KFA), interaksi per zat, dosis maksimum (B4, ADR-0041) ----------

KfaCode = Annotated[str, Field(pattern=r"^[0-9A-Za-z]{1,32}$")]
DoseUnit = Annotated[str, Field(min_length=1, max_length=16)]
Amount = Annotated[float, Field(gt=0, le=1_000_000)]


class IngredientView(BaseModel):
    code: str
    name: str
    max_per_dose: float | None
    max_per_day: float | None
    dose_unit: str | None
    item_count: int


class IngredientCreate(_SafetyIn):
    code: KfaCode
    name: str = Field(min_length=1, max_length=200)
    max_per_dose: Amount | None = None
    max_per_day: Amount | None = None
    dose_unit: DoseUnit | None = None


class IngredientUpdate(_SafetyIn):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    max_per_dose: Amount | None = None
    max_per_day: Amount | None = None
    dose_unit: DoseUnit | None = None


def _check_limits(v: dict) -> None:
    has_limit = v["max_per_dose"] is not None or v["max_per_day"] is not None
    if has_limit != (v["dose_unit"] is not None):
        raise ApiError(
            422, "INGREDIENT_UNIT_REQUIRED", "Satuan dosis wajib diisi bersama batas dosis."
        )
    if None not in (v["max_per_dose"], v["max_per_day"]) and v["max_per_dose"] > v["max_per_day"]:
        raise ApiError(
            422, "INGREDIENT_LIMIT_ORDER", "Batas per kali tidak boleh melebihi batas per hari."
        )


_G_SELECT = (
    "SELECT g.code, g.name, g.max_per_dose, g.max_per_day, g.dose_unit, "
    "(SELECT count(*) FROM item_ingredients ii WHERE ii.ingredient_code = g.code) AS item_count "
    "FROM active_ingredients g"
)


def _ingredient(conn: Connection, code: str) -> IngredientView:
    row = conn.execute(text(f"{_G_SELECT} WHERE g.code = :c"), {"c": code}).mappings().first()
    if row is None:
        raise ApiError(404, "INGREDIENT_NOT_FOUND", "Zat aktif tidak ditemukan.")
    return IngredientView(**dict(row))


@router.get("/api/v1/safety/ingredients")
def list_ingredients(staff: Staff, conn: Conn) -> list[IngredientView]:
    staff.require_any(*RULES_READ)
    rows = conn.execute(text(f"{_G_SELECT} ORDER BY g.name")).mappings()
    return [IngredientView(**dict(r)) for r in rows]


@router.post("/api/v1/safety/ingredients", status_code=status.HTTP_201_CREATED)
def create_ingredient(body: IngredientCreate, staff: Staff, conn: Conn) -> IngredientView:
    staff.require_any(RULES)
    values = body.model_dump()
    _check_limits(values)
    created = conn.execute(
        text(
            "INSERT INTO active_ingredients (code, name, max_per_dose, max_per_day, dose_unit, "
            "created_by) VALUES (:code, :name, :max_per_dose, :max_per_day, :dose_unit, :by) "
            "ON CONFLICT (code) DO NOTHING RETURNING code"
        ),
        {**values, "by": staff.user_id},
    ).scalar_one_or_none()
    if created is None:
        raise ApiError(409, "INGREDIENT_DUPLICATE", "Kode KFA zat aktif sudah terdaftar.")
    audit.record(conn, staff, "active_ingredient.create", ("active_ingredient", body.code), {})
    return _ingredient(conn, body.code)


@router.patch("/api/v1/safety/ingredients/{code}")
def update_ingredient(
    code: str, body: IngredientUpdate, staff: Staff, conn: Conn
) -> IngredientView:
    staff.require_any(RULES)
    current = _ingredient(conn, code)
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise ApiError(422, "SAFETY_FIELD_REQUIRED", "Nilai wajib diisi.")
    _check_limits({**current.model_dump(), **changes})
    if changes:
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        conn.execute(
            text(f"UPDATE active_ingredients SET {sets} WHERE code = :code"),  # noqa: S608 - kolom dari model tervalidasi
            {**changes, "code": code},
        )
        audit.record(
            conn,
            staff,
            "active_ingredient.update",
            ("active_ingredient", code),
            {"fields": sorted(changes)},
        )
    return _ingredient(conn, code)


class ItemIngredientIn(_SafetyIn):
    ingredient_code: KfaCode
    amount: Amount | None = None
    unit: DoseUnit | None = None

    @model_validator(mode="after")
    def strength_complete(self) -> "ItemIngredientIn":
        if (self.amount is None) != (self.unit is None):
            raise ValueError("kekuatan dan satuannya diisi bersama")
        return self


class ItemIngredientsPut(_SafetyIn):
    ingredients: list[ItemIngredientIn] = Field(max_length=10)

    @model_validator(mode="after")
    def distinct(self) -> "ItemIngredientsPut":
        codes = [i.ingredient_code for i in self.ingredients]
        if len(codes) != len(set(codes)):
            raise ValueError("zat aktif yang sama tidak boleh dua kali")
        return self


class ItemIngredientView(BaseModel):
    ingredient_code: str
    ingredient_name: str
    amount: float | None
    unit: str | None


def _item_ingredients(conn: Connection, item_id: uuid.UUID) -> list[ItemIngredientView]:
    rows = conn.execute(
        text(
            "SELECT ii.ingredient_code, g.name AS ingredient_name, ii.amount, ii.unit "
            "FROM item_ingredients ii JOIN active_ingredients g ON g.code = ii.ingredient_code "
            "WHERE ii.item_id = :i ORDER BY g.name"
        ),
        {"i": item_id},
    ).mappings()
    return [ItemIngredientView(**dict(r)) for r in rows]


@router.get("/api/v1/safety/items/{item_id}/ingredients")
def get_item_ingredients(item_id: uuid.UUID, staff: Staff, conn: Conn) -> list[ItemIngredientView]:
    staff.require_any(*RULES_READ)
    _drug(conn, item_id)
    return _item_ingredients(conn, item_id)


@router.put("/api/v1/safety/items/{item_id}/ingredients")
def set_item_ingredients(
    item_id: uuid.UUID, body: ItemIngredientsPut, staff: Staff, conn: Conn
) -> list[ItemIngredientView]:
    """Ganti seluruh daftar kandungan zat aktif item (daftar kosong = hapus pemetaan)."""
    staff.require_any(RULES)
    _drug(conn, item_id)
    codes = [i.ingredient_code for i in body.ingredients]
    known = set(
        conn.execute(
            text("SELECT code FROM active_ingredients WHERE code = ANY(:c)"), {"c": codes}
        ).scalars()
    )
    if known != set(codes):
        raise ApiError(422, "INGREDIENT_NOT_FOUND", "Ada zat aktif yang belum terdaftar.")
    conn.execute(text("DELETE FROM item_ingredients WHERE item_id = :i"), {"i": item_id})
    if body.ingredients:
        conn.execute(
            text(
                "INSERT INTO item_ingredients (item_id, ingredient_code, amount, unit) "
                "VALUES (:i, :c, :a, :u)"
            ),
            [
                {"i": item_id, "c": g.ingredient_code, "a": g.amount, "u": g.unit}
                for g in body.ingredients
            ],
        )
    audit.record(conn, staff, "item_ingredients.set", ("item", str(item_id)), {"count": len(codes)})
    return _item_ingredients(conn, item_id)


class IngredientInteractionView(BaseModel):
    id: uuid.UUID
    ingredient_a: str
    ingredient_a_name: str
    ingredient_b: str
    ingredient_b_name: str
    severity: str
    description: str
    recommendation: str | None
    is_active: bool
    created_at: datetime


class IngredientInteractionCreate(_SafetyIn):
    ingredient_a: KfaCode
    ingredient_b: KfaCode
    severity: InteractionSeverity
    description: str = Field(min_length=1, max_length=1000)
    recommendation: str | None = Field(default=None, max_length=500)


_GI_SELECT = (
    "SELECT d.id, d.ingredient_a, a.name AS ingredient_a_name, d.ingredient_b, "
    "b.name AS ingredient_b_name, d.severity, d.description, d.recommendation, d.is_active, "
    "d.created_at FROM ingredient_interactions d "
    "JOIN active_ingredients a ON a.code = d.ingredient_a "
    "JOIN active_ingredients b ON b.code = d.ingredient_b"
)


def _ingredient_interaction(conn: Connection, row_id: uuid.UUID) -> IngredientInteractionView:
    row = conn.execute(text(f"{_GI_SELECT} WHERE d.id = :id"), {"id": row_id}).mappings().first()
    if row is None:
        raise ApiError(404, "INTERACTION_NOT_FOUND", "Interaksi zat aktif tidak ditemukan.")
    return IngredientInteractionView(**dict(row))


@router.get("/api/v1/safety/ingredient-interactions")
def list_ingredient_interactions(
    staff: Staff,
    conn: Conn,
    ingredient_code: Annotated[str | None, Query(max_length=32)] = None,
) -> list[IngredientInteractionView]:
    staff.require_any(*RULES_READ)
    where = "" if ingredient_code is None else " WHERE :c IN (d.ingredient_a, d.ingredient_b)"
    rows = conn.execute(
        text(f"{_GI_SELECT}{where} ORDER BY d.is_active DESC, a.name, b.name"),  # noqa: S608 - konstan
        {"c": ingredient_code},
    ).mappings()
    return [IngredientInteractionView(**dict(r)) for r in rows]


@router.post("/api/v1/safety/ingredient-interactions", status_code=status.HTTP_201_CREATED)
def create_ingredient_interaction(
    body: IngredientInteractionCreate, staff: Staff, conn: Conn
) -> IngredientInteractionView:
    """Pasangan zat disimpan berurutan; berlaku untuk semua item yang mengandung zat tersebut."""
    staff.require_any(RULES)
    if body.ingredient_a == body.ingredient_b:
        raise ApiError(422, "INTERACTION_SAME_INGREDIENT", "Kedua zat aktif harus berbeda.")
    a, b = sorted((body.ingredient_a, body.ingredient_b))
    _ingredient(conn, a)
    _ingredient(conn, b)
    try:
        with conn.begin_nested():
            row_id = conn.execute(
                text(
                    "INSERT INTO ingredient_interactions (ingredient_a, ingredient_b, severity, "
                    "description, recommendation, created_by) "
                    "VALUES (:a, :b, :s, :d, :r, :by) RETURNING id"
                ),
                {
                    "a": a,
                    "b": b,
                    "s": body.severity,
                    "d": body.description,
                    "r": body.recommendation,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        if _constraint(exc) != "uq_ingredient_interactions_pair":
            raise
        raise ApiError(409, "INTERACTION_DUPLICATE", "Pasangan interaksi sudah ada.") from exc
    audit.record(
        conn, staff, "ingredient_interaction.create", ("ingredient_interaction", str(row_id)), {}
    )
    return _ingredient_interaction(conn, row_id)


@router.patch("/api/v1/safety/ingredient-interactions/{interaction_id}")
def update_ingredient_interaction(
    interaction_id: uuid.UUID, body: InteractionUpdate, staff: Staff, conn: Conn
) -> IngredientInteractionView:
    staff.require_any(RULES)
    _ingredient_interaction(conn, interaction_id)
    changes = body.model_dump(exclude_unset=True)
    _patch(
        conn,
        "ingredient_interactions",
        interaction_id,
        changes,
        ("severity", "description", "is_active"),
    )
    if changes:
        audit.record(
            conn,
            staff,
            "ingredient_interaction.update",
            ("ingredient_interaction", str(interaction_id)),
            {"fields": sorted(changes)},
        )
    return _ingredient_interaction(conn, interaction_id)


def _num(value: Decimal) -> str:
    return f"{value.normalize():f}"


def ingredient_findings(
    conn: Connection, item_ids: list[uuid.UUID], doses: dict[uuid.UUID, tuple[float, int]]
) -> tuple[list[dict], list[dict]]:
    """Interaksi per zat aktif + dosis maksimum (per kali, dan per hari dijumlah lintas item
    berzat sama). Data tidak lengkap masuk `unchecked` ("belum ada data"), bukan peringatan.

    `doses`: item → (satuan item per kali, kali per hari) dari resep terstruktur.
    """
    rows = conn.execute(
        text(
            "SELECT i.id, i.code, i.name, i.uom, ii.ingredient_code, g.name AS zat, ii.amount, "
            "ii.unit, g.max_per_dose, g.max_per_day, g.dose_unit FROM items_catalog i "
            "LEFT JOIN item_ingredients ii ON ii.item_id = i.id "
            "LEFT JOIN active_ingredients g ON g.code = ii.ingredient_code "
            "WHERE i.id = ANY(:ids) AND i.kind = 'obat' ORDER BY i.name, g.name"
        ),
        {"ids": item_ids},
    ).mappings()
    findings: list[dict] = []
    unchecked: list[dict] = []

    def ref(r: Row) -> dict:
        return {"item_id": r["id"], "code": r["code"], "name": r["name"]}

    daily: dict[str, list[tuple[Row, Decimal]]] = {}
    for r in rows:
        zat = r["zat"]
        if r["ingredient_code"] is None:
            detail = "Zat aktif belum dipetakan (belum ada data); interaksi per zat dan dosis "
            unchecked.append({**ref(r), "detail": detail + "maksimum tidak diperiksa."})
            continue
        if r["dose_unit"] is None:
            unchecked.append({**ref(r), "detail": f"Batas dosis maksimum {zat} belum ada data."})
            continue
        dose = doses.get(r["id"])
        if dose is None:
            detail = f"Dosis terstruktur tidak diisi; dosis maksimum {zat} tidak diperiksa."
            unchecked.append({**ref(r), "detail": detail})
            continue
        unit = r["dose_unit"]
        if r["amount"] is None or r["unit"].lower() != unit.lower():
            detail = f"Kekuatan {zat} per {r['uom']} dalam {unit} belum ada data."
            unchecked.append({**ref(r), "detail": detail})
            continue
        per_dose = r["amount"] * Decimal(str(dose[0]))
        if r["max_per_dose"] is not None and per_dose > r["max_per_dose"]:
            detail = (
                f"Dosis {zat} {_num(per_dose)} {unit} per kali melebihi batas "
                f"{_num(r['max_per_dose'])} {unit}."
            )
            findings.append({**ref(r), "kind": "max_dose", "detail": detail})
        daily.setdefault(r["ingredient_code"], []).append((r, per_dose * dose[1]))
    for parts in daily.values():
        first = parts[0][0]
        total = sum(v for _, v in parts)
        if first["max_per_day"] is None or total <= first["max_per_day"]:
            continue
        unit = first["dose_unit"]
        joint = " (gabungan item berzat sama)" if len(parts) > 1 else ""
        detail = (
            f"Dosis {first['zat']} {_num(total)} {unit}/hari{joint} melebihi batas "
            f"{_num(first['max_per_day'])} {unit}/hari."
        )
        findings += [{**ref(r), "kind": "max_dose", "detail": detail} for r, _ in parts]
    rows = conn.execute(
        text(
            "SELECT x.id, x.code, x.name, y.name AS other, gx.name AS zat, gy.name AS other_zat, "
            "d.severity, d.description, d.recommendation FROM ingredient_interactions d "
            "JOIN item_ingredients xi ON xi.ingredient_code IN (d.ingredient_a, d.ingredient_b) "
            "JOIN item_ingredients yi ON yi.ingredient_code IN (d.ingredient_a, d.ingredient_b) "
            "AND yi.ingredient_code <> xi.ingredient_code AND yi.item_id <> xi.item_id "
            "JOIN items_catalog x ON x.id = xi.item_id JOIN items_catalog y ON y.id = yi.item_id "
            "JOIN active_ingredients gx ON gx.code = xi.ingredient_code "
            "JOIN active_ingredients gy ON gy.code = yi.ingredient_code "
            "WHERE d.is_active AND xi.item_id = ANY(:ids) AND yi.item_id = ANY(:ids) "
            "ORDER BY x.name, y.name"
        ),
        {"ids": item_ids},
    ).mappings()
    findings += [
        {
            **ref(r),
            "kind": "interaction",
            "detail": f"Interaksi zat {r['severity']}: {r['zat']} dengan {r['other_zat']} "
            f"({r['other']}): {r['description']}"
            + (f" Saran: {r['recommendation']}" if r["recommendation"] else ""),
        }
        for r in rows
    ]
    return findings, unchecked


# ---------- Clinical Safety Check (dipakai e-resep) ----------


def clinical_findings(
    conn: Connection, item_ids: list[uuid.UUID], patient_id: uuid.UUID | None
) -> tuple[list[dict], dict[tuple[uuid.UUID, str], str]]:
    """Temuan alergi/interaksi + instruksi aturan LASA/high-alert per (item, jenis).

    Alergi cocok bila item sama, nama generik item alergi sama, atau teks alergen sama dengan
    nama/generik item resep (tanpa beda huruf besar-kecil).
    """
    findings: list[dict] = []
    if patient_id is not None:
        rows = conn.execute(
            text(
                "SELECT DISTINCT i.id, i.code, i.name, a.allergen, a.severity "
                "FROM items_catalog i JOIN patient_allergies a ON a.patient_id = :p "
                "AND a.status = 'active' AND a.allergen_kind = 'obat' "
                "LEFT JOIN items_catalog ai ON ai.id = a.item_id "
                "WHERE i.id = ANY(:ids) AND (a.item_id = i.id "
                "OR lower(ai.generic_name) = lower(i.generic_name) "
                "OR lower(a.allergen) IN (lower(i.name), lower(i.generic_name))) "
                "ORDER BY i.name"
            ),
            {"p": patient_id, "ids": item_ids},
        ).mappings()
        findings += [
            {
                "item_id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "kind": "allergy",
                "detail": f"Alergi {r['allergen']} ({r['severity']})",
            }
            for r in rows
        ]
    rows = conn.execute(
        text(
            "SELECT x.id, x.code, x.name, y.name AS other, d.severity, d.description, "
            "d.recommendation FROM drug_interactions d "
            "JOIN items_catalog x ON x.id IN (d.item_a_id, d.item_b_id) "
            "JOIN items_catalog y ON y.id IN (d.item_a_id, d.item_b_id) AND y.id <> x.id "
            "WHERE d.is_active AND d.item_a_id = ANY(:ids) AND d.item_b_id = ANY(:ids) "
            "ORDER BY x.name, y.name"
        ),
        {"ids": item_ids},
    ).mappings()
    findings += [
        {
            "item_id": r["id"],
            "code": r["code"],
            "name": r["name"],
            "kind": "interaction",
            "detail": f"Interaksi {r['severity']} dengan {r['other']}: {r['description']}"
            + (f" Saran: {r['recommendation']}" if r["recommendation"] else ""),
        }
        for r in rows
    ]
    details: dict[tuple[uuid.UUID, str], list[str]] = {}
    for r in conn.execute(
        text(
            "SELECT r.item_id, r.rule_kind, r.instruction, r.paired_item_id, p.name AS paired "
            "FROM lasa_high_alert_rules r LEFT JOIN items_catalog p ON p.id = r.paired_item_id "
            "WHERE r.is_active AND (r.item_id = ANY(:ids) OR r.paired_item_id = ANY(:ids)) "
            "ORDER BY r.created_at"
        ),
        {"ids": item_ids},
    ).mappings():
        note = r["instruction"] + (f" (mirip {r['paired']})" if r["paired"] else "")
        details.setdefault((r["item_id"], r["rule_kind"]), []).append(note)
        if r["paired_item_id"] is not None:
            details.setdefault((r["paired_item_id"], r["rule_kind"]), []).append(r["instruction"])
    return findings, {k: "; ".join(v) for k, v in details.items()}


# ---------- insiden keselamatan pasien ----------


class IncidentView(BaseModel):
    id: uuid.UUID
    incident_type: str
    occurred_at: datetime
    location: str
    patient_id: uuid.UUID | None
    patient_name: str | None
    mrn: str | None
    encounter_id: uuid.UUID | None
    description: str
    immediate_action: str | None
    grading: str | None
    status: str
    reported_by_name: str
    reported_at: datetime
    handled_by_name: str | None
    resolution: str | None
    closed_at: datetime | None
    report_deadline: datetime
    reported_late: bool
    rca_root_cause: str | None
    rca_action_plan: str | None
    rca_by_name: str | None
    rca_at: datetime | None


class IncidentCreate(_SafetyIn):
    incident_type: IncidentType
    occurred_at: datetime
    location: str = Field(min_length=1, max_length=200)
    patient_id: uuid.UUID | None = None
    encounter_id: uuid.UUID | None = None
    description: str = Field(min_length=1, max_length=2000)
    immediate_action: str | None = Field(default=None, max_length=1000)


class IncidentInvestigate(_SafetyIn):
    grading: Grading


class IncidentClose(_SafetyIn):
    resolution: str = Field(min_length=1, max_length=2000)


class IncidentRca(_SafetyIn):
    root_cause: str = Field(min_length=1, max_length=2000)
    action_plan: str = Field(min_length=1, max_length=2000)


# PMK 11/2017: insiden dilaporkan paling lambat 2×24 jam sejak kejadian.
_DEADLINE = "s.occurred_at + interval '48 hours'"


_S_SELECT = (
    "SELECT s.id, s.incident_type, s.occurred_at, s.location, s.patient_id, "  # noqa: S608 - konstan
    "pt.full_name AS patient_name, pt.mrn, s.encounter_id, s.description, s.immediate_action, "
    "s.grading, s.status, r.full_name AS reported_by_name, s.reported_at, "
    "h.full_name AS handled_by_name, s.resolution, s.closed_at, "
    f"{_DEADLINE} AS report_deadline, s.reported_at > {_DEADLINE} AS reported_late, "
    "s.rca_root_cause, s.rca_action_plan, c.full_name AS rca_by_name, s.rca_at "
    "FROM safety_incidents s LEFT JOIN patients pt ON pt.id = s.patient_id "
    "JOIN staff_users r ON r.id = s.reported_by LEFT JOIN staff_users h ON h.id = s.handled_by "
    "LEFT JOIN staff_users c ON c.id = s.rca_by"
)


def _incident(conn: Connection, incident_id: uuid.UUID) -> IncidentView:
    row = (
        conn.execute(text(f"{_S_SELECT} WHERE s.id = :id"), {"id": incident_id}).mappings().first()
    )
    if row is None:
        raise ApiError(404, "INCIDENT_NOT_FOUND", "Laporan insiden tidak ditemukan.")
    return IncidentView(**dict(row))


@router.get("/api/v1/safety/incidents")
def list_incidents(
    staff: Staff,
    conn: Conn,
    status_filter: Annotated[IncidentStatus | None, Query(alias="status")] = None,
) -> list[IncidentView]:
    """Pengelola insiden melihat semua; staf lain hanya laporannya sendiri."""
    clauses, params = [], {"me": staff.user_id, "st": status_filter}
    if INCIDENT not in staff.permissions:
        clauses.append("s.reported_by = :me")
    if status_filter is not None:
        clauses.append("s.status = :st")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        text(f"{_S_SELECT}{where} ORDER BY s.reported_at DESC LIMIT 200"),  # noqa: S608 - konstan
        params,
    ).mappings()
    return [IncidentView(**dict(r)) for r in rows]


@router.post("/api/v1/safety/incidents", status_code=status.HTTP_201_CREATED)
def report_incident(body: IncidentCreate, staff: Staff, conn: Conn) -> IncidentView:
    """Semua staf boleh melapor. Sentinel otomatis grading merah; bila kunjungan diisi, pasien
    diambil dari kunjungan."""
    if body.occurred_at.tzinfo is None:
        raise ApiError(422, "INCIDENT_TZ_REQUIRED", "Waktu kejadian wajib menyertakan zona waktu.")
    if body.occurred_at > datetime.now(UTC):
        raise ApiError(422, "INCIDENT_IN_FUTURE", "Waktu kejadian tidak boleh di masa depan.")
    patient_id = body.patient_id
    if body.encounter_id is not None:
        enc = conn.execute(
            text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": body.encounter_id}
        ).scalar_one_or_none()
        if enc is None:
            raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
        if patient_id is not None and patient_id != enc:
            raise ApiError(
                422, "INCIDENT_PATIENT_MISMATCH", "Pasien tidak sesuai dengan kunjungan."
            )
        patient_id = enc
    elif patient_id is not None:
        _require_patient(conn, patient_id)
    incident_id = conn.execute(
        text(
            "INSERT INTO safety_incidents (incident_type, occurred_at, location, patient_id, "
            "encounter_id, description, immediate_action, grading, reported_by) "
            "VALUES (:t, :o, :l, :p, :e, :d, :a, :g, :by) RETURNING id"
        ),
        {
            "t": body.incident_type,
            "o": body.occurred_at,
            "l": body.location,
            "p": patient_id,
            "e": body.encounter_id,
            "d": body.description,
            "a": body.immediate_action,
            "g": "merah" if body.incident_type == "sentinel" else None,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(
        conn,
        staff,
        "incident.report",
        ("safety_incident", str(incident_id)),
        {"type": body.incident_type},
    )
    return _incident(conn, incident_id)


def _locked(conn: Connection, incident_id: uuid.UUID) -> Row:
    row = conn.execute(
        text(
            "SELECT status, incident_type, grading, rca_at FROM safety_incidents "
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": incident_id},
    ).first()
    if row is None:
        raise ApiError(404, "INCIDENT_NOT_FOUND", "Laporan insiden tidak ditemukan.")
    return row


@router.post("/api/v1/safety/incidents/{incident_id}/investigate")
def investigate_incident(
    incident_id: uuid.UUID, body: IncidentInvestigate, staff: Staff, conn: Conn
) -> IncidentView:
    """Mulai investigasi dengan grading risiko; grading boleh diubah selama investigasi."""
    staff.require_any(INCIDENT)
    row = _locked(conn, incident_id)
    if row.status == "closed":
        raise ApiError(409, "INCIDENT_CLOSED", "Insiden sudah ditutup.")
    if row.incident_type == "sentinel" and body.grading != "merah":
        raise ApiError(422, "INCIDENT_SENTINEL_RED", "Kejadian sentinel selalu grading merah.")
    conn.execute(
        text(
            "UPDATE safety_incidents SET status = 'investigating', grading = :g, "
            "handled_by = :by WHERE id = :id"
        ),
        {"g": body.grading, "by": staff.user_id, "id": incident_id},
    )
    audit.record(
        conn,
        staff,
        "incident.investigate",
        ("safety_incident", str(incident_id)),
        {"grading": body.grading},
    )
    return _incident(conn, incident_id)


@router.post("/api/v1/safety/incidents/{incident_id}/close")
def close_incident(
    incident_id: uuid.UUID, body: IncidentClose, staff: Staff, conn: Conn
) -> IncidentView:
    staff.require_any(INCIDENT)
    row = _locked(conn, incident_id)
    if row.status != "investigating":
        raise ApiError(409, "INCIDENT_NOT_INVESTIGATING", "Insiden harus diinvestigasi dulu.")
    if row.grading == "merah" and row.rca_at is None:
        raise ApiError(409, "INCIDENT_RCA_REQUIRED", "Grading merah wajib RCA sebelum ditutup.")
    conn.execute(
        text(
            "UPDATE safety_incidents SET status = 'closed', resolution = :r, handled_by = :by, "
            "closed_at = now() WHERE id = :id"
        ),
        {"r": body.resolution, "by": staff.user_id, "id": incident_id},
    )
    audit.record(conn, staff, "incident.close", ("safety_incident", str(incident_id)), {})
    return _incident(conn, incident_id)


@router.put("/api/v1/safety/incidents/{incident_id}/rca")
def record_rca(incident_id: uuid.UUID, body: IncidentRca, staff: Staff, conn: Conn) -> IncidentView:
    """Formulir RCA (akar masalah + rencana tindak lanjut) untuk grading merah selama
    investigasi; boleh diperbarui sampai insiden ditutup."""
    staff.require_any(INCIDENT)
    row = _locked(conn, incident_id)
    if row.status != "investigating":
        raise ApiError(409, "INCIDENT_NOT_INVESTIGATING", "Insiden harus diinvestigasi dulu.")
    if row.grading != "merah":
        raise ApiError(422, "INCIDENT_RCA_RED_ONLY", "RCA hanya untuk insiden grading merah.")
    conn.execute(
        text(
            "UPDATE safety_incidents SET rca_root_cause = :rc, rca_action_plan = :ap, "
            "rca_by = :by, rca_at = now() WHERE id = :id"
        ),
        {"rc": body.root_cause, "ap": body.action_plan, "by": staff.user_id, "id": incident_id},
    )
    # Zero-PHI: isi RCA tidak diaudit.
    audit.record(conn, staff, "incident.rca", ("safety_incident", str(incident_id)), {})
    return _incident(conn, incident_id)
