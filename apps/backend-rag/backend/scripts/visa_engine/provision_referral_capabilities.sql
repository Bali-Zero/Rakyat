-- Operator-only, after migration 462. This transaction transfers only the two
-- referral tables and routines; it neither enables collection nor changes data.
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles WHERE rolname = 'visa_ledger_owner'
          AND NOT rolcanlogin AND NOT rolsuper
    ) OR pg_has_role('backend_rag_v2', 'visa_ledger_owner', 'MEMBER')
       OR pg_has_role('visa_retention_executor', 'visa_ledger_owner', 'MEMBER') THEN
        RAISE EXCEPTION 'referral ledger owner must be a separate NOLOGIN role';
    END IF;
END;
$$;
ALTER TABLE public.visa_referral_metric_dedup OWNER TO visa_ledger_owner;
ALTER TABLE public.visa_referral_metric_buckets OWNER TO visa_ledger_owner;
ALTER FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text) OWNER TO visa_ledger_owner;
ALTER FUNCTION public.purge_visa_referral_metrics() OWNER TO visa_ledger_owner;
ALTER FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text) SECURITY DEFINER;
ALTER FUNCTION public.purge_visa_referral_metrics() SECURITY DEFINER;
REVOKE ALL ON public.visa_referral_metric_dedup, public.visa_referral_metric_buckets
    FROM backend_rag_v2, visa_retention_executor;
REVOKE ALL ON FUNCTION public.purge_visa_referral_metrics() FROM PUBLIC, backend_rag_v2;
REVOKE ALL ON FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text)
    FROM PUBLIC, visa_retention_executor;
GRANT EXECUTE ON FUNCTION public.record_visa_referral_metric(bytea, bytea, text, text) TO backend_rag_v2;
GRANT EXECUTE ON FUNCTION public.purge_visa_referral_metrics() TO visa_retention_executor;
COMMIT;
