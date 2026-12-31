-- accounting_split_lists: the confidential price and split list the accountant works from.
--
-- WHAT: one row per SAVED list (a date it is valid from, two display labels, the rows as JSON). Saving never
-- updates or deletes: a correction is a new row with the same valid_from, and the newest one wins. So the table is
-- its own history.
--
-- NO AMOUNT IS IN THIS FILE OR ANYWHERE IN THE REPOSITORY, which is public: the owner saves the list through
-- POST /api/crm/accounting/splits. The shape of `rows` is SplitRow in services/accounting/split_lists.py.
--
-- WHO READS IT: the application role only. The default privileges of this database hand every new table to the
-- reporting and staff roles, so the block below takes back whatever was inherited, by reading the table's own ACL
-- (the pattern of migration 462), and the last block refuses to finish while any other role can still read it.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

CREATE TABLE IF NOT EXISTS public.accounting_split_lists (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    valid_from DATE NOT NULL,
    partner_label TEXT NOT NULL CHECK (length(btrim(partner_label)) BETWEEN 1 AND 60),
    reseller_label TEXT NOT NULL CHECK (length(btrim(reseller_label)) BETWEEN 1 AND 60),
    rows JSONB NOT NULL CHECK (jsonb_typeof(rows) = 'array'),
    saved_by TEXT NOT NULL,
    saved_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_accounting_split_lists_valid_from
    ON public.accounting_split_lists (valid_from, id DESC);

DO $$
DECLARE
    acl record;
BEGIN
    FOR acl IN
        SELECT DISTINCT x.grantee::regrole::text AS grantee
        FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x
        WHERE c.oid = 'public.accounting_split_lists'::regclass
          AND x.grantee NOT IN (0, c.relowner)
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.accounting_split_lists FROM %s', acl.grantee);
    END LOOP;
END;
$$;
REVOKE ALL ON TABLE public.accounting_split_lists FROM PUBLIC;
DO $$
BEGIN
    IF to_regrole('backend_rag_v2') IS NOT NULL THEN
        GRANT SELECT, INSERT ON TABLE public.accounting_split_lists TO backend_rag_v2;
    END IF;
END;
$$;

DO $$
DECLARE
    reader text;
BEGIN
    SELECT x.grantee::regrole::text INTO reader
    FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) x
    WHERE c.oid = 'public.accounting_split_lists'::regclass
      AND x.grantee <> c.relowner
      AND x.grantee IS DISTINCT FROM to_regrole('backend_rag_v2')::oid
    LIMIT 1;
    IF reader IS NOT NULL THEN
        RAISE EXCEPTION 'migration 513: % can still use accounting_split_lists', reader;
    END IF;
END;
$$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS public.accounting_split_lists;
