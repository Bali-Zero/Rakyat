-- privacy_requests: what a person asks about their own data, who answers, and by when (PP 33/2026, Art. 20-25).
--
-- WHAT: one row per request (from the website form or the client portal) and one row per step in
-- privacy_request_events. A step is never changed and nothing is deleted: in production the application role OWNS
-- these tables, so a grant would not stop it, and a trigger does. How long requests are kept is the owner's
-- decision, still open; the migration that carries it will change the trigger.
--
-- client_id on a website request is a SUGGESTION (one client with that e-mail or phone), never a proof of identity:
-- identity_checked_at is. The constraint below refuses to close a request as done without it.
--
-- WHO READS IT: the application role only. The default privileges of this database hand every new table to the
-- reporting and staff roles, so the block below takes back whatever was inherited, as migration 513 does, and the
-- last block refuses to finish while any other role can still use the tables.

-- SET LOCAL: this migration only. The runner sets its own lock_timeout for each attempt and tries again.
SET LOCAL statement_timeout = '60s';

CREATE TABLE IF NOT EXISTS public.privacy_requests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL CHECK (source IN ('website', 'portal')),
    kind TEXT NOT NULL CHECK (
        kind IN ('access', 'copy', 'correct', 'delete', 'withdraw_consent', 'restrict', 'object', 'other')
    ),
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    language TEXT NOT NULL DEFAULT 'en',
    on_behalf_of TEXT NOT NULL DEFAULT 'self' CHECK (on_behalf_of IN ('self', 'child', 'represented')),
    details TEXT NOT NULL,
    client_id INTEGER REFERENCES public.clients(id) ON DELETE SET NULL,
    assigned_to TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received', 'in_progress', 'done', 'refused')),
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    due_at TIMESTAMPTZ NOT NULL,
    identity_checked_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    CONSTRAINT privacy_requests_contact CHECK (email IS NOT NULL OR phone IS NOT NULL OR source = 'portal'),
    CONSTRAINT privacy_requests_closed CHECK ((closed_at IS NOT NULL) = (status IN ('done', 'refused'))),
    CONSTRAINT privacy_requests_identity CHECK (status <> 'done' OR identity_checked_at IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_privacy_requests_open
    ON public.privacy_requests (due_at) WHERE closed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_privacy_requests_client
    ON public.privacy_requests (client_id);

CREATE TABLE IF NOT EXISTS public.privacy_request_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id BIGINT NOT NULL REFERENCES public.privacy_requests(id),
    at TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor TEXT NOT NULL,
    what TEXT NOT NULL,
    note TEXT
);

CREATE INDEX IF NOT EXISTS idx_privacy_request_events_request
    ON public.privacy_request_events (request_id, id);

CREATE OR REPLACE FUNCTION public.privacy_requests_are_kept() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION '% on % is not allowed: what people asked about their data is kept', TG_OP, TG_TABLE_NAME;
END;
$$;
CREATE OR REPLACE TRIGGER trg_privacy_requests_kept BEFORE DELETE OR TRUNCATE ON public.privacy_requests
    FOR EACH STATEMENT EXECUTE FUNCTION public.privacy_requests_are_kept();
CREATE OR REPLACE TRIGGER trg_privacy_request_events_kept
    BEFORE UPDATE OR DELETE OR TRUNCATE ON public.privacy_request_events
    FOR EACH STATEMENT EXECUTE FUNCTION public.privacy_requests_are_kept();

DO $$
DECLARE
    acl record;
BEGIN
    FOR acl IN
        SELECT DISTINCT c.oid::regclass::text AS tbl, x.grantee::regrole::text AS grantee
        FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x
        WHERE c.oid IN ('public.privacy_requests'::regclass, 'public.privacy_request_events'::regclass)
          AND x.grantee NOT IN (0, c.relowner)
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE %s FROM %s', acl.tbl, acl.grantee);
    END LOOP;
END;
$$;
REVOKE ALL ON TABLE public.privacy_requests, public.privacy_request_events FROM PUBLIC;
DO $$
BEGIN
    IF to_regrole('backend_rag_v2') IS NOT NULL THEN
        GRANT SELECT, INSERT, UPDATE ON TABLE public.privacy_requests TO backend_rag_v2;
        GRANT SELECT, INSERT ON TABLE public.privacy_request_events TO backend_rag_v2;
    END IF;
END;
$$;

DO $$
DECLARE
    reader text;
BEGIN
    SELECT x.grantee::regrole::text INTO reader
    FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x
    WHERE c.oid IN ('public.privacy_requests'::regclass, 'public.privacy_request_events'::regclass)
      AND x.grantee <> c.relowner
      AND x.grantee IS DISTINCT FROM to_regrole('backend_rag_v2')::oid
    LIMIT 1;
    IF reader IS NOT NULL THEN
        RAISE EXCEPTION 'migration 515: % can still use the privacy request tables', reader;
    END IF;
END;
$$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS public.privacy_request_events;
DROP TABLE IF EXISTS public.privacy_requests;
DROP FUNCTION IF EXISTS public.privacy_requests_are_kept();
