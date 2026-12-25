-- visa_types: D7A, D7B, D8A and D8B are not current visas (lane fix-visa).
--
-- WHAT: 4 rows are kept and marked retired, after the precedent of E28G (migration_128_fix_e28_family_rows.py). On each: name and
-- requirements say that the code is not a current visa and point to D7 or D8; metadata keeps its keys and gains name_id,
-- retired, replaced_by and retired_reason; restrictions, allowed_activities and benefits become empty; processing_time_normal becomes
-- NULL; duration and cost_visa say "Not applicable".
-- last_updated is touched on a changed row.
--
-- "NOT APPLICABLE" AS ON E28G: duration, cost_visa.
-- EMPTIED AS ON E28G: restrictions, allowed_activities, benefits, processing_time_normal. Migration 128 also emptied
-- processing_time_express, extensions, total_stay, process_steps and tips: the public route already serves them empty on these 4
-- rows, so they are not written.
--
-- WHY: the four codes are not in the official classification of visas and their rows carry texts of other visas
-- ("Government duties", "Transit purposes only", "Officials only").
--
-- SOURCE: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025 on the classification of visas: none of the
-- four codes occurs in it, nor in the site map of the Immigration website.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and every written column IS NOT
-- DISTINCT FROM its stored value, read from the public route on 2026-12-25. A row that is missing, or edited since, is SKIPPED as
-- a whole with a NOTICE naming its code and the others still change. The file holds no RAISE EXCEPTION, because apply-all runs it
-- on a fresh database in CI and in every deploy.
--
-- NOT HERE: renewable (already false) and category of the four rows; the rows D7 and D8; no other row.
--
-- EXPECTED: 4 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- D7A (id 220)
    UPDATE visa_types SET
        name = 'D7A - Not a current visa (see D7)',
        requirements = ARRAY['D7A is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D7.']::text[],
        restrictions = ARRAY[]::text[],
        allowed_activities = ARRAY[]::text[],
        benefits = ARRAY[]::text[],
        processing_time_normal = NULL,
        duration = 'Not applicable',
        cost_visa = 'Not applicable',
        metadata = '{"series": "D", "purpose": "Music Performance", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D7)", "retired": true, "replaced_by": ["D7"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb,
        last_updated = now()
    WHERE code = 'D7A'
      AND name IS NOT DISTINCT FROM 'D7A - Music Performance (Multiple Entry)'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid 6 months', 'Impresario contract']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Officials only', 'Official invitation required']::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple official visits (variant A)', 'Government duties']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for music tours', 'Compensation allowed']::text[]
      AND processing_time_normal IS NOT DISTINCT FROM '7-10 days'
      AND duration IS NOT DISTINCT FROM '60 days per entry (1/2 year validity)'
      AND cost_visa IS NOT DISTINCT FROM 'Contact for quote'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Music Performance", "entry_type": "Multiple"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 forward: row D7A (id 220 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D7B (id 221)
    UPDATE visa_types SET
        name = 'D7B - Not a current visa (see D7)',
        requirements = ARRAY['D7B is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D7.']::text[],
        restrictions = ARRAY[]::text[],
        allowed_activities = ARRAY[]::text[],
        benefits = ARRAY[]::text[],
        processing_time_normal = NULL,
        duration = 'Not applicable',
        cost_visa = 'Not applicable',
        metadata = '{"series": "D", "purpose": "Music Crew", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D7)", "retired": true, "replaced_by": ["D7"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb,
        last_updated = now()
    WHERE code = 'D7B'
      AND name IS NOT DISTINCT FROM 'D7B - Music Performance Crew (Multiple Entry)'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid 6 months', 'Crew status proof']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Officials only', 'Official invitation required']::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple official visits (variant B)', 'Government duties']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for touring crew', 'Max 60 days per visit']::text[]
      AND processing_time_normal IS NOT DISTINCT FROM '7-10 days'
      AND duration IS NOT DISTINCT FROM '60 days per entry (1/2 year validity)'
      AND cost_visa IS NOT DISTINCT FROM 'Contact for quote'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Music Crew", "entry_type": "Multiple"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 forward: row D7B (id 221 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D8A (id 223)
    UPDATE visa_types SET
        name = 'D8A - Not a current visa (see D8)',
        requirements = ARRAY['D8A is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D8.']::text[],
        restrictions = ARRAY[]::text[],
        allowed_activities = ARRAY[]::text[],
        benefits = ARRAY[]::text[],
        processing_time_normal = NULL,
        duration = 'Not applicable',
        cost_visa = 'Not applicable',
        metadata = '{"series": "D", "purpose": "Athletes", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D8)", "retired": true, "replaced_by": ["D8"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb,
        last_updated = now()
    WHERE code = 'D8A'
      AND name IS NOT DISTINCT FROM 'D8A - Athletes (Multiple Entry)'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid 6 months', 'Sports federation letter']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Transit purposes only', 'Limited stay per visit']::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple transit visits (variant A)', 'Transit through Indonesia']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for competitions', 'Prizes allowed']::text[]
      AND processing_time_normal IS NOT DISTINCT FROM '7-10 days'
      AND duration IS NOT DISTINCT FROM '60 days per entry (1/2 year validity)'
      AND cost_visa IS NOT DISTINCT FROM 'Contact for quote'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Athletes", "entry_type": "Multiple"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 forward: row D8A (id 223 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D8B (id 224)
    UPDATE visa_types SET
        name = 'D8B - Not a current visa (see D8)',
        requirements = ARRAY['D8B is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D8.']::text[],
        restrictions = ARRAY[]::text[],
        allowed_activities = ARRAY[]::text[],
        benefits = ARRAY[]::text[],
        processing_time_normal = NULL,
        duration = 'Not applicable',
        cost_visa = 'Not applicable',
        metadata = '{"series": "D", "purpose": "Sports Officials", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D8)", "retired": true, "replaced_by": ["D8"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb,
        last_updated = now()
    WHERE code = 'D8B'
      AND name IS NOT DISTINCT FROM 'D8B - Sports Officials (Multiple Entry)'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid 6 months', 'Official credentials']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Transit purposes only', 'Limited stay per visit']::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple transit visits (variant B)', 'Transit through Indonesia']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Multiple entries for officiating', 'Max 60 days per visit']::text[]
      AND processing_time_normal IS NOT DISTINCT FROM '7-10 days'
      AND duration IS NOT DISTINCT FROM '60 days per entry (1/2 year validity)'
      AND cost_visa IS NOT DISTINCT FROM 'Contact for quote'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Sports Officials", "entry_type": "Multiple"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 forward: row D8B (id 224 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '503 forward: % of 4 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- D7A (id 220)
    UPDATE visa_types SET
        name = 'D7A - Music Performance (Multiple Entry)',
        requirements = ARRAY['Passport valid 6 months', 'Impresario contract']::text[],
        restrictions = ARRAY['Officials only', 'Official invitation required']::text[],
        allowed_activities = ARRAY['Multiple official visits (variant A)', 'Government duties']::text[],
        benefits = ARRAY['Multiple entries for music tours', 'Compensation allowed']::text[],
        processing_time_normal = '7-10 days',
        duration = '60 days per entry (1/2 year validity)',
        cost_visa = 'Contact for quote',
        metadata = '{"series": "D", "purpose": "Music Performance", "entry_type": "Multiple"}'::jsonb,
        last_updated = now()
    WHERE code = 'D7A'
      AND name IS NOT DISTINCT FROM 'D7A - Not a current visa (see D7)'
      AND requirements IS NOT DISTINCT FROM ARRAY['D7A is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D7.']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY[]::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY[]::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY[]::text[]
      AND processing_time_normal IS NOT DISTINCT FROM NULL
      AND duration IS NOT DISTINCT FROM 'Not applicable'
      AND cost_visa IS NOT DISTINCT FROM 'Not applicable'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Music Performance", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D7)", "retired": true, "replaced_by": ["D7"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 rollback: row D7A (id 220 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D7B (id 221)
    UPDATE visa_types SET
        name = 'D7B - Music Performance Crew (Multiple Entry)',
        requirements = ARRAY['Passport valid 6 months', 'Crew status proof']::text[],
        restrictions = ARRAY['Officials only', 'Official invitation required']::text[],
        allowed_activities = ARRAY['Multiple official visits (variant B)', 'Government duties']::text[],
        benefits = ARRAY['Multiple entries for touring crew', 'Max 60 days per visit']::text[],
        processing_time_normal = '7-10 days',
        duration = '60 days per entry (1/2 year validity)',
        cost_visa = 'Contact for quote',
        metadata = '{"series": "D", "purpose": "Music Crew", "entry_type": "Multiple"}'::jsonb,
        last_updated = now()
    WHERE code = 'D7B'
      AND name IS NOT DISTINCT FROM 'D7B - Not a current visa (see D7)'
      AND requirements IS NOT DISTINCT FROM ARRAY['D7B is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D7.']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY[]::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY[]::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY[]::text[]
      AND processing_time_normal IS NOT DISTINCT FROM NULL
      AND duration IS NOT DISTINCT FROM 'Not applicable'
      AND cost_visa IS NOT DISTINCT FROM 'Not applicable'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Music Crew", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D7)", "retired": true, "replaced_by": ["D7"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 rollback: row D7B (id 221 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D8A (id 223)
    UPDATE visa_types SET
        name = 'D8A - Athletes (Multiple Entry)',
        requirements = ARRAY['Passport valid 6 months', 'Sports federation letter']::text[],
        restrictions = ARRAY['Transit purposes only', 'Limited stay per visit']::text[],
        allowed_activities = ARRAY['Multiple transit visits (variant A)', 'Transit through Indonesia']::text[],
        benefits = ARRAY['Multiple entries for competitions', 'Prizes allowed']::text[],
        processing_time_normal = '7-10 days',
        duration = '60 days per entry (1/2 year validity)',
        cost_visa = 'Contact for quote',
        metadata = '{"series": "D", "purpose": "Athletes", "entry_type": "Multiple"}'::jsonb,
        last_updated = now()
    WHERE code = 'D8A'
      AND name IS NOT DISTINCT FROM 'D8A - Not a current visa (see D8)'
      AND requirements IS NOT DISTINCT FROM ARRAY['D8A is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D8.']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY[]::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY[]::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY[]::text[]
      AND processing_time_normal IS NOT DISTINCT FROM NULL
      AND duration IS NOT DISTINCT FROM 'Not applicable'
      AND cost_visa IS NOT DISTINCT FROM 'Not applicable'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Athletes", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D8)", "retired": true, "replaced_by": ["D8"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 rollback: row D8A (id 223 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D8B (id 224)
    UPDATE visa_types SET
        name = 'D8B - Sports Officials (Multiple Entry)',
        requirements = ARRAY['Passport valid 6 months', 'Official credentials']::text[],
        restrictions = ARRAY['Transit purposes only', 'Limited stay per visit']::text[],
        allowed_activities = ARRAY['Multiple transit visits (variant B)', 'Transit through Indonesia']::text[],
        benefits = ARRAY['Multiple entries for officiating', 'Max 60 days per visit']::text[],
        processing_time_normal = '7-10 days',
        duration = '60 days per entry (1/2 year validity)',
        cost_visa = 'Contact for quote',
        metadata = '{"series": "D", "purpose": "Sports Officials", "entry_type": "Multiple"}'::jsonb,
        last_updated = now()
    WHERE code = 'D8B'
      AND name IS NOT DISTINCT FROM 'D8B - Not a current visa (see D8)'
      AND requirements IS NOT DISTINCT FROM ARRAY['D8B is not a current visa: it is not in the official classification of visas (M.IP-08.GR.01.01 of 2 May 2025). See D8.']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY[]::text[]
      AND allowed_activities IS NOT DISTINCT FROM ARRAY[]::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY[]::text[]
      AND processing_time_normal IS NOT DISTINCT FROM NULL
      AND duration IS NOT DISTINCT FROM 'Not applicable'
      AND cost_visa IS NOT DISTINCT FROM 'Not applicable'
      AND metadata IS NOT DISTINCT FROM '{"series": "D", "purpose": "Sports Officials", "entry_type": "Multiple", "name_id": "Bukan visa yang berlaku (lihat D8)", "retired": true, "replaced_by": ["D8"], "retired_reason": "not in the official classification of visas M.IP-08.GR.01.01 of 2 May 2025"}'::jsonb;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '503 rollback: row D8B (id 224 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '503 rollback: % of 4 rows changed', total;
END
$$;
