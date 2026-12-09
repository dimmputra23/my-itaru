"""audit retention seals (ADR-0034)

Revision ID: e3c7a9b1d204
Revises: 4faf73eaf562
Create Date: 2026-12-08 09:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

ZERO = "decode(repeat('00', 32), 'hex')"
LAST_SEAL = "(SELECT through_hash FROM audit_retention_seals ORDER BY through_id DESC LIMIT 1)"

UPGRADE_SQL = f"""
CREATE TABLE audit_retention_seals (
  id bigint GENERATED ALWAYS AS IDENTITY,
  sealed_at timestamptz NOT NULL DEFAULT now(),
  cutoff timestamptz NOT NULL,
  first_id bigint NOT NULL,
  through_id bigint NOT NULL,
  row_count bigint NOT NULL,
  through_hash bytea NOT NULL,
  archive_sha256 bytea NOT NULL,
  CONSTRAINT pk_audit_retention_seals PRIMARY KEY (id),
  CONSTRAINT uq_audit_retention_seals_through_id UNIQUE (through_id),
  CONSTRAINT ck_audit_retention_seals_range CHECK (first_id <= through_id AND row_count > 0),
  CONSTRAINT ck_audit_retention_seals_through_hash_sha256 CHECK (octet_length(through_hash) = 32),
  CONSTRAINT ck_audit_retention_seals_archive_sha256 CHECK (octet_length(archive_sha256) = 32)
);

-- DELETE hanya untuk job retensi: GUC lokal transaksi + baris sudah tersegel.
-- Hak DELETE sendiri hanya dimiliki pemilik audit (runtime: SELECT/INSERT).
CREATE OR REPLACE FUNCTION audit_events_block() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' AND TG_TABLE_NAME = 'audit_events'
     AND current_setting('myitaru.audit_purge', true) = 'on'
     AND OLD.id <= (SELECT max(through_id) FROM audit_retention_seals) THEN
    RETURN OLD;
  END IF;
  RAISE EXCEPTION '% bersifat append-only (%)', TG_TABLE_NAME, TG_OP;
END
$$;

CREATE TRIGGER audit_retention_seals_no_mutation BEFORE UPDATE OR DELETE
  ON audit_retention_seals FOR EACH ROW EXECUTE FUNCTION audit_events_block();
CREATE TRIGGER audit_retention_seals_no_truncate BEFORE TRUNCATE
  ON audit_retention_seals FOR EACH STATEMENT EXECUTE FUNCTION audit_events_block();

-- Rantai berlanjut dari segel terakhir bila semua baris lama sudah dipangkas.
CREATE OR REPLACE FUNCTION audit_events_chain() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  last_hash bytea;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('audit_events_chain'));
  NEW.id := nextval('audit_events_id_seq');
  NEW.occurred_at := now();
  SELECT hash INTO last_hash FROM audit_events ORDER BY id DESC LIMIT 1;
  NEW.prev_hash := coalesce(last_hash, {LAST_SEAL}, {ZERO});
  NEW.hash := audit_event_hash(NEW.prev_hash, NEW);
  RETURN NEW;
END
$$;

-- Baris pertama yang tersisa harus menyambung ke hash segel terakhir.
CREATE OR REPLACE FUNCTION audit_verify()
RETURNS TABLE (checked bigint, first_broken_id bigint, last_id bigint, last_hash bytea)
LANGUAGE sql STABLE AS $$
  WITH c AS (
    SELECT e.id, e.hash, e.prev_hash,
           coalesce(lag(e.hash) OVER (ORDER BY e.id), {LAST_SEAL}, {ZERO}) AS expected_prev,
           audit_event_hash(e.prev_hash, e) AS recomputed
    FROM audit_events e
  )
  SELECT count(*),
         min(id) FILTER (WHERE prev_hash <> expected_prev OR hash <> recomputed),
         max(id),
         (SELECT hash FROM audit_events ORDER BY id DESC LIMIT 1)
  FROM c
$$;
"""  # noqa: S608 - konstan

DOWNGRADE_SQL = f"""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM audit_retention_seals) THEN
    RAISE EXCEPTION 'audit sudah dipangkas; downgrade akan memutus verifikasi rantai';
  END IF;
END
$$;

CREATE OR REPLACE FUNCTION audit_verify()
RETURNS TABLE (checked bigint, first_broken_id bigint, last_id bigint, last_hash bytea)
LANGUAGE sql STABLE AS $$
  WITH c AS (
    SELECT e.id, e.hash, e.prev_hash,
           coalesce(lag(e.hash) OVER (ORDER BY e.id), {ZERO}) AS expected_prev,
           audit_event_hash(e.prev_hash, e) AS recomputed
    FROM audit_events e
  )
  SELECT count(*),
         min(id) FILTER (WHERE prev_hash <> expected_prev OR hash <> recomputed),
         max(id),
         (SELECT hash FROM audit_events ORDER BY id DESC LIMIT 1)
  FROM c
$$;

CREATE OR REPLACE FUNCTION audit_events_chain() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  last_hash bytea;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('audit_events_chain'));
  NEW.id := nextval('audit_events_id_seq');
  NEW.occurred_at := now();
  SELECT hash INTO last_hash FROM audit_events ORDER BY id DESC LIMIT 1;
  NEW.prev_hash := coalesce(last_hash, {ZERO});
  NEW.hash := audit_event_hash(NEW.prev_hash, NEW);
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION audit_events_block() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_events bersifat append-only (%)', TG_OP;
END
$$;

DROP TABLE audit_retention_seals;
"""  # noqa: S608 - konstan

# revision identifiers, used by Alembic.
revision: str = "e3c7a9b1d204"
down_revision: str | Sequence[str] | None = "4faf73eaf562"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
