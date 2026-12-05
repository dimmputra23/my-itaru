"""Seed 14 peran (PRD §5 + ADR-0008) dan izin bawaannya. Data non-PHI, tanpa akun.

Revision ID: 4ac394675d6b
Revises: bff19bcce6e0
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4ac394675d6b"
down_revision: str | Sequence[str] | None = "bff19bcce6e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Batasan klinis (mis. SOAP tervalidasi tidak bisa diubah Super Admin) ditegakkan di logika
# domain, bukan dengan izin. Izin di sini hanya akses menu/aksi bawaan; owner bisa
# menyesuaikan per orang lewat user_permission_overrides.
ROLES: dict[str, tuple[str, list[str]]] = {
    "super_admin": (
        "Super Admin / IT RS",
        [
            "admin.users.manage",
            "admin.settings.manage",
            "admin.branches.manage",
            "admin.api_keys.manage",
            "admin.wa.pair",
            "admin.backup.manage",
            "audit.read",
            "rbac.override.manage",
        ],
    ),
    "dokter": (
        "Dokter Umum / Spesialis",
        [
            "patient.read",
            "rme.soap.write",
            "rme.cppt.write",
            "rme.icd.write",
            "rme.resume.write",
            "rx.write",
            "order.lab.create",
            "order.rad.create",
            "order.ok.create",
            "ai.clinical.use",
        ],
    ),
    "perawat_bidan": (
        "Perawat / Bidan",
        [
            "patient.read",
            "triage.write",
            "vitals.write",
            "nursing.care.write",
            "rme.cppt.write",
            "partograf.write",
            "fluid_balance.write",
            "admission.bed.manage",
        ],
    ),
    "apoteker": (
        "Apoteker / Asisten Apoteker",
        [
            "pharmacy.rx.review",
            "pharmacy.label.print",
            "pharmacy.stock.manage",
            "pharmacy.narcotic.dispense",
            "pharmacy.defecta.manage",
        ],
    ),
    "analis_penunjang": (
        "Analis Lab / Radiografer",
        [
            "lab.worklist.read",
            "lab.result.input",
            "lab.qc.manage",
            "bloodbank.manage",
            "rad.worklist.read",
            "rad.result.input",
        ],
    ),
    "pendaftaran_rm": (
        "Petugas Pendaftaran / RM",
        [
            "patient.register",
            "bpjs.sep.issue",
            "queue.poli.manage",
            "rm.klpcm.audit",
            "rm.file.loan",
            "rm.retention.manage",
        ],
    ),
    "kasir": (
        "Kasir / Keuangan",
        [
            "billing.manage",
            "tariff.manage",
            "payment.record",
            "receipt.print",
            "cashier.shift.close",
            "bpjs.claim.manage",
        ],
    ),
    "validator_sppk": (
        "Validator SpPK",
        ["lab.worklist.read", "lab.result.validate", "lab.qc.manage"],
    ),
    "validator_sprad": (
        "Validator Sp.Rad",
        ["rad.worklist.read", "rad.result.validate"],
    ),
    "kepala_unit": (
        "Kepala Unit",
        ["hr.shift_swap.approve", "hr.leave.approve"],
    ),
    "gizi": (
        "Petugas Gizi",
        ["nutrition.screening.write", "nutrition.diet_order.write", "nutrition.meal.distribute"],
    ),
    "rehab": (
        "Fisioterapis / Rehab",
        ["rehab.program.write", "rehab.session.write"],
    ),
    "cssd": (
        "Petugas CSSD",
        ["cssd.cycle.write", "cssd.distribution.write"],
    ),
    "direksi": (
        "Direksi / Manajemen",
        ["dashboard.executive.read", "command_center.read"],
    ),
}


def upgrade() -> None:
    conn = op.get_bind()
    for code, (name, permissions) in ROLES.items():
        role_id = conn.execute(
            sa.text("INSERT INTO roles (code, name) VALUES (:code, :name) RETURNING id"),
            {"code": code, "name": name},
        ).scalar_one()
        conn.execute(
            sa.text("INSERT INTO role_permissions (role_id, permission) VALUES (:r, :p)"),
            [{"r": role_id, "p": p} for p in permissions],
        )


def downgrade() -> None:
    # role_permissions ikut terhapus (ON DELETE CASCADE). Gagal bila peran masih dipakai staf.
    op.get_bind().execute(
        sa.text("DELETE FROM roles WHERE code = ANY(:codes)"), {"codes": list(ROLES)}
    )
