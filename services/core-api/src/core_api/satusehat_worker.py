"""Worker antrean SATUSEHAT (ADR-0016): `python -m core_api.satusehat_worker [--once]`.

Kredensial kosong → tidak mengirim apa pun (tanpa mock), keluar kode 3.
"""

import argparse
import logging
import sys
import time

from sqlalchemy.exc import SQLAlchemyError

from core_api.config import Settings
from core_api.db import get_engine
from core_api.satusehat import SatusehatClient, process_due

log = logging.getLogger("core_api.satusehat_worker")
EXIT_UNCONFIGURED = 3


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m core_api.satusehat_worker")
    ap.add_argument("--once", action="store_true", help="proses sekali lalu keluar")
    ap.add_argument("--interval", type=int, default=60, help="jeda antar putaran (detik)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = Settings()
    if not settings.database_url:
        print("DATABASE_URL belum diisi", file=sys.stderr)
        return 2
    if not settings.satusehat_configured:
        print("SATUSEHAT belum dikonfigurasi; antrean tetap tersimpan.", file=sys.stderr)
        return EXIT_UNCONFIGURED

    engine = get_engine(settings.database_url)
    client = SatusehatClient(settings)
    while True:
        try:
            r = process_due(engine, client)
            log.info(
                "satusehat sent=%d retry=%d dead=%d skipped=%d", r.sent, r.retry, r.dead, r.skipped
            )
        except SQLAlchemyError as exc:
            # Hanya nama kelas: pesan driver bisa memuat URL atau nilai baris.
            log.error("satusehat db_error=%s", type(exc).__name__)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
