-- ============================================================
-- 486_retention_policy_close_guard_documents.sql
-- depends: 313
-- guard_visa_decision_retention_policy_mutation() (last redefined by 286; nothing after 286
-- touches it -- verified by git grep over migrations_v2) refuses to close a policy's
-- effective_period earlier than a row bound to it, but its strand check covers only the five
-- tables known at 286. garuda_documents (304) and garuda_practice_artifacts (313) were bound
-- to a policy by retention_policy_id later and were never added, so closing a GARUDA_DOCUMENT
-- policy before a bound document's or artifact's created_at succeeds today and strands the row
-- (finding be-garuda-finance-53). This is the 286 body, unchanged, plus one EXISTS per missing
-- table on its created_at (the column both binders anchor on, 304:79 / 313:192). Same trigger,
-- same two messages, still SECURITY INVOKER with pg_catalog-only search_path.
--
-- Ownership: production measured this function owned by the migration/runtime role (it is not
-- in the ledger-owned census test_post_d1_migrations_guard_ledger_owned_ddl.py enforces), so a
-- plain CREATE OR REPLACE -- 264/281/285/286's own shape for this same function -- cannot hit
-- "must be owner of function". A 289-style pg_has_role guard that declines would be recorded
-- APPLIED while replacing nothing, and no preflight check reads this function's body to make
-- that loud; a plain replace either happens or raises. Idempotent: applying it twice is safe.
-- Date: 2026-12-15
-- ============================================================

CREATE OR REPLACE FUNCTION public.guard_visa_decision_retention_policy_mutation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'visa_decision_retention_policies is append-only';
    END IF;
    IF (to_jsonb(OLD) - 'effective_period')
           IS DISTINCT FROM (to_jsonb(NEW) - 'effective_period')
       OR lower(OLD.effective_period) IS DISTINCT FROM lower(NEW.effective_period)
       OR upper(OLD.effective_period) IS NOT NULL
       OR upper(NEW.effective_period) IS NULL
       OR upper(NEW.effective_period) <= lower(NEW.effective_period) THEN
        RAISE EXCEPTION 'retention policy update may only close one open effective_period';
    END IF;
    IF EXISTS (
        SELECT 1
          FROM public.visa_decisions AS decision
         WHERE decision.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> decision.evaluated_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.visa_evaluate_idempotency AS replay
         WHERE replay.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> replay.reserved_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_voa_checks AS garuda_check
         WHERE garuda_check.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> garuda_check.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_magic_link_tokens AS magic_link
         WHERE magic_link.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> magic_link.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_voa_check_results AS check_result
         WHERE check_result.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> check_result.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_documents AS document
         WHERE document.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> document.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_practice_artifacts AS artifact
         WHERE artifact.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> artifact.created_at)
    ) THEN
        RAISE EXCEPTION 'retention policy close would strand an existing binding';
    END IF;
    RETURN NEW;
END;
$$;

-- === ROLLBACK ===
-- Restores the 286 body verbatim (the five-table strand check).
CREATE OR REPLACE FUNCTION public.guard_visa_decision_retention_policy_mutation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'visa_decision_retention_policies is append-only';
    END IF;
    IF (to_jsonb(OLD) - 'effective_period')
           IS DISTINCT FROM (to_jsonb(NEW) - 'effective_period')
       OR lower(OLD.effective_period) IS DISTINCT FROM lower(NEW.effective_period)
       OR upper(OLD.effective_period) IS NOT NULL
       OR upper(NEW.effective_period) IS NULL
       OR upper(NEW.effective_period) <= lower(NEW.effective_period) THEN
        RAISE EXCEPTION 'retention policy update may only close one open effective_period';
    END IF;
    IF EXISTS (
        SELECT 1
          FROM public.visa_decisions AS decision
         WHERE decision.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> decision.evaluated_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.visa_evaluate_idempotency AS replay
         WHERE replay.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> replay.reserved_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_voa_checks AS garuda_check
         WHERE garuda_check.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> garuda_check.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_magic_link_tokens AS magic_link
         WHERE magic_link.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> magic_link.created_at)
    ) OR EXISTS (
        SELECT 1
          FROM public.garuda_voa_check_results AS check_result
         WHERE check_result.retention_policy_id = OLD.id
           AND NOT (NEW.effective_period @> check_result.created_at)
    ) THEN
        RAISE EXCEPTION 'retention policy close would strand an existing binding';
    END IF;
    RETURN NEW;
END;
$$;
