"""Retensi audit trail (ADR-0034): arsip + segel, lalu pangkas awal rantai.

Default dry-run. `--execute` wajib `--archive-dir`. Jalankan sebagai pemilik audit,
bukan login runtime. Output hanya id/jumlah/waktu, tanpa isi baris.
"""

import argparse
import gzip
import hashlib
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from core_api.config import Settings
from core_api.db import get_engine


class RetentionError(Exception):
    """Pesan aman ditampilkan: tanpa isi baris audit."""


def _lock_and_verify(conn: Connection) -> None:
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('audit_events_chain'))"))
    broken = conn.execute(text("SELECT first_broken_id FROM audit_verify()")).scalar_one()
    if broken is not None:
        raise RetentionError(f"rantai audit rusak di id {broken}; pangkas dibatalkan")


def plan(conn: Connection, cutoff: datetime) -> int | None:
    """id terakhir prefiks rantai yang seluruhnya lebih tua dari cutoff (None = tidak ada)."""
    return conn.execute(
        text(
            "SELECT max(id) FROM audit_events WHERE id < coalesce("
            "(SELECT min(id) FROM audit_events WHERE occurred_at >= :c), 9223372036854775807)"
        ),
        {"c": cutoff},
    ).scalar_one()


def _write_archive(conn: Connection, archive_dir: Path, first: int, through: int) -> bytes:
    final = archive_dir / f"audit-{first}-{through}.jsonl.gz"
    tmp = final.with_name(final.name + ".tmp")
    rows = conn.execute(
        text("SELECT to_jsonb(e)::text FROM audit_events e WHERE id <= :t ORDER BY id"),
        {"t": through},
        execution_options={"stream_results": True, "max_row_buffer": 5000},
    )
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb") as gz:
            for (line,) in rows:
                gz.write(line.encode() + b"\n")
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(tmp, final)
    with final.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").digest()


def seal_and_purge(
    conn: Connection, cutoff: datetime, through_id: int, archive_dir: Path
) -> dict[str, int]:
    """Arsipkan & segel baris id <= through_id, lalu hapus. Rantai tetap terverifikasi."""
    _lock_and_verify(conn)
    first, count, through_hash = conn.execute(
        text(
            "SELECT min(id), count(*), (SELECT hash FROM audit_events WHERE id <= :t "
            "ORDER BY id DESC LIMIT 1) FROM audit_events WHERE id <= :t"
        ),
        {"t": through_id},
    ).one()
    if not count:
        return {"rows": 0}
    if not conn.execute(text("SELECT has_table_privilege('audit_events', 'DELETE')")).scalar():
        raise RetentionError("login ini bukan pemilik audit (tanpa hak DELETE)")
    archive_sha = _write_archive(conn, archive_dir, first, through_id)
    conn.execute(
        text(
            "INSERT INTO audit_retention_seals "
            "(cutoff, first_id, through_id, row_count, through_hash, archive_sha256) "
            "VALUES (:c, :f, :t, :n, :h, :a)"
        ),
        {"c": cutoff, "f": first, "t": through_id, "n": count, "h": through_hash, "a": archive_sha},
    )
    conn.execute(text("SELECT set_config('myitaru.audit_purge', 'on', true)"))
    deleted = conn.execute(
        text("DELETE FROM audit_events WHERE id <= :t"), {"t": through_id}
    ).rowcount
    conn.execute(text("SELECT set_config('myitaru.audit_purge', 'off', true)"))
    if deleted != count:
        raise RetentionError("jumlah baris terhapus tidak sama dengan segel; dibatalkan")
    _lock_and_verify(conn)
    return {"rows": count, "first_id": first, "through_id": through_id}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m core_api.audit_retention")
    ap.add_argument("--execute", action="store_true", help="benar-benar arsip + pangkas")
    ap.add_argument("--archive-dir", type=Path, help="folder arsip (wajib dengan --execute)")
    args = ap.parse_args(argv)

    settings = Settings()
    if settings.audit_retention_days is None:
        print("AUDIT_RETENTION_DAYS belum diputuskan owner; tidak ada yang dipangkas")
        return 2
    if not settings.audit_retention_database_url:
        print("AUDIT_RETENTION_DATABASE_URL belum diisi", file=sys.stderr)
        return 2
    if args.execute and not (args.archive_dir and args.archive_dir.is_dir()):
        print("--execute wajib --archive-dir berupa folder yang ada", file=sys.stderr)
        return 2

    try:
        with get_engine(settings.audit_retention_database_url).begin() as conn:
            cutoff = conn.execute(
                text("SELECT now() - :d"), {"d": timedelta(days=settings.audit_retention_days)}
            ).scalar_one()
            through = plan(conn, cutoff)
            if through is None:
                print(f"tidak ada audit lebih tua dari {cutoff.isoformat()}")
                return 0
            if not args.execute:
                _lock_and_verify(conn)
                print(f"dry-run: id <= {through} lebih tua dari {cutoff.isoformat()}; tanpa ubah")
                return 0
            result = seal_and_purge(conn, cutoff, through, args.archive_dir)
    except RetentionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (SQLAlchemyError, OSError) as exc:
        # Hanya nama kelas: pesan driver bisa memuat URL atau nilai baris.
        print(f"Gagal: {type(exc).__name__}. Tidak ada yang dipangkas.", file=sys.stderr)
        return 1
    print(
        f"dipangkas {result['rows']} baris (id {result.get('first_id')}..{through}), "
        f"tersegel & diarsipkan"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
