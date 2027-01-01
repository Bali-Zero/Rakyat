-- practice_types: the EPO (Exit Permit Only) price of the owner's 2027 list, in force from 2027-01-01.
--
-- WHAT: 1 row of practice_types (base_price): other_epo 700.000 -> 800.000 IDR.
--
-- WHY: the price sheet (bali_zero_official_prices_2026.json, row verified 2026-12-31) says the new figure.
--
-- GUARD: WHERE code and base_price IS NOT DISTINCT FROM its stored value. A row that is missing, or edited since, is SKIPPED with a
-- NOTICE. The file holds no RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- EXPECTED: 1 update on the first run, 0 on the second. Undo: the section below the marker, guarded on the new value.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
BEGIN
    UPDATE practice_types SET
        base_price = 800000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_epo'
      AND base_price IS NOT DISTINCT FROM 700000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '514 forward: row other_epo skipped: it is missing or does not hold the expected old value';
    END IF;
    RAISE NOTICE '514 forward: % of 1 rows changed', n;
END
$$;

-- === ROLLBACK ===
DO $$
DECLARE
    n integer;
BEGIN
    UPDATE practice_types SET
        base_price = 700000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_epo'
      AND base_price IS NOT DISTINCT FROM 800000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '514 rollback: row other_epo skipped: it is missing or does not hold the expected new value';
    END IF;
    RAISE NOTICE '514 rollback: % of 1 rows changed', n;
END
$$;
