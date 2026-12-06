"""Endpoint pasien (domain 02, ADR-0012/0013). Hanya lewat gateway security-edge.

Setiap akses data pasien dicatat di audit trail. NIK tidak pernah dikembalikan utuh.
"""

import uuid
from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from core_api import audit
from core_api.config import Settings, get_settings
from core_api.db import get_engine
from core_api.edge_auth import Staff
from core_api.errors import ApiError, unconfigured
from core_api.phi import InvalidNik, NikCipher, PhiKeyError, normalize_nik

REGISTER = "patient.register"
READ = "patient.read"

router = APIRouter(prefix="/api/v1/patients", tags=["patients"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_conn(settings: SettingsDep) -> Iterator[Connection]:
    if not settings.database_url:
        raise unconfigured("DATABASE_URL")
    with get_engine(settings.database_url).begin() as conn:
        yield conn


def get_cipher(settings: SettingsDep) -> NikCipher:
    try:
        return NikCipher.from_settings(settings)
    except PhiKeyError:
        raise unconfigured("Kunci PHI") from None


Conn = Annotated[Connection, Depends(get_conn)]
Cipher = Annotated[NikCipher, Depends(get_cipher)]

Phone = Annotated[str, Field(pattern=r"^\+?[0-9]{8,15}$")]


class PatientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str = Field(min_length=1, max_length=200)
    birth_date: date
    sex: Literal["male", "female", "other", "unknown"]
    nik: str | None = None
    phone: Phone | None = None
    address_line: str | None = Field(default=None, max_length=500)
    region_code: str | None = Field(default=None, max_length=13)


class PatientSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    mrn: str | None = Field(default=None, pattern=r"^[0-9]{8}$")
    nik: str | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> "PatientSearch":
        if (self.mrn is None) == (self.nik is None):
            raise ValueError("isi tepat satu: mrn atau nik")
        return self


class PatientView(BaseModel):
    id: uuid.UUID
    mrn: str
    full_name: str
    birth_date: date
    sex: str
    nik_masked: str | None
    phone: str | None
    address_line: str | None
    region_code: str | None
    is_active: bool
    created_at: datetime


_COLUMNS = (
    "id, mrn, full_name, birth_date, sex, nik_ciphertext, phone, address_line, "
    "region_code, is_active, created_at"
)


_INSERT = (
    "INSERT INTO patients (full_name, birth_date, sex, nik_ciphertext, nik_blind_index, phone, "  # noqa: S608 - konstan
    "address_line, region_code, created_by) VALUES (:full_name, :birth_date, :sex, :ct, :idx, "
    f":phone, :address, :region, :by) RETURNING {_COLUMNS}"
)


def _view(row: RowMapping, cipher: NikCipher) -> PatientView:
    data = dict(row)
    blob = data.pop("nik_ciphertext")
    nik_masked = None
    if blob is not None:
        nik_masked = "*" * 12 + cipher.decrypt(bytes(blob))[-4:]
    return PatientView(**data, nik_masked=nik_masked)


def _invalid_nik() -> ApiError:
    return ApiError(422, "INVALID_NIK", "NIK harus 16 digit.")


@router.post("", status_code=status.HTTP_201_CREATED)
def create_patient(body: PatientCreate, staff: Staff, conn: Conn, cipher: Cipher) -> PatientView:
    staff.require_any(REGISTER)
    if body.birth_date > date.today():
        raise ApiError(422, "INVALID_BIRTH_DATE", "Tanggal lahir tidak boleh di masa depan.")
    nik_ct = nik_idx = None
    if body.nik:
        try:
            nik_ct, nik_idx = cipher.encrypt(body.nik), cipher.blind_index(body.nik)
        except InvalidNik:
            raise _invalid_nik() from None

    sp = conn.begin_nested()
    try:
        row = (
            conn.execute(
                text(_INSERT),
                {
                    "full_name": body.full_name,
                    "birth_date": body.birth_date,
                    "sex": body.sex,
                    "ct": nik_ct,
                    "idx": nik_idx,
                    "phone": body.phone,
                    "address": body.address_line or None,
                    "region": body.region_code or None,
                    "by": staff.user_id,
                },
            )
            .mappings()
            .one()
        )
    except IntegrityError as exc:
        sp.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_patients_nik_blind_index":
            raise ApiError(409, "NIK_EXISTS", "NIK sudah terdaftar pada pasien lain.") from None
        if constraint == "fk_patients_region_code_regions":
            raise ApiError(422, "UNKNOWN_REGION", "Kode wilayah tidak dikenal.") from None
        raise
    sp.commit()
    audit.record(conn, staff, "patient.create", ("patient", str(row["id"])))
    return _view(row, cipher)


@router.post("/search")
def search_patients(
    body: PatientSearch, staff: Staff, conn: Conn, cipher: Cipher
) -> dict[str, list[PatientView]]:
    staff.require_any(READ, REGISTER)
    if body.mrn is not None:
        by, where, value = "mrn", "mrn = :v", body.mrn
    else:
        try:
            value = cipher.blind_index(normalize_nik(body.nik or ""))
        except InvalidNik:
            raise _invalid_nik() from None
        by, where = "nik", "nik_blind_index = :v"
    rows = (
        conn.execute(
            text(f"SELECT {_COLUMNS} FROM patients WHERE {where}"),  # noqa: S608 - konstan
            {"v": value},
        )
        .mappings()
        .all()
    )
    audit.record(conn, staff, "patient.search", None, {"by": by, "found": len(rows)})
    return {"patients": [_view(r, cipher) for r in rows]}


@router.get("/{patient_id}")
def get_patient(patient_id: uuid.UUID, staff: Staff, conn: Conn, cipher: Cipher) -> PatientView:
    staff.require_any(READ, REGISTER)
    row = (
        conn.execute(
            text(f"SELECT {_COLUMNS} FROM patients WHERE id = :id"),  # noqa: S608 - konstan
            {"id": patient_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")
    audit.record(conn, staff, "patient.read", ("patient", str(patient_id)))
    return _view(row, cipher)
