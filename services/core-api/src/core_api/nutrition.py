"""Domain 08 Gizi (ADR-0021): skrining gizi, order diet rawat inap, menu & distribusi makan.

Skrining append-only (koreksi = baris baru `supersedes_id`); risiko dihitung server, bukan klien.
Asesmen gizi lengkap memakai dossier `asesmen_gizi`. Audit hanya id; jenis diet, skor,
catatan, dan asupan tidak diaudit (bisa mengungkap diagnosis).
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.clinical_notes import encounter_status
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.hr import SettingsDep, staff_today
from core_api.patients import READ, Conn

SCREEN = "nutrition.screening.write"
DIET = "nutrition.diet_order.write"
MEAL = "nutrition.meal.distribute"
NUTRITION_READ = (READ, SCREEN, DIET, MEAL)
CLOCK_SKEW = timedelta(minutes=5)
LATE_ENTRY_DAYS = 1
ACTIVE_ENCOUNTER = ("arrived", "in-progress")

router = APIRouter(tags=["nutrition"])

ScreenMethod = Literal["mst", "nrs_2002", "strong_kids"]
DietCode = Literal[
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
]
Texture = Literal["biasa", "lunak", "saring", "cair"]
MealTime = Literal["pagi", "selingan_pagi", "siang", "selingan_sore", "malam"]
SkipReason = Literal["puasa", "pemeriksaan", "pasien_tidak_ada", "menolak", "lainnya"]
Intake = Literal["habis", "sebagian", "sedikit", "tidak_dimakan"]
MAX_SCORE = {"mst": 5, "nrs_2002": 7, "strong_kids": 5}


def _now() -> datetime:
    return datetime.now(UTC)


def screening_risk(method: str, score: int) -> str:
    """MST ≥2 & NRS-2002 ≥3 berisiko; STRONGkids 0 rendah, 1–3 sedang, 4–5 tinggi."""
    if method == "mst":
        return "tinggi" if score >= 2 else "rendah"
    if method == "nrs_2002":
        return "tinggi" if score >= 3 else "rendah"
    return "rendah" if score == 0 else ("sedang" if score <= 3 else "tinggi")


def _bmi(weight: Decimal | None, height: Decimal | None) -> Decimal | None:
    if weight is None or height is None:
        return None
    meters = height / 100
    return (weight / (meters * meters)).quantize(Decimal("0.1"), ROUND_HALF_UP)


def _encounter(conn: Connection, encounter_id: uuid.UUID, inpatient: bool) -> uuid.UUID:
    if encounter_status(conn, encounter_id) not in ACTIVE_ENCOUNTER:
        raise ApiError(409, "ENCOUNTER_NOT_ACTIVE", "Kunjungan sudah selesai atau dibatalkan.")
    enc = conn.execute(
        text("SELECT patient_id, encounter_class FROM encounters WHERE id = :id"),
        {"id": encounter_id},
    ).one()
    if inpatient and enc.encounter_class != "IMP":
        raise ApiError(
            409, "ENCOUNTER_NOT_INPATIENT", "Order diet hanya untuk kunjungan rawat inap."
        )
    return enc.patient_id


# ---------- skrining ----------


class NutritionScreeningCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    encounter_id: uuid.UUID
    method: ScreenMethod
    score: int = Field(ge=0, le=7)
    weight_kg: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=400, decimal_places=2)
    height_cm: Decimal | None = Field(default=None, ge=20, le=250, decimal_places=1)
    assessed_at: AwareDatetime | None = None
    supersedes_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def score_in_method(self) -> "NutritionScreeningCreate":
        if self.score > MAX_SCORE[self.method]:
            raise ValueError(f"Skor {self.method} maksimal {MAX_SCORE[self.method]}.")
        return self


class NutritionScreeningView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    supersedes_id: uuid.UUID | None
    method: str
    score: int
    risk: str
    weight_kg: Decimal | None
    height_cm: Decimal | None
    bmi: Decimal | None
    needs_full_assessment: bool
    assessed_at: datetime
    assessed_by_name: str


_SCREEN_SELECT = (
    "SELECT s.id, s.encounter_id, s.supersedes_id, s.method, s.score, s.risk, s.weight_kg, "
    "s.height_cm, s.assessed_at, u.full_name AS assessed_by_name "
    "FROM nutrition_assessments s JOIN staff_users u ON u.id = s.assessed_by "
    "WHERE NOT EXISTS (SELECT 1 FROM nutrition_assessments x WHERE x.supersedes_id = s.id)"
)


def _screen_view(row: object) -> NutritionScreeningView:
    data = dict(row)  # type: ignore[call-overload]
    return NutritionScreeningView(
        **data,
        bmi=_bmi(data["weight_kg"], data["height_cm"]),
        needs_full_assessment=data["risk"] != "rendah",
    )


@router.post("/api/v1/nutrition/screenings", status_code=status.HTTP_201_CREATED)
def create_screening(
    body: NutritionScreeningCreate, staff: Staff, conn: Conn
) -> NutritionScreeningView:
    """Skrining gizi; risiko dihitung server. Koreksi lewat `supersedes_id`."""
    staff.require_any(SCREEN)
    patient_id = _encounter(conn, body.encounter_id, inpatient=False)
    at = body.assessed_at or _now()
    if at > _now() + CLOCK_SKEW:
        raise ApiError(422, "TIME_IN_FUTURE", "Waktu tidak boleh di masa depan.")
    if body.supersedes_id is not None:
        old = conn.execute(
            text("SELECT encounter_id FROM nutrition_assessments WHERE id = :id"),
            {"id": body.supersedes_id},
        ).one_or_none()
        if old is None or old.encounter_id != body.encounter_id:
            raise ApiError(404, "SCREENING_NOT_FOUND", "Skrining yang dikoreksi tidak ditemukan.")
    try:
        with conn.begin_nested():
            new_id = conn.execute(
                text(
                    "INSERT INTO nutrition_assessments (encounter_id, patient_id, supersedes_id, "
                    "method, score, risk, weight_kg, height_cm, assessed_at, assessed_by) "
                    "VALUES (:e, :p, :sup, :m, :s, :r, :w, :h, :at, :by) RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "p": patient_id,
                    "sup": body.supersedes_id,
                    "m": body.method,
                    "s": body.score,
                    "r": screening_risk(body.method, body.score),
                    "w": body.weight_kg,
                    "h": body.height_cm,
                    "at": at,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "SCREENING_ALREADY_CORRECTED", "Skrining ini sudah dikoreksi.") from exc
    audit.record(
        conn,
        staff,
        "nutrition.screen",
        ("nutrition_assessment", str(new_id)),
        {"correction": body.supersedes_id is not None},
    )
    row = conn.execute(text(f"{_SCREEN_SELECT} AND s.id = :id"), {"id": new_id}).mappings().one()
    return _screen_view(row)


# ---------- order diet ----------


class DietOrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    encounter_id: uuid.UUID
    diet_code: DietCode
    texture: Texture = "biasa"
    energy_kcal: int | None = Field(default=None, ge=0, le=6000)
    protein_g: int | None = Field(default=None, ge=0, le=400)
    notes: str | None = Field(default=None, max_length=500)


class DietOrderView(BaseModel):
    id: uuid.UUID
    encounter_id: uuid.UUID
    diet_code: str
    texture: str
    energy_kcal: int | None
    protein_g: int | None
    notes: str | None
    status: str
    ordered_at: datetime
    ordered_by_name: str
    stopped_at: datetime | None


_ORDER_SELECT = (
    "SELECT o.id, o.encounter_id, o.diet_code, o.texture, o.energy_kcal, o.protein_g, o.notes, "
    "o.status, o.ordered_at, u.full_name AS ordered_by_name, o.stopped_at "
    "FROM diet_orders o JOIN staff_users u ON u.id = o.ordered_by"
)


def _load_order(conn: Connection, order_id: uuid.UUID) -> DietOrderView:
    row = (
        conn.execute(text(f"{_ORDER_SELECT} WHERE o.id = :id"), {"id": order_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "DIET_ORDER_NOT_FOUND", "Order diet tidak ditemukan.")
    return DietOrderView(**dict(row))


@router.post("/api/v1/nutrition/diet-orders", status_code=status.HTTP_201_CREATED)
def create_diet_order(body: DietOrderCreate, staff: Staff, conn: Conn) -> DietOrderView:
    """Order diet rawat inap; order aktif sebelumnya otomatis dihentikan (ganti diet)."""
    staff.require_any(DIET)
    patient_id = _encounter(conn, body.encounter_id, inpatient=True)
    now = _now()
    try:
        with conn.begin_nested():
            conn.execute(
                text(
                    "UPDATE diet_orders SET status = 'stopped', stopped_at = :at, stopped_by = :by "
                    "WHERE encounter_id = :e AND status = 'active'"
                ),
                {"at": now, "by": staff.user_id, "e": body.encounter_id},
            )
            order_id = conn.execute(
                text(
                    "INSERT INTO diet_orders (encounter_id, patient_id, diet_code, texture, "
                    "energy_kcal, protein_g, notes, ordered_at, ordered_by) "
                    "VALUES (:e, :p, :d, :t, :k, :pr, :n, :at, :by) RETURNING id"
                ),
                {
                    "e": body.encounter_id,
                    "p": patient_id,
                    "d": body.diet_code,
                    "t": body.texture,
                    "k": body.energy_kcal,
                    "pr": body.protein_g,
                    "n": body.notes or None,
                    "at": now,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(409, "DIET_ORDER_CONFLICT", "Order diet baru saja diubah.") from exc
    audit.record(conn, staff, "nutrition.diet_order", ("diet_order", str(order_id)), {})
    return _load_order(conn, order_id)


@router.post("/api/v1/nutrition/diet-orders/{order_id}/stop")
def stop_diet_order(order_id: uuid.UUID, staff: Staff, conn: Conn) -> DietOrderView:
    staff.require_any(DIET)
    row = conn.execute(
        text("SELECT status FROM diet_orders WHERE id = :id FOR UPDATE"), {"id": order_id}
    ).one_or_none()
    if row is None:
        raise ApiError(404, "DIET_ORDER_NOT_FOUND", "Order diet tidak ditemukan.")
    if row.status != "active":
        raise ApiError(409, "DIET_ORDER_NOT_ACTIVE", "Order diet sudah dihentikan.")
    conn.execute(
        text(
            "UPDATE diet_orders SET status = 'stopped', stopped_at = :at, stopped_by = :by "
            "WHERE id = :id"
        ),
        {"at": _now(), "by": staff.user_id, "id": order_id},
    )
    audit.record(conn, staff, "nutrition.diet_stop", ("diet_order", str(order_id)), {})
    return _load_order(conn, order_id)


class EncounterNutrition(BaseModel):
    screenings: list[NutritionScreeningView]
    diet_orders: list[DietOrderView]


@router.get("/api/v1/encounters/{encounter_id}/nutrition")
def encounter_nutrition(encounter_id: uuid.UUID, staff: Staff, conn: Conn) -> EncounterNutrition:
    """Skrining terkini (terbaru dulu) dan riwayat order diet satu kunjungan."""
    staff.require_any(*NUTRITION_READ)
    encounter_status(conn, encounter_id)
    p = {"e": encounter_id}
    screens = conn.execute(
        text(f"{_SCREEN_SELECT} AND s.encounter_id = :e ORDER BY s.assessed_at DESC"), p
    ).mappings()
    orders = conn.execute(
        text(f"{_ORDER_SELECT} WHERE o.encounter_id = :e ORDER BY o.ordered_at DESC"), p
    ).mappings()
    return EncounterNutrition(
        screenings=[_screen_view(r) for r in screens],
        diet_orders=[DietOrderView(**dict(r)) for r in orders],
    )


# ---------- menu harian & distribusi ----------

# Order yang berlaku pada tanggal :d (zona faskes); bila diet diganti di hari itu, order terbaru.
_PLAN_ORDERS = (
    "SELECT DISTINCT ON (o.encounter_id) o.* FROM diet_orders o "
    "JOIN encounters e ON e.id = o.encounter_id "
    "WHERE e.status <> 'cancelled' "
    "AND (o.ordered_at AT TIME ZONE :tz)::date <= :d "
    "AND (o.stopped_at IS NULL OR (o.stopped_at AT TIME ZONE :tz)::date >= :d) "
    "AND (e.ended_at IS NULL OR (e.ended_at AT TIME ZONE :tz)::date >= :d) "
    "ORDER BY o.encounter_id, o.ordered_at DESC"
)


class MealPlanRow(BaseModel):
    diet_order_id: uuid.UUID
    encounter_id: uuid.UUID
    patient_name: str
    mrn: str
    diet_code: str
    texture: str
    energy_kcal: int | None
    protein_g: int | None
    notes: str | None
    risk: str | None
    distribution_id: uuid.UUID | None
    outcome: str | None
    skip_reason: str | None
    intake: str | None


class MealPortion(BaseModel):
    diet_code: str
    texture: str
    portions: int


class MealPlan(BaseModel):
    service_date: date
    meal_time: str
    rows: list[MealPlanRow]
    portions: list[MealPortion]


@router.get("/api/v1/nutrition/meal-plan")
def meal_plan(
    staff: Staff,
    conn: Conn,
    settings: SettingsDep,
    meal_time: MealTime,
    service_date: Annotated[date | None, Query()] = None,
) -> MealPlan:
    """Menu diet harian rawat inap per waktu makan + rekap porsi dapur (tanpa diet puasa)."""
    staff.require_any(*NUTRITION_READ)
    d = service_date or staff_today(conn, staff, settings)
    rows = conn.execute(
        text(
            f"WITH plan AS ({_PLAN_ORDERS}) "  # noqa: S608 - konstan
            "SELECT o.id AS diet_order_id, o.encounter_id, pt.full_name AS patient_name, pt.mrn, "
            "o.diet_code, o.texture, o.energy_kcal, o.protein_g, o.notes, "
            "(SELECT s.risk FROM nutrition_assessments s WHERE s.encounter_id = o.encounter_id "
            "AND NOT EXISTS (SELECT 1 FROM nutrition_assessments x WHERE x.supersedes_id = s.id) "
            "ORDER BY s.assessed_at DESC LIMIT 1) AS risk, "
            "m.id AS distribution_id, m.outcome, m.skip_reason, m.intake "
            "FROM plan o JOIN patients pt ON pt.id = o.patient_id "
            "LEFT JOIN meal_distributions m ON m.encounter_id = o.encounter_id "
            "AND m.service_date = :d AND m.meal_time = :mt "
            "ORDER BY pt.full_name"
        ),
        {"tz": settings.facility_timezone, "d": d, "mt": meal_time},
    ).mappings()
    plan = [MealPlanRow(**dict(r)) for r in rows]
    counts: dict[tuple[str, str], int] = {}
    for r in plan:
        if r.diet_code != "puasa":
            counts[(r.diet_code, r.texture)] = counts.get((r.diet_code, r.texture), 0) + 1
    return MealPlan(
        service_date=d,
        meal_time=meal_time,
        rows=plan,
        portions=[
            MealPortion(diet_code=k[0], texture=k[1], portions=n) for k, n in sorted(counts.items())
        ],
    )


class MealDistributionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet_order_id: uuid.UUID
    service_date: date
    meal_time: MealTime
    outcome: Literal["diantar", "tidak_diantar"]
    skip_reason: SkipReason | None = None

    @model_validator(mode="after")
    def reason_rule(self) -> "MealDistributionCreate":
        if (self.outcome == "tidak_diantar") != (self.skip_reason is not None):
            raise ValueError("Alasan wajib diisi hanya bila makanan tidak diantar.")
        return self


class MealDistributionView(BaseModel):
    id: uuid.UUID
    diet_order_id: uuid.UUID
    encounter_id: uuid.UUID
    service_date: date
    meal_time: str
    outcome: str
    skip_reason: str | None
    distributed_at: datetime
    intake: str | None


_MEAL_SELECT = (
    "SELECT id, diet_order_id, encounter_id, service_date, meal_time, outcome, skip_reason, "
    "distributed_at, intake FROM meal_distributions WHERE id = :id"
)


@router.post("/api/v1/nutrition/meal-distributions", status_code=status.HTTP_201_CREATED)
def distribute_meal(
    body: MealDistributionCreate, staff: Staff, conn: Conn, settings: SettingsDep
) -> MealDistributionView:
    """Catat distribusi satu waktu makan; hanya hari ini atau terlambat 1 hari."""
    staff.require_any(MEAL)
    today = staff_today(conn, staff, settings)
    if body.service_date > today:
        raise ApiError(422, "DATE_IN_FUTURE", "Tanggal distribusi tidak boleh di masa depan.")
    if body.service_date < today - timedelta(days=LATE_ENTRY_DAYS):
        raise ApiError(422, "DATE_TOO_OLD", "Distribusi hanya bisa dicatat maksimal H-1.")
    order = conn.execute(
        text(f"SELECT p.id, p.encounter_id, p.diet_code FROM ({_PLAN_ORDERS}) p WHERE p.id = :id"),  # noqa: S608 - konstan
        {"tz": settings.facility_timezone, "d": body.service_date, "id": body.diet_order_id},
    ).one_or_none()
    if order is None:
        raise ApiError(
            409, "DIET_ORDER_NOT_IN_PLAN", "Order diet tidak berlaku pada tanggal tersebut."
        )
    if order.diet_code == "puasa" and body.outcome == "diantar":
        raise ApiError(409, "DIET_PUASA", "Pasien sedang puasa; makanan tidak boleh diantar.")
    try:
        with conn.begin_nested():
            meal_id = conn.execute(
                text(
                    "INSERT INTO meal_distributions (diet_order_id, encounter_id, service_date, "
                    "meal_time, outcome, skip_reason, distributed_at, distributed_by) "
                    "VALUES (:o, :e, :d, :mt, :out, :r, :at, :by) RETURNING id"
                ),
                {
                    "o": order.id,
                    "e": order.encounter_id,
                    "d": body.service_date,
                    "mt": body.meal_time,
                    "out": body.outcome,
                    "r": body.skip_reason,
                    "at": _now(),
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        raise ApiError(
            409, "MEAL_ALREADY_RECORDED", "Distribusi waktu makan ini sudah dicatat."
        ) from exc
    audit.record(conn, staff, "nutrition.meal", ("meal_distribution", str(meal_id)), {})
    return MealDistributionView(
        **dict(conn.execute(text(_MEAL_SELECT), {"id": meal_id}).mappings().one())
    )


class MealIntakeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intake: Intake


@router.post("/api/v1/nutrition/meal-distributions/{meal_id}/intake")
def record_intake(
    meal_id: uuid.UUID, body: MealIntakeRecord, staff: Staff, conn: Conn
) -> MealDistributionView:
    """Catat sisa/asupan makan sekali per distribusi yang diantar."""
    staff.require_any(MEAL)
    row = conn.execute(
        text("SELECT outcome, intake FROM meal_distributions WHERE id = :id FOR UPDATE"),
        {"id": meal_id},
    ).one_or_none()
    if row is None:
        raise ApiError(404, "MEAL_NOT_FOUND", "Distribusi makan tidak ditemukan.")
    if row.outcome != "diantar":
        raise ApiError(409, "MEAL_NOT_DELIVERED", "Makanan tidak diantar; asupan tidak dicatat.")
    if row.intake is not None:
        raise ApiError(409, "INTAKE_ALREADY_RECORDED", "Asupan sudah dicatat.")
    conn.execute(
        text(
            "UPDATE meal_distributions SET intake = :i, intake_recorded_at = :at, "
            "intake_recorded_by = :by WHERE id = :id"
        ),
        {"i": body.intake, "at": _now(), "by": staff.user_id, "id": meal_id},
    )
    audit.record(conn, staff, "nutrition.intake", ("meal_distribution", str(meal_id)), {})
    return MealDistributionView(
        **dict(conn.execute(text(_MEAL_SELECT), {"id": meal_id}).mappings().one())
    )
