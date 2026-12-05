import logging
from functools import lru_cache
from typing import Literal

from sqlalchemy import Engine, MetaData, create_engine, text
from sqlalchemy.orm import DeclarativeBase

logger = logging.getLogger(__name__)

# Nama constraint deterministik agar migrasi Alembic stabil.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


@lru_cache
def get_engine(url: str) -> Engine:
    connect_args = {"connect_timeout": 2} if url.startswith("postgresql") else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def ping(url: str) -> Literal["ok", "unconfigured", "error"]:
    """Cek koneksi nyata. Error hanya mencatat nama kelas; URL berisi password tidak di-log."""
    if not url:
        return "unconfigured"
    try:
        with get_engine(url).connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - health check wajib melaporkan, bukan crash
        logger.warning("database ping gagal: %s", type(exc).__name__)
        return "error"
    return "ok"
