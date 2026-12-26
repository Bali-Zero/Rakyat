-- practice_types: the two prices of "RPTKA only" were swapped (lane fix-visa).
--
-- WHAT: base_price of 2 rows. 12 months: 3,500,000 becomes 6,000,000. 6 months or less: 6,000,000 becomes 3,500,000.
--
-- WHY: the owner said on 2026-12-25 that the two prices are inverted. The price sheet (backend/data/bali_zero_official_prices_2026.json)
-- and its copy for the site change in the same pull request, so the two stores go on agreeing (test_price_store_reconciliation.py).
--
-- GUARD: one UPDATE per row, WHERE code and base_price IS NOT DISTINCT FROM the stored value read from production on 2026-12-25. A row
-- that is missing, or edited since, is SKIPPED with a NOTICE. No RAISE EXCEPTION: apply-all runs this file on a fresh database too.
--
-- NOT HERE: name, description, category, is_active; the price quoted on a practice that is already open (none is: five, all cancelled).
--
-- EXPECTED: 2 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- other_imta_rptka_only_12mo (id 123)
    UPDATE practice_types SET
        base_price = 6000000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_12mo'
      AND base_price IS NOT DISTINCT FROM 3500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '505 forward: row other_imta_rptka_only_12mo (id 123 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- other_imta_rptka_only_6mo_or_less (id 124)
    UPDATE practice_types SET
        base_price = 3500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_6mo_or_less'
      AND base_price IS NOT DISTINCT FROM 6000000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '505 forward: row other_imta_rptka_only_6mo_or_less (id 124 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '505 forward: % of 2 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- other_imta_rptka_only_12mo (id 123)
    UPDATE practice_types SET
        base_price = 3500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_12mo'
      AND base_price IS NOT DISTINCT FROM 6000000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '505 rollback: row other_imta_rptka_only_12mo (id 123 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- other_imta_rptka_only_6mo_or_less (id 124)
    UPDATE practice_types SET
        base_price = 6000000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_6mo_or_less'
      AND base_price IS NOT DISTINCT FROM 3500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '505 rollback: row other_imta_rptka_only_6mo_or_less (id 124 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '505 rollback: % of 2 rows changed', total;
END
$$;
