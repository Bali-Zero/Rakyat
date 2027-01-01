-- practice_types and visa_types: the owner's 2027 price list, in force from 2027-01-01.
--
-- WHAT: 6 rows of practice_types (base_price) and 1 row of visa_types (E23, cost_visa).
--   kitas_working_offshore   34.500.000 -> 36.500.000 IDR
--   kitas_working_extend     31.500.000 -> 33.500.000 IDR
--   kitas_working_onshore    36.500.000 -> 38.500.000 IDR
--   kitas_freelance_offshore 25.800.000 -> 26.500.000 IDR
--   kitas_freelance_onshore  27.500.000 -> 28.500.000 IDR
--   ext_d12                   3.750.000 ->  3.500.000 IDR
--   visa_types E23 cost_visa '25.800.000 - 36.500.000 IDR' -> '26.500.000 - 38.500.000 IDR'
--
-- WHY: the price sheet (bali_zero_official_prices_2026.json, rows verified 2026-12-31) says the new figures.
--
-- GUARD: one UPDATE per row, WHERE code and the changed column IS NOT DISTINCT FROM its stored value (the value the applied
-- migrations left). A row that is missing, or edited since, is SKIPPED with a NOTICE. The file holds no RAISE EXCEPTION, because
-- apply-all runs it on a fresh database in CI and in every deploy.
--
-- EXPECTED: 7 updates on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    UPDATE practice_types SET
        base_price = 36500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_offshore'
      AND base_price IS NOT DISTINCT FROM 34500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row kitas_working_offshore skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 33500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_extend'
      AND base_price IS NOT DISTINCT FROM 31500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row kitas_working_extend skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 38500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_onshore'
      AND base_price IS NOT DISTINCT FROM 36500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row kitas_working_onshore skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 26500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_freelance_offshore'
      AND base_price IS NOT DISTINCT FROM 25800000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row kitas_freelance_offshore skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 28500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_freelance_onshore'
      AND base_price IS NOT DISTINCT FROM 27500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row kitas_freelance_onshore skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 3500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'ext_d12'
      AND base_price IS NOT DISTINCT FROM 3750000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row ext_d12 skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    UPDATE visa_types SET
        cost_visa = '26.500.000 - 38.500.000 IDR',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND cost_visa IS NOT DISTINCT FROM '25.800.000 - 36.500.000 IDR';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 forward: row E23 skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '512 forward: % of 7 rows changed', total;
END
$$;

-- === ROLLBACK ===
DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    UPDATE practice_types SET
        base_price = 34500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_offshore'
      AND base_price IS NOT DISTINCT FROM 36500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row kitas_working_offshore skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 31500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_extend'
      AND base_price IS NOT DISTINCT FROM 33500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row kitas_working_extend skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 36500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_working_onshore'
      AND base_price IS NOT DISTINCT FROM 38500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row kitas_working_onshore skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 25800000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_freelance_offshore'
      AND base_price IS NOT DISTINCT FROM 26500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row kitas_freelance_offshore skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 27500000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'kitas_freelance_onshore'
      AND base_price IS NOT DISTINCT FROM 28500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row kitas_freelance_onshore skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE practice_types SET
        base_price = 3750000,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'ext_d12'
      AND base_price IS NOT DISTINCT FROM 3500000;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row ext_d12 skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    UPDATE visa_types SET
        cost_visa = '25.800.000 - 36.500.000 IDR',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND cost_visa IS NOT DISTINCT FROM '26.500.000 - 38.500.000 IDR';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '512 rollback: row E23 skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '512 rollback: % of 7 rows changed', total;
END
$$;
