"""Importer master data dari CSV (ADR-0010-c).

    python -m core_api.masterdata import KIND FILE.csv [--source-version V]
    KIND: icd10 | icd9cm | regions | clinics

Seluruh file divalidasi dulu; satu baris salah membatalkan impor. Upsert idempoten; kode yang
tidak ada di file dinonaktifkan, tidak dihapus. Pesan error hanya menyebut nomor baris.
"""

import argparse
import csv
import json
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from core_api.config import Settings
from core_api.db import get_engine
from core_api.models.masterdata import (
    BPJS_POLI_PATTERN,
    CLINIC_CODE_PATTERN,
    ICD9CM_PATTERN,
    ICD10_PATTERN,
    REGION_PATTERN,
)

MAX_ERRORS_SHOWN = 20


class ImportFailed(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__(f"{len(errors)} kesalahan")
        self.errors = errors


@dataclass(frozen=True)
class Kind:
    table: str
    columns: tuple[str, ...]
    needs_version: bool
    parse: Callable[[dict[str, str]], dict[str, object] | str]


def _text(value: str, limit: int) -> str | None:
    v = " ".join(value.split())
    return v if 0 < len(v) <= limit else None


def _icd(pattern: str) -> Callable[[dict[str, str]], dict[str, object] | str]:
    rx = re.compile(pattern)

    def parse(row: dict[str, str]) -> dict[str, object] | str:
        code = row["code"].strip().upper()
        if not rx.match(code):
            return "format kode salah"
        display = _text(row["display"], 500)
        if display is None:
            return "display kosong atau lebih dari 500 karakter"
        return {"code": code, "display": display}

    return parse


_REGION_RX = re.compile(REGION_PATTERN)


def _region(row: dict[str, str]) -> dict[str, object] | str:
    code = row["code"].strip()
    if not _REGION_RX.match(code):
        return "format kode wilayah salah"
    name = _text(row["name"], 200)
    if name is None:
        return "nama kosong atau lebih dari 200 karakter"
    parts = code.split(".")
    parent = ".".join(parts[:-1]) or None
    return {"code": code, "level": len(parts), "parent_code": parent, "name": name}


_CLINIC_RX = re.compile(CLINIC_CODE_PATTERN)
_BPJS_RX = re.compile(BPJS_POLI_PATTERN)


def _clinic(row: dict[str, str]) -> dict[str, object] | str:
    code = row["code"].strip()
    if not _CLINIC_RX.match(code):
        return "format kode poli salah"
    name = _text(row["name"], 128)
    if name is None:
        return "nama kosong atau lebih dari 128 karakter"
    bpjs = row["bpjs_poli_code"].strip().upper() or None
    if bpjs is not None and not _BPJS_RX.match(bpjs):
        return "format kode poli BPJS salah"
    # ADR-0033: kolom opsional; kosong = poli berlaku semua cabang.
    branch = (row.get("branch_code") or "").strip().upper() or None
    return {"code": code, "name": name, "bpjs_poli_code": bpjs, "branch_code": branch}


KINDS: dict[str, Kind] = {
    "icd10": Kind("icd10_codes", ("code", "display"), True, _icd(ICD10_PATTERN)),
    "icd9cm": Kind("icd9cm_codes", ("code", "display"), True, _icd(ICD9CM_PATTERN)),
    "regions": Kind("regions", ("code", "name"), True, _region),
    "clinics": Kind("clinics", ("code", "name", "bpjs_poli_code"), False, _clinic),
}


def parse_rows(kind: Kind, lines: Iterable[str]) -> list[dict[str, object]]:
    reader = csv.DictReader(lines)
    missing = [c for c in kind.columns if c not in (reader.fieldnames or [])]
    if missing:
        raise ImportFailed([f"header: kolom wajib tidak ada: {', '.join(missing)}"])

    rows: list[dict[str, object]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for row in reader:
        line = reader.line_num
        if any(row.get(c) is None for c in kind.columns):
            errors.append(f"baris {line}: jumlah kolom kurang")
            continue
        parsed = kind.parse(row)
        if isinstance(parsed, str):
            errors.append(f"baris {line}: {parsed}")
            continue
        code = str(parsed["code"])
        if code in seen:
            errors.append(f"baris {line}: kode ganda")
            continue
        seen.add(code)
        rows.append(parsed)
    if not rows and not errors:
        errors.append("file tidak berisi baris data")
    if errors:
        raise ImportFailed(errors)
    return rows


def _check_region_parents(conn: Connection, rows: list[dict[str, object]]) -> None:
    in_file = {r["code"] for r in rows}
    wanted = {
        r["parent_code"] for r in rows if r["parent_code"] and r["parent_code"] not in in_file
    }
    if not wanted:
        return
    found = set(
        conn.execute(
            text("SELECT code FROM regions WHERE code = ANY(:c)"), {"c": list(wanted)}
        ).scalars()
    )
    missing = len(wanted - found)
    if missing:
        raise ImportFailed([f"{missing} kode induk wilayah tidak ada di file maupun database"])


def _resolve_branches(conn: Connection, rows: list[dict[str, object]]) -> list[dict[str, object]]:
    ids = dict(conn.execute(text("SELECT code, id FROM branches WHERE status = 'active'")).all())
    missing = {r["branch_code"] for r in rows if r["branch_code"] and r["branch_code"] not in ids}
    if missing:
        raise ImportFailed([f"{len(missing)} kode cabang tidak ada atau nonaktif"])
    return [
        {
            **{k: v for k, v in r.items() if k != "branch_code"},
            "branch_id": ids.get(r["branch_code"]),
        }
        for r in rows
    ]


def import_rows(
    conn: Connection, kind_name: str, rows: list[dict[str, object]], source_version: str | None
) -> dict[str, int]:
    """Jalankan di dalam transaksi pemanggil."""
    kind = KINDS[kind_name]
    if kind.needs_version and not source_version:
        raise ImportFailed(["--source-version wajib untuk jenis ini"])
    if kind_name == "regions":
        _check_region_parents(conn, rows)
        rows = sorted(rows, key=lambda r: int(r["level"]))  # induk dulu
    if kind_name == "clinics":
        rows = _resolve_branches(conn, rows)

    cols = list(rows[0])
    if kind.needs_version:
        cols.append("source_version")
    params = [{**r, "source_version": source_version} for r in rows] if kind.needs_version else rows
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "code")
    conn.execute(
        text(
            f"INSERT INTO {kind.table} ({', '.join(cols)}, is_active) "  # noqa: S608 - nama dari KINDS
            f"VALUES ({', '.join(':' + c for c in cols)}, true) "
            f"ON CONFLICT (code) DO UPDATE SET {updates}, is_active = true"
        ),
        params,
    )
    deactivated = conn.execute(
        text(
            f"UPDATE {kind.table} SET is_active = false "  # noqa: S608 - nama dari KINDS
            "WHERE is_active AND NOT (code = ANY(:codes))"
        ),
        {"codes": [r["code"] for r in rows]},
    ).rowcount
    summary = {"rows": len(rows), "deactivated": deactivated}
    conn.execute(
        text(
            "INSERT INTO audit_events (actor_kind, action, resource_type, outcome, details) "
            "VALUES ('system', 'masterdata.import', :t, 'success', CAST(:d AS jsonb))"
        ),
        {"t": kind.table, "d": json.dumps({**summary, "source_version": source_version})},
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m core_api.masterdata")
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="impor CSV master data")
    imp.add_argument("kind", choices=sorted(KINDS))
    imp.add_argument("file", type=Path)
    imp.add_argument("--source-version", default=None)
    args = ap.parse_args(argv)

    url = Settings().database_url
    if not url:
        print("DATABASE_URL belum diisi", file=sys.stderr)
        return 2
    source_version = (args.source_version or "").strip() or None
    try:
        with args.file.open(encoding="utf-8-sig", newline="") as fh:
            rows = parse_rows(KINDS[args.kind], fh)
        with get_engine(url).begin() as conn:
            summary = import_rows(conn, args.kind, rows, source_version)
    except ImportFailed as exc:
        for err in exc.errors[:MAX_ERRORS_SHOWN]:
            print(err, file=sys.stderr)
        if len(exc.errors) > MAX_ERRORS_SHOWN:
            print(f"... dan {len(exc.errors) - MAX_ERRORS_SHOWN} lainnya", file=sys.stderr)
        print("Impor dibatalkan; database tidak berubah.", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Gagal membaca file: {type(exc).__name__}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        # Hanya nama kelas: pesan driver bisa memuat URL atau nilai baris.
        print(f"Gagal di database: {type(exc).__name__}. Impor dibatalkan.", file=sys.stderr)
        return 1
    print(f"{args.kind}: {summary['rows']} baris diimpor, {summary['deactivated']} dinonaktifkan")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
