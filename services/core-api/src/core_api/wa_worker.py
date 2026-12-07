"""Worker antrean WhatsApp: `python -m core_api.wa_worker [--once]`."""

import argparse
import logging
import sys
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from core_api.config import Settings
from core_api.db import get_engine

log = logging.getLogger("core_api.wa_worker")
EXIT_UNCONFIGURED = 3
MAX_ATTEMPTS = 5


def process_one(engine: Engine, settings: Settings) -> str:
    """Deliver one due message without exposing its recipient or body to logs."""
    if not settings.wa_gateway_configured:
        return "unconfigured"

    with engine.begin() as conn:
        row = (
            conn.execute(
                text(
                    "SELECT id, idempotency_key, recipient, message_text, attempts "
                    "FROM wa_message_outbox WHERE status = 'pending' AND next_attempt_at <= now() "
                    "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1"
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return "empty"

        error_code = None
        try:
            response = httpx.post(
                f"{settings.wa_gateway_url.rstrip('/')}/api/v1/messages",
                json={
                    "recipient": row["recipient"],
                    "message": row["message_text"],
                    "idempotency_key": str(row["idempotency_key"]),
                },
                headers={"Authorization": f"Bearer {settings.wa_gateway_token.get_secret_value()}"},
                timeout=10,
            )
        except httpx.TimeoutException:
            error_code = "gateway_timeout"
        except httpx.HTTPError:
            error_code = "gateway_unavailable"
        else:
            if response.status_code == 503:
                return "unconfigured"
            if response.status_code >= 500:
                error_code = "gateway_unavailable"
            elif response.status_code >= 400:
                error_code = "gateway_rejected"
            elif response.status_code != 200:
                error_code = "gateway_invalid_response"
            else:
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
                if (
                    not isinstance(payload, dict)
                    or payload.get("status") != "sent"
                    or not isinstance(payload.get("message_id"), str)
                    or not payload["message_id"]
                ):
                    error_code = "gateway_invalid_response"

        if error_code is None:
            conn.execute(
                text(
                    "UPDATE wa_message_outbox SET status = 'sent', attempts = attempts + 1, "
                    "sent_at = now(), last_error_code = NULL WHERE id = :id"
                ),
                {"id": row["id"]},
            )
            return "sent"

        attempts = row["attempts"] + 1
        terminal = attempts >= MAX_ATTEMPTS or error_code == "gateway_rejected"
        delay = min(30 * 2**attempts, 3600)
        conn.execute(
            text(
                "UPDATE wa_message_outbox SET status = :status, attempts = :attempts, "
                "last_error_code = :error, next_attempt_at = :next WHERE id = :id"
            ),
            {
                "status": "failed" if terminal else "pending",
                "attempts": attempts,
                "error": error_code,
                "next": datetime.now(UTC) + timedelta(seconds=delay),
                "id": row["id"],
            },
        )
        return "failed" if terminal else "retry"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m core_api.wa_worker")
    parser.add_argument("--once", action="store_true", help="proses antrean sekali lalu keluar")
    parser.add_argument("--interval", type=int, default=15, help="jeda antar putaran (detik)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = Settings()
    if not settings.database_url:
        print("DATABASE_URL belum diisi", file=sys.stderr)
        return 2
    if not settings.wa_gateway_configured:
        print("WA Gateway belum dikonfigurasi; antrean tetap tersimpan.", file=sys.stderr)
        return EXIT_UNCONFIGURED

    engine = get_engine(settings.database_url)
    while True:
        counts = {"sent": 0, "retry": 0, "failed": 0}
        try:
            for _ in range(100):
                result = process_one(engine, settings)
                if result == "empty":
                    break
                if result == "unconfigured":
                    return EXIT_UNCONFIGURED
                if result in counts:
                    counts[result] += 1
        except SQLAlchemyError as exc:
            log.error("wa db_error=%s", type(exc).__name__)
            if args.once:
                return 1
        log.info(
            "wa sent=%d retry=%d failed=%d",
            counts["sent"],
            counts["retry"],
            counts["failed"],
        )
        if args.once:
            return 0
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
