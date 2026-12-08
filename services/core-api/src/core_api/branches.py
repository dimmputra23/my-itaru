"""Domain 14 Multi-Branch (ADR-0027): cabang, konfigurasi per cabang, transfer antar cabang.

Kelola cabang/konfigurasi = `admin.branches.manage`. Transfer tulis = `patient.register`;
baca juga `patient.read`. Audit hanya id; alasan transfer dan catatan keputusan tidak diaudit.
Transfer `completed` membuat kunjungan di cabang tujuan dalam transaksi yang sama (ADR-0034).
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from core_api import audit, branch_scope
from core_api.edge_auth import Staff
from core_api.errors import ApiError
from core_api.patients import Conn

MANAGE = "admin.branches.manage"
REGISTER = "patient.register"
BRANCH_READ = (MANAGE, REGISTER, "patient.read", "dashboard.executive.read")
TRANSFER_READ = (REGISTER, "patient.read", MANAGE)

router = APIRouter(tags=["branches"])

Kind = Literal["rumah_sakit", "klinik"]
BranchStatus = Literal["active", "inactive"]
ConfigKey = Literal["timezone", "kode_ppk_bpjs", "satusehat_organization_id", "jam_operasional"]
TransferStatus = Literal["requested", "accepted", "completed", "rejected", "cancelled"]


class _BranchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------- cabang ----------


class BranchView(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: str
    address: str | None
    phone: str | None
    is_main: bool
    status: str
    created_at: datetime


class BranchCreate(_BranchIn):
    code: str = Field(pattern=r"^[A-Z0-9]{2,16}$")
    name: str = Field(min_length=1, max_length=200)
    kind: Kind
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=20)
    is_main: bool = False


class BranchUpdate(_BranchIn):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Kind | None = None
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=20)
    is_main: bool | None = None
    status: BranchStatus | None = None


_B_COLS = "id, code, name, kind, address, phone, is_main, status, created_at"


def _branch(conn: Connection, branch_id: uuid.UUID, lock: bool = False) -> BranchView:
    suffix = " FOR UPDATE" if lock else ""
    sql = f"SELECT {_B_COLS} FROM branches WHERE id = :id{suffix}"  # noqa: S608 - konstan
    row = conn.execute(text(sql), {"id": branch_id}).mappings().first()
    if row is None:
        raise ApiError(404, "BRANCH_NOT_FOUND", "Cabang tidak ditemukan.")
    return BranchView(**dict(row))


def _clear_main(conn: Connection) -> None:
    conn.execute(text("UPDATE branches SET is_main = false WHERE is_main"))


@router.get("/api/v1/branches")
def list_branches(
    staff: Staff,
    conn: Conn,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[BranchView]:
    """Cabang induk dulu, lalu urut kode."""
    staff.require_any(*BRANCH_READ)
    where = "" if include_inactive else "WHERE status = 'active'"
    rows = conn.execute(
        text(f"SELECT {_B_COLS} FROM branches {where} ORDER BY is_main DESC, code")  # noqa: S608 - konstan
    ).mappings()
    return [BranchView(**dict(r)) for r in rows]


@router.post("/api/v1/branches", status_code=status.HTTP_201_CREATED)
def create_branch(body: BranchCreate, staff: Staff, conn: Conn) -> BranchView:
    staff.require_any(MANAGE)
    if body.is_main:
        _clear_main(conn)
    try:
        with conn.begin_nested():
            branch_id = conn.execute(
                text(
                    "INSERT INTO branches (code, name, kind, address, phone, is_main, created_by) "
                    "VALUES (:code, :name, :kind, :addr, :phone, :main, :by) RETURNING id"
                ),
                {
                    "code": body.code,
                    "name": body.name,
                    "kind": body.kind,
                    "addr": body.address,
                    "phone": body.phone,
                    "main": body.is_main,
                    "by": staff.user_id,
                },
            ).scalar_one()
    except IntegrityError as exc:
        if getattr(exc.orig.diag, "constraint_name", None) != "uq_branches_code":  # type: ignore[union-attr]
            raise
        raise ApiError(409, "BRANCH_CODE_TAKEN", "Kode cabang sudah dipakai.") from exc
    audit.record(conn, staff, "branch.create", ("branch", str(branch_id)), {})
    return _branch(conn, branch_id)


@router.patch("/api/v1/branches/{branch_id}")
def update_branch(branch_id: uuid.UUID, body: BranchUpdate, staff: Staff, conn: Conn) -> BranchView:
    """Ubah data cabang. Cabang induk tidak bisa dinonaktifkan; pindahkan induk dulu."""
    staff.require_any(MANAGE)
    current = _branch(conn, branch_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    for key in ("name", "kind", "is_main", "status"):
        if key in changes and changes[key] is None:
            raise ApiError(422, "BRANCH_FIELD_REQUIRED", "Nilai wajib diisi.")
    is_main = changes.get("is_main", current.is_main)
    if is_main and changes.get("status", current.status) == "inactive":
        raise ApiError(409, "BRANCH_MAIN_INACTIVE", "Cabang induk tidak bisa dinonaktifkan.")
    if not changes:
        return current
    if changes.get("is_main") and not current.is_main:
        _clear_main(conn)
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    conn.execute(text(f"UPDATE branches SET {sets} WHERE id = :id"), {**changes, "id": branch_id})  # noqa: S608 - kolom dari model tervalidasi
    audit.record(
        conn, staff, "branch.update", ("branch", str(branch_id)), {"fields": sorted(changes)}
    )
    return _branch(conn, branch_id)


# ---------- konfigurasi ----------


class BranchConfigView(BaseModel):
    key: str
    value: str
    updated_by_name: str
    updated_at: datetime


class BranchConfigSet(_BranchIn):
    value: str = Field(min_length=1, max_length=500)


def _configs(conn: Connection, branch_id: uuid.UUID) -> list[BranchConfigView]:
    rows = conn.execute(
        text(
            "SELECT c.key, c.value, u.full_name AS updated_by_name, c.updated_at "
            "FROM branch_configs c JOIN staff_users u ON u.id = c.updated_by "
            "WHERE c.branch_id = :id ORDER BY c.key"
        ),
        {"id": branch_id},
    ).mappings()
    return [BranchConfigView(**dict(r)) for r in rows]


@router.get("/api/v1/branches/{branch_id}/configs")
def list_branch_configs(branch_id: uuid.UUID, staff: Staff, conn: Conn) -> list[BranchConfigView]:
    staff.require_any(MANAGE)
    _branch(conn, branch_id)
    return _configs(conn, branch_id)


@router.put("/api/v1/branches/{branch_id}/configs/{key}")
def set_branch_config(
    branch_id: uuid.UUID, key: ConfigKey, body: BranchConfigSet, staff: Staff, conn: Conn
) -> list[BranchConfigView]:
    """Simpan nilai konfigurasi non-rahasia; `timezone` wajib nama zona IANA."""
    staff.require_any(MANAGE)
    _branch(conn, branch_id, lock=True)
    if key == "timezone":
        try:
            ZoneInfo(body.value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ApiError(422, "BRANCH_CONFIG_INVALID", "Zona waktu tidak dikenal.") from exc
    conn.execute(
        text(
            "INSERT INTO branch_configs (branch_id, key, value, updated_by) "
            "VALUES (:b, :k, :v, :by) ON CONFLICT (branch_id, key) DO UPDATE "
            "SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()"
        ),
        {"b": branch_id, "k": key, "v": body.value, "by": staff.user_id},
    )
    audit.record(conn, staff, "branch.config.set", ("branch", str(branch_id)), {"key": key})
    return _configs(conn, branch_id)


@router.delete("/api/v1/branches/{branch_id}/configs/{key}")
def delete_branch_config(
    branch_id: uuid.UUID, key: ConfigKey, staff: Staff, conn: Conn
) -> list[BranchConfigView]:
    staff.require_any(MANAGE)
    _branch(conn, branch_id, lock=True)
    conn.execute(
        text("DELETE FROM branch_configs WHERE branch_id = :b AND key = :k"),
        {"b": branch_id, "k": key},
    )
    audit.record(conn, staff, "branch.config.delete", ("branch", str(branch_id)), {"key": key})
    return _configs(conn, branch_id)


# ---------- transfer antar cabang ----------


class TransferView(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    mrn: str
    encounter_id: uuid.UUID | None
    from_branch_id: uuid.UUID
    from_branch_name: str
    to_branch_id: uuid.UUID
    to_branch_name: str
    reason: str
    status: str
    requested_by_name: str
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    completed_at: datetime | None
    destination_encounter_id: uuid.UUID | None


class TransferCreate(_BranchIn):
    patient_id: uuid.UUID | None = None
    encounter_id: uuid.UUID | None = None
    from_branch_id: uuid.UUID
    to_branch_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)


class TransferDecision(_BranchIn):
    note: str = Field(min_length=1, max_length=500)


_T_SELECT = (
    "SELECT t.id, t.patient_id, pt.full_name AS patient_name, pt.mrn, t.encounter_id, "
    "t.from_branch_id, fb.name AS from_branch_name, t.to_branch_id, tb.name AS to_branch_name, "
    "t.reason, t.status, r.full_name AS requested_by_name, t.requested_at, "
    "d.full_name AS decided_by_name, t.decided_at, t.decision_note, t.completed_at, "
    "t.destination_encounter_id "
    "FROM cross_branch_transfers t JOIN patients pt ON pt.id = t.patient_id "
    "JOIN branches fb ON fb.id = t.from_branch_id JOIN branches tb ON tb.id = t.to_branch_id "
    "JOIN staff_users r ON r.id = t.requested_by LEFT JOIN staff_users d ON d.id = t.decided_by"
)


def _transfer(conn: Connection, transfer_id: uuid.UUID) -> TransferView:
    row = conn.execute(text(f"{_T_SELECT} WHERE t.id = :id"), {"id": transfer_id}).mappings()
    found = row.first()
    if found is None:
        raise ApiError(404, "BRANCH_TRANSFER_NOT_FOUND", "Transfer tidak ditemukan.")
    return TransferView(**dict(found))


def _active_branch(conn: Connection, branch_id: uuid.UUID) -> None:
    if _branch(conn, branch_id).status != "active":
        raise ApiError(409, "BRANCH_INACTIVE", "Cabang tidak aktif.")


@router.post("/api/v1/branch-transfers", status_code=status.HTTP_201_CREATED)
def create_transfer(body: TransferCreate, staff: Staff, conn: Conn) -> TransferView:
    """Ajukan transfer; bila kunjungan diisi, pasien diambil dari kunjungan."""
    staff.require_any(REGISTER)
    if body.from_branch_id == body.to_branch_id:
        raise ApiError(422, "BRANCH_TRANSFER_SAME", "Cabang asal dan tujuan harus berbeda.")
    patient_id = body.patient_id
    if body.encounter_id is not None:
        enc = conn.execute(
            text("SELECT patient_id FROM encounters WHERE id = :id"), {"id": body.encounter_id}
        ).scalar_one_or_none()
        if enc is None:
            raise ApiError(404, "ENCOUNTER_NOT_FOUND", "Kunjungan tidak ditemukan.")
        if patient_id is not None and patient_id != enc:
            raise ApiError(422, "BRANCH_PATIENT_MISMATCH", "Pasien tidak sesuai dengan kunjungan.")
        patient_id = enc
    if patient_id is None:
        raise ApiError(422, "BRANCH_PATIENT_REQUIRED", "Pasien atau kunjungan wajib diisi.")
    if (
        conn.execute(text("SELECT 1 FROM patients WHERE id = :id"), {"id": patient_id}).first()
        is None
    ):
        raise ApiError(404, "PATIENT_NOT_FOUND", "Pasien tidak ditemukan.")
    _active_branch(conn, body.from_branch_id)
    _active_branch(conn, body.to_branch_id)
    transfer_id = conn.execute(
        text(
            "INSERT INTO cross_branch_transfers (patient_id, encounter_id, from_branch_id, "
            "to_branch_id, reason, requested_by) VALUES (:p, :e, :f, :t, :r, :by) RETURNING id"
        ),
        {
            "p": patient_id,
            "e": body.encounter_id,
            "f": body.from_branch_id,
            "t": body.to_branch_id,
            "r": body.reason,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(
        conn, staff, "branch.transfer.create", ("cross_branch_transfer", str(transfer_id)), {}
    )
    return _transfer(conn, transfer_id)


@router.get("/api/v1/branch-transfers")
def list_transfers(
    staff: Staff,
    conn: Conn,
    status_: Annotated[TransferStatus | None, Query(alias="status")] = None,
    branch_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[TransferView]:
    """Default: transfer aktif (requested/accepted), terlama dulu."""
    staff.require_any(*TRANSFER_READ)
    where = ["t.status = :st" if status_ else "t.status IN ('requested', 'accepted')"]
    if branch_id is not None:
        where.append("(t.from_branch_id = :b OR t.to_branch_id = :b)")
    rows = conn.execute(
        text(f"{_T_SELECT} WHERE {' AND '.join(where)} ORDER BY t.requested_at LIMIT 200"),  # noqa: S608 - konstan
        {"st": status_, "b": branch_id},
    ).mappings()
    return [TransferView(**dict(r)) for r in rows]


def _arrival(conn: Connection, staff: Staff, transfer_id: uuid.UUID) -> uuid.UUID:
    """Kunjungan di cabang tujuan: rawat inap tetap IMP, selain itu diterima lewat IGD (EMER);
    penjamin mengikuti kunjungan asal, tanpa kunjungan asal `umum`."""
    t = conn.execute(
        text(
            "SELECT t.patient_id, t.to_branch_id, e.encounter_class, e.payer_type "
            "FROM cross_branch_transfers t LEFT JOIN encounters e ON e.id = t.encounter_id "
            "WHERE t.id = :id"
        ),
        {"id": transfer_id},
    ).one()
    _active_branch(conn, t.to_branch_id)
    branch = branch_scope.assign(conn, branch_scope.staff_branch(conn, staff), t.to_branch_id)
    enc_id = conn.execute(
        text(
            "INSERT INTO encounters (patient_id, encounter_class, status, payer_type, branch_id, "
            "created_by) VALUES (:p, :c, 'arrived', :payer, :br, :by) RETURNING id"
        ),
        {
            "p": t.patient_id,
            "c": "IMP" if t.encounter_class == "IMP" else "EMER",
            "payer": t.payer_type or "umum",
            "br": branch,
            "by": staff.user_id,
        },
    ).scalar_one()
    audit.record(
        conn,
        staff,
        "encounter.create",
        ("encounter", str(enc_id)),
        {"patient_id": str(t.patient_id), "transfer_id": str(transfer_id)},
    )
    return enc_id


def _move(
    conn: Connection,
    staff: Staff,
    transfer_id: uuid.UUID,
    allowed: tuple[str, ...],
    new_status: str,
    note: str | None = None,
) -> TransferView:
    current = conn.execute(
        text("SELECT status FROM cross_branch_transfers WHERE id = :id FOR UPDATE"),
        {"id": transfer_id},
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, "BRANCH_TRANSFER_NOT_FOUND", "Transfer tidak ditemukan.")
    if current not in allowed:
        raise ApiError(409, "BRANCH_TRANSFER_INVALID_STATUS", "Status tidak mengizinkan aksi ini.")
    stamp = (
        "completed_at = now(), destination_encounter_id = :enc"
        if new_status == "completed"
        else "decided_by = :by, decided_at = now(), decision_note = :note"
    )
    enc = _arrival(conn, staff, transfer_id) if new_status == "completed" else None
    conn.execute(
        text(f"UPDATE cross_branch_transfers SET status = :s, {stamp} WHERE id = :id"),  # noqa: S608 - konstan
        {"s": new_status, "by": staff.user_id, "note": note, "enc": enc, "id": transfer_id},
    )
    audit.record(
        conn,
        staff,
        f"branch.transfer.{new_status}",
        ("cross_branch_transfer", str(transfer_id)),
        {},
    )
    return _transfer(conn, transfer_id)


@router.post("/api/v1/branch-transfers/{transfer_id}/accept")
def accept_transfer(transfer_id: uuid.UUID, staff: Staff, conn: Conn) -> TransferView:
    staff.require_any(REGISTER)
    return _move(conn, staff, transfer_id, ("requested",), "accepted")


@router.post("/api/v1/branch-transfers/{transfer_id}/reject")
def reject_transfer(
    transfer_id: uuid.UUID, body: TransferDecision, staff: Staff, conn: Conn
) -> TransferView:
    staff.require_any(REGISTER)
    return _move(conn, staff, transfer_id, ("requested",), "rejected", body.note)


@router.post("/api/v1/branch-transfers/{transfer_id}/cancel")
def cancel_transfer(
    transfer_id: uuid.UUID, body: TransferDecision, staff: Staff, conn: Conn
) -> TransferView:
    staff.require_any(REGISTER)
    return _move(conn, staff, transfer_id, ("requested", "accepted"), "cancelled", body.note)


@router.post("/api/v1/branch-transfers/{transfer_id}/complete")
def complete_transfer(transfer_id: uuid.UUID, staff: Staff, conn: Conn) -> TransferView:
    """Pasien sudah diterima di cabang tujuan; kunjungan baru dibuat di cabang itu."""
    staff.require_any(REGISTER)
    return _move(conn, staff, transfer_id, ("accepted",), "completed")
