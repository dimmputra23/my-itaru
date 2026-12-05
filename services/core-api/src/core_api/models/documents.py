"""Registry dokumen ber-QR (ADR-0010-b). Tanpa PHI; baris tidak dihapus, hanya dicabut."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from core_api.db import Base


class DocumentRegistry(Base):
    __tablename__ = "document_registry"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    doc_type: Mapped[str] = mapped_column(String(64))
    doc_number: Mapped[str] = mapped_column(String(128))
    content_sha256: Mapped[bytes] = mapped_column(LargeBinary)
    key_id: Mapped[str] = mapped_column(String(32))
    issued_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    revoked_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("uq_document_registry_type_number", "doc_type", "doc_number", unique=True),
        Index("ix_document_registry_issued_by", "issued_by"),
        Index("ix_document_registry_revoked_by", "revoked_by"),
        CheckConstraint("doc_type ~ '^[a-z0-9_]+$'", name="doc_type_format"),
        CheckConstraint("length(btrim(doc_number)) > 0", name="doc_number_required"),
        CheckConstraint("octet_length(content_sha256) = 32", name="content_sha256_len"),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by IS NULL AND revoked_reason IS NULL) OR "
            "(revoked_at IS NOT NULL AND revoked_by IS NOT NULL "
            "AND length(btrim(revoked_reason)) > 0)",
            name="revocation_complete",
        ),
    )
