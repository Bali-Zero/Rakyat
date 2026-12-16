-- ============================================================
-- 485_garuda_check_results_purge_grants.sql
-- depends: 300
-- purge_garuda_voa_check_results (286) is SECURITY DEFINER and, since 300, owned by
-- visa_ledger_owner. It runs SELECT ... FOR UPDATE SKIP LOCKED and DELETE on
-- garuda_voa_check_results, a table the runtime role owns, and no migration granted
-- visa_ledger_owner anything on it, so the first expired row fails with permission denied.
-- This grants SELECT, UPDATE (the row lock of FOR UPDATE) and DELETE; no INSERT, no TRUNCATE.
-- garuda_voa_checks is left out: 281's delete guard requires current_user = table owner and
-- still refuses the purge, so a grant there would be a privilege with no working consumer.
-- Consumer: purge_garuda_voa_check_results and its operator/scheduler caller.
-- Idempotent. Role or table absent (CI applies migrations_v2 to an empty schema): NOTICE, skip.
-- A GRANT the session cannot make raises by itself; the closing check catches a partial one.
-- Date: 2026-12-15
-- ============================================================

SET LOCAL lock_timeout = '5s';

DO $garuda_485_purge_grants$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'visa_ledger_owner') THEN
        RAISE NOTICE 'Migration 485: role visa_ledger_owner absent; skipping (same as 281/286/300).';
        RETURN;
    END IF;
    IF pg_catalog.to_regclass('public.garuda_voa_check_results') IS NULL THEN
        RAISE NOTICE 'Migration 485: public.garuda_voa_check_results absent; skipping (CI/fresh schema).';
        RETURN;
    END IF;

    GRANT SELECT, UPDATE, DELETE ON TABLE public.garuda_voa_check_results TO visa_ledger_owner;

    -- A role holding some privilege without grant option gets only a WARNING, not an error.
    IF NOT (pg_catalog.has_table_privilege('visa_ledger_owner', 'public.garuda_voa_check_results', 'SELECT')
        AND pg_catalog.has_table_privilege('visa_ledger_owner', 'public.garuda_voa_check_results', 'UPDATE')
        AND pg_catalog.has_table_privilege('visa_ledger_owner', 'public.garuda_voa_check_results', 'DELETE'))
    THEN
        RAISE EXCEPTION 'Migration 485: visa_ledger_owner still lacks SELECT, UPDATE or DELETE on public.garuda_voa_check_results; re-apply as the table owner or a superuser';
    END IF;
END;
$garuda_485_purge_grants$;

-- === ROLLBACK ===

DO $garuda_485_purge_grants_rollback$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'visa_ledger_owner') THEN
        RAISE NOTICE 'Migration 485 rollback: role visa_ledger_owner absent; nothing to revoke.';
        RETURN;
    END IF;
    IF pg_catalog.to_regclass('public.garuda_voa_check_results') IS NULL THEN
        RAISE NOTICE 'Migration 485 rollback: public.garuda_voa_check_results absent; skipping.';
        RETURN;
    END IF;

    REVOKE SELECT, UPDATE, DELETE ON TABLE public.garuda_voa_check_results FROM visa_ledger_owner;
END;
$garuda_485_purge_grants_rollback$;
