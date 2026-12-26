-- crm_guardian_enabled: off. The old command that merges double folders may not run (lane fix-crm).
--
-- WHAT: system_settings, key 'crm_guardian_enabled', from 'true' to 'false'. One row.
--
-- WHY: the owner switched the merge off on 2026-12-25. It can still take a folder for a double when it is not one. The only program that
-- reads this switch is scripts/crm_guardian_apply.py, whose --apply also refuses by itself since the same day: nothing else stops.
--
-- GUARD: the UPDATE asks for the key and for the stored value 'true', read from production on 2026-12-25 (last change 2026-04-24). A row
-- that is missing, or holds anything else, is SKIPPED with a NOTICE. The file holds no RAISE EXCEPTION, because apply-all runs it on a fresh
-- database in CI and in every deploy, where migration 129 writes 'false'.
--
-- EXPECTED: 1 row changed on the first run, 0 on the second. The section below the marker leaves the switch off: see there.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
BEGIN
    UPDATE system_settings SET
        value = 'false',
        updated_at = NOW()
    WHERE key = 'crm_guardian_enabled'
      AND value = 'true';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '510 forward: row crm_guardian_enabled skipped: it is missing or does not hold true';
    END IF;
    RAISE NOTICE '510 forward: % of 1 rows changed', n;
END
$$;

-- === ROLLBACK ===
-- The switch stays off. This file cannot tell a row it switched off from one that was already off, or that somebody switched off later: going
-- back must not switch the merge on. To switch it on again the owner changes the value by hand.
DO $$
BEGIN
    RAISE NOTICE '510 rollback: crm_guardian_enabled is left as it is';
END
$$;
