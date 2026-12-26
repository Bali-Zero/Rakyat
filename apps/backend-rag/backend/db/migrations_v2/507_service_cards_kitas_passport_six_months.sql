-- service_card_documents: how long the passport of a KITAS applicant must be valid (lane fix-visa).
--
-- WHAT: client_text of 9 rows, the passport line of the nine KITAS asked for from abroad. "We will confirm the exact validity needed"
-- becomes "at least 6 more months". The new sentence is the one that six visa cards already show.
--
-- WHY: the owner decided on 2026-12-25 to write what Immigration asks, if it is proved for the KITAS codes too. It is.
--
-- SOURCE: https://www.imigrasi.go.id/id/detail-visa/..., the pages of E23, E28A, E31A, E31B, E31C, E31D, E31E, E31F, E31G, E31H, E31J,
-- E33E, E33F and E33G, read on 2026-12-25: "Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan". Permenkumham 22/2023,
-- amended by 11/2024, and Permenimipas 3/2025, which replaces six of its articles, say the same. The pages of E31C and E31D add 12 months for another travel document and the
-- other pages are silent, so for that case the sentence promises an answer and gives no figure.
--
-- GUARD: one UPDATE per row, on the service code, document_type 'passport', active, and client_text IS NOT DISTINCT FROM the stored
-- value, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. No RAISE EXCEPTION:
-- apply-all runs this file on a fresh database in CI and in every deploy.
--
-- NOT HERE: the nine cards for people already in Indonesia, the extensions, the KITAP and the child born here (their sources give no
-- number); label, provider, order and every other column.
--
-- EXPECTED: 9 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- kitas_working_offshore (id 39)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_working_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_working_offshore (id 39 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_investor_2yr_offshore (id 49)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_investor_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_investor_2yr_offshore (id 49 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_remote_worker_offshore (id 182)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_remote_worker_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_remote_worker_offshore (id 182 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_freelance_offshore (id 269)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_freelance_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_freelance_offshore (id 269 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_retirement_offshore (id 275)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_retirement_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_retirement_offshore (id 275 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_spouse_1yr_offshore (id 414)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_spouse_1yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_spouse_1yr_offshore (id 414 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_spouse_2yr_offshore (id 422)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_spouse_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_spouse_2yr_offshore (id 422 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_dependent_1yr_offshore (id 430)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_dependent_1yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_dependent_1yr_offshore (id 430 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- kitas_dependent_2yr_offshore (id 439)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_dependent_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 forward: row kitas_dependent_2yr_offshore (id 439 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '507 forward: % of 9 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- kitas_working_offshore (id 39)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_working_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_working_offshore (id 39 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_investor_2yr_offshore (id 49)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_investor_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_investor_2yr_offshore (id 49 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_remote_worker_offshore (id 182)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_remote_worker_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_remote_worker_offshore (id 182 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_freelance_offshore (id 269)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_freelance_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_freelance_offshore (id 269 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_retirement_offshore (id 275)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_retirement_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_retirement_offshore (id 275 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_spouse_1yr_offshore (id 414)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_spouse_1yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_spouse_1yr_offshore (id 414 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_spouse_2yr_offshore (id 422)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_spouse_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_spouse_2yr_offshore (id 422 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_dependent_1yr_offshore (id 430)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_dependent_1yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_dependent_1yr_offshore (id 430 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- kitas_dependent_2yr_offshore (id 439)
    UPDATE service_card_documents SET
        client_text = 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.'
    WHERE document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE code = 'kitas_dependent_2yr_offshore')
      AND client_text IS NOT DISTINCT FROM 'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another travel document, we will confirm validity and eligibility before filing.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '507 rollback: row kitas_dependent_2yr_offshore (id 439 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '507 rollback: % of 9 rows changed', total;
END
$$;
