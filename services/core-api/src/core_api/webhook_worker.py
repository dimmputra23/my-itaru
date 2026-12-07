"""Deliver privacy-safe webhook events: `python -m core_api.webhook_worker [--once]`."""

import argparse
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import socket
import sys
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from core_api.config import Settings
from core_api.db import get_engine

log = logging.getLogger("core_api.webhook_worker")
MAX_ATTEMPTS = 5


def allowed_hosts_from_env() -> frozenset[str]:
    return frozenset(
        host.strip().lower().rstrip(".")
        for host in os.getenv("WEBHOOK_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    )


def public_addresses(host: str, port: int) -> bool:
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    addresses = {ipaddress.ip_address(result[4][0].split("%", 1)[0]) for result in results}
    return bool(addresses) and all(address.is_global for address in addresses)


def signature(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _failure(conn: Connection, row, code: str, *, terminal: bool = False) -> str:
    attempts = row["attempts"] + 1
    failed = terminal or attempts >= MAX_ATTEMPTS
    conn.execute(
        text(
            "UPDATE webhook_deliveries SET status = :status, attempts = :attempts, "
            "last_error_code = :error, next_attempt_at = :next WHERE id = :id"
        ),
        {
            "status": "failed" if failed else "pending",
            "attempts": attempts,
            "error": code,
            "next": datetime.now(UTC) + timedelta(seconds=min(30 * 2**attempts, 3600)),
            "id": row["id"],
        },
    )
    return "failed" if failed else "retry"


def deliver_one(engine: Engine, client: httpx.Client, allowed_hosts: frozenset[str]) -> str:
    """Deliver one due webhook without logging the target, secret, or event payload."""
    with engine.begin() as conn:
        row = (
            conn.execute(
                text(
                    "SELECT d.id, d.event_id, d.event_type, d.resource_type, d.resource_id, "
                    "d.created_at, d.attempts, s.target_url, s.credential_env "
                    "FROM webhook_deliveries d JOIN webhook_subscriptions s "
                    "ON s.id = d.subscription_id "
                    "WHERE d.status = 'pending' AND d.next_attempt_at <= now() "
                    "ORDER BY d.created_at FOR UPDATE OF d SKIP LOCKED LIMIT 1"
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return "empty"

        parsed = urlsplit(row["target_url"])
        host = (parsed.hostname or "").lower().rstrip(".")
        if host not in allowed_hosts:
            return _failure(conn, row, "target_not_allowed", terminal=True)
        if not public_addresses(host, parsed.port or 443):
            return _failure(conn, row, "target_not_public", terminal=True)
        secret = os.getenv(row["credential_env"])
        if not secret:
            return "unconfigured"

        body = json.dumps(
            {
                "id": str(row["event_id"]),
                "type": row["event_type"],
                "created_at": row["created_at"].astimezone(UTC).isoformat(),
                "resource": {
                    "type": row["resource_type"],
                    "id": str(row["resource_id"]),
                },
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        try:
            response = client.post(
                row["target_url"],
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Myitaru-Event": row["event_type"],
                    "X-Myitaru-Delivery": str(row["id"]),
                    "X-Myitaru-Signature": signature(secret, body),
                },
            )
        except httpx.TimeoutException:
            return _failure(conn, row, "target_timeout")
        except httpx.HTTPError:
            return _failure(conn, row, "target_unavailable")

        if 200 <= response.status_code < 300:
            conn.execute(
                text(
                    "UPDATE webhook_deliveries SET status = 'sent', attempts = attempts + 1, "
                    "sent_at = now(), last_error_code = NULL WHERE id = :id"
                ),
                {"id": row["id"]},
            )
            return "sent"
        return _failure(
            conn,
            row,
            "target_rejected" if response.status_code < 500 else "target_unavailable",
            terminal=400 <= response.status_code < 500 or response.status_code < 400,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m core_api.webhook_worker")
    parser.add_argument("--once", action="store_true", help="proses antrean sekali lalu keluar")
    parser.add_argument("--interval", type=int, default=15, help="jeda antar putaran (detik)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = Settings()
    allowed_hosts = allowed_hosts_from_env()
    if not settings.database_url:
        print("DATABASE_URL belum diisi", file=sys.stderr)
        return 2
    if not allowed_hosts:
        print(
            "WEBHOOK_ALLOWED_HOSTS belum dikonfigurasi; antrean tetap tersimpan.", file=sys.stderr
        )
        return 3

    engine = get_engine(settings.database_url)
    with httpx.Client(timeout=10, follow_redirects=False) as client:
        while True:
            counts = {"sent": 0, "retry": 0, "failed": 0}
            try:
                for _ in range(100):
                    result = deliver_one(engine, client, allowed_hosts)
                    if result == "empty":
                        break
                    if result == "unconfigured":
                        return 3
                    if result in counts:
                        counts[result] += 1
            except SQLAlchemyError as exc:
                log.error("webhook db_error=%s", type(exc).__name__)
                if args.once:
                    return 1
            log.info(
                "webhook sent=%d retry=%d failed=%d",
                counts["sent"],
                counts["retry"],
                counts["failed"],
            )
            if args.once:
                return 0
            time.sleep(max(5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
