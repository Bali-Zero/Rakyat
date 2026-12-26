-- visa_types: a stay on D7 is 30 days per entry, not 60 (lane fix-visa).
--
-- WHAT: duration and benefits, on 1 row (D7). "60 days per entry" becomes "30 days per entry" and "Max 60 days per visit" becomes
-- "Max 30 days per visit"; the other words of both columns stay. last_updated is touched.
--
-- WHY: a client who trusts the 60 days overstays by 30. Migration 503 also sends the readers of D7A and D7B to this row.
--
-- SOURCE: https://www.imigrasi.go.id/id/detail-visa/d7-visa-kunjungan-penampilan-seni-dan-budaya, read on 2026-12-25: "izin tinggal
-- maksimal 30 hari setiap kedatangan". The verified sheet of the row (law_card, initial_stay_days = 30) says the same. The public route
-- serves duration and benefits of a multiple-entry row as stored (knowledge_visa.py), so the stored change is the served one.
--
-- GUARD: one UPDATE, WHERE code = 'D7' (the primary key of production is in the comment) and both columns IS NOT DISTINCT FROM their
-- stored values, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. The file holds
-- no RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- NOT HERE: the validity of the visa, the activities, the processing time and the price of D7; no other row.
--
-- EXPECTED: 1 row changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- D7 (id 219)
    UPDATE visa_types SET
        duration = '30 days per entry (1/2 year validity)',
        benefits = ARRAY['Multiple entries for arts performances', 'Max 30 days per visit']::text[],
        last_updated = now()
    WHERE code = 'D7'
      AND duration IS NOT DISTINCT FROM '60 days per entry (1/2 year validity)'
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for arts performances', 'Max 60 days per visit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '504 forward: row D7 (id 219 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '504 forward: % of 1 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- D7 (id 219)
    UPDATE visa_types SET
        duration = '60 days per entry (1/2 year validity)',
        benefits = ARRAY['Multiple entries for arts performances', 'Max 60 days per visit']::text[],
        last_updated = now()
    WHERE code = 'D7'
      AND duration IS NOT DISTINCT FROM '30 days per entry (1/2 year validity)'
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for arts performances', 'Max 30 days per visit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '504 rollback: row D7 (id 219 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '504 rollback: % of 1 rows changed', total;
END
$$;
