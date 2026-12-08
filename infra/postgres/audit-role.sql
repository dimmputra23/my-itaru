\set ON_ERROR_STOP on

SELECT :'migration_role' <> :'runtime_role' AS roles_are_distinct \gset
\if :roles_are_distinct
\else
\echo 'migration_role and runtime_role must be different roles'
\quit 3
\endif

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'myitaru_audit_owner') THEN
        CREATE ROLE myitaru_audit_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB
            NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'myitaru_audit_writer') THEN
        CREATE ROLE myitaru_audit_writer NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB
            NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

ALTER ROLE myitaru_audit_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB
    NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE myitaru_audit_writer NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB
    NOCREATEROLE NOREPLICATION NOBYPASSRLS;

ALTER TABLE public.audit_events OWNER TO myitaru_audit_owner;
ALTER SEQUENCE public.audit_events_id_seq OWNER TO myitaru_audit_owner;
ALTER TABLE public.audit_retention_seals OWNER TO myitaru_audit_owner;
ALTER FUNCTION public.audit_event_hash(bytea, public.audit_events)
    OWNER TO myitaru_audit_owner;
ALTER FUNCTION public.audit_events_chain() OWNER TO myitaru_audit_owner;
ALTER FUNCTION public.audit_events_block() OWNER TO myitaru_audit_owner;
ALTER FUNCTION public.audit_verify() OWNER TO myitaru_audit_owner;

REVOKE ALL ON TABLE public.audit_events FROM PUBLIC;
REVOKE ALL ON TABLE public.audit_retention_seals FROM PUBLIC;
REVOKE ALL ON TABLE public.audit_retention_seals FROM myitaru_audit_writer;
REVOKE ALL ON TABLE public.audit_retention_seals FROM :"runtime_role";
REVOKE ALL ON SEQUENCE public.audit_events_id_seq FROM PUBLIC;
REVOKE ALL ON TABLE public.audit_events FROM myitaru_audit_writer;
REVOKE ALL ON SEQUENCE public.audit_events_id_seq FROM myitaru_audit_writer;
REVOKE ALL ON TABLE public.audit_events FROM :"runtime_role";
REVOKE ALL ON SEQUENCE public.audit_events_id_seq FROM :"runtime_role";
SELECT EXISTS (
    SELECT 1
    FROM pg_auth_members AS membership
    JOIN pg_roles AS granted_role ON granted_role.oid = membership.roleid
    JOIN pg_roles AS member_role ON member_role.oid = membership.member
    WHERE granted_role.rolname = 'myitaru_audit_owner'
      AND member_role.rolname = :'runtime_role'
) AS runtime_is_audit_owner_member \gset
\if :runtime_is_audit_owner_member
REVOKE myitaru_audit_owner FROM :"runtime_role";
\endif
REVOKE ALL ON FUNCTION public.audit_event_hash(bytea, public.audit_events) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.audit_events_chain() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.audit_events_block() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.audit_verify() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.audit_event_hash(bytea, public.audit_events)
    FROM myitaru_audit_writer;
REVOKE ALL ON FUNCTION public.audit_events_chain() FROM myitaru_audit_writer;
REVOKE ALL ON FUNCTION public.audit_events_block() FROM myitaru_audit_writer;
REVOKE ALL ON FUNCTION public.audit_verify() FROM myitaru_audit_writer;

SELECT EXISTS (
    SELECT 1
    FROM pg_auth_members AS membership
    JOIN pg_roles AS granted_role ON granted_role.oid = membership.roleid
    JOIN pg_roles AS member_role ON member_role.oid = membership.member
    WHERE granted_role.rolname = 'myitaru_audit_writer'
      AND member_role.rolname = :'runtime_role'
      AND membership.admin_option
) AS runtime_has_writer_admin_option \gset
\if :runtime_has_writer_admin_option
REVOKE ADMIN OPTION FOR myitaru_audit_writer FROM :"runtime_role";
\endif

GRANT USAGE ON SCHEMA public TO myitaru_audit_writer;
GRANT SELECT, INSERT ON TABLE public.audit_events TO myitaru_audit_writer;
-- Trigger rantai & verifier membaca hash segel retensi (ADR-0034).
GRANT SELECT ON TABLE public.audit_retention_seals TO myitaru_audit_writer;
GRANT USAGE ON SEQUENCE public.audit_events_id_seq TO myitaru_audit_writer;
GRANT EXECUTE ON FUNCTION public.audit_event_hash(bytea, public.audit_events)
    TO myitaru_audit_writer;
GRANT EXECUTE ON FUNCTION public.audit_events_chain() TO myitaru_audit_writer;
GRANT EXECUTE ON FUNCTION public.audit_events_block() TO myitaru_audit_writer;
GRANT EXECUTE ON FUNCTION public.audit_verify() TO myitaru_audit_writer;

GRANT myitaru_audit_owner TO :"migration_role";
GRANT myitaru_audit_writer TO :"runtime_role";

SELECT
    has_table_privilege(:'runtime_role', 'public.audit_events', 'SELECT')
    AND has_table_privilege(:'runtime_role', 'public.audit_events', 'INSERT')
    AND NOT has_table_privilege(:'runtime_role', 'public.audit_events', 'UPDATE')
    AND NOT has_table_privilege(:'runtime_role', 'public.audit_events', 'DELETE')
    AND NOT has_table_privilege(:'runtime_role', 'public.audit_events', 'TRUNCATE')
    AND has_table_privilege(:'runtime_role', 'public.audit_retention_seals', 'SELECT')
    AND NOT has_table_privilege(
        :'runtime_role', 'public.audit_retention_seals', 'INSERT,UPDATE,DELETE,TRUNCATE'
    )
    AND has_sequence_privilege(
        :'runtime_role', 'public.audit_events_id_seq', 'USAGE'
    )
    AND NOT has_sequence_privilege(
        :'runtime_role', 'public.audit_events_id_seq', 'SELECT'
    )
    AND NOT has_sequence_privilege(
        :'runtime_role', 'public.audit_events_id_seq', 'UPDATE'
    ) AS audit_writer_acl_ok \gset
\if :audit_writer_acl_ok
\else
\echo 'runtime_role has privileges beyond audit SELECT/INSERT and sequence USAGE'
\quit 3
\endif

COMMIT;
