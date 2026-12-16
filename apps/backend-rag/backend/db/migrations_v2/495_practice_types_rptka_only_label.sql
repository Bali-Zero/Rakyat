-- practice_types: the label of the two services that name a permit the law no longer has (lane fix-visa).
--
-- Presidential Regulation 20/2018 art. 9 made the approval of the RPTKA itself the permission to employ ("merupakan izin untuk
-- mempekerjakan TKA"); Government Regulation 34/2021, which replaced it, asks for that approval and never names the IMTA.
-- The two rows still show the client "Process IMTA & RPTKA Only".
--
-- Only name and description change. The codes stay other_imta_rptka_only_12mo and other_imta_rptka_only_6mo_or_less, because
-- practices, service cards and the delivery catalogue refer to them. base_price, category and is_active are not touched.
-- The official price sheet (backend/data/bali_zero_official_prices_2026.json) takes the same name in the same change and
-- keeps its key, so the two stores go on reconciling by name.
--
-- Guarded on the stored name and description: a row that somebody edited, or that is missing, is skipped with a NOTICE.
-- A second run changes nothing. Undo: the section below the marker.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
BEGIN
    UPDATE practice_types
    SET name = 'Process RPTKA Only (12 Months)',
        description = 'Stand-alone processing of the RPTKA approval (the plan to employ a foreign worker), valid for 12 months.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_12mo'
      AND name = 'Process IMTA & RPTKA Only (12 Months)'
      AND description = 'Stand-alone processing of IMTA and RPTKA work permit documents, valid for 12 months.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '495 forward: other_imta_rptka_only_12mo skipped: it is missing or does not hold the expected name and description';
    END IF;
    UPDATE practice_types
    SET name = 'Process RPTKA Only (6 Months or Less)',
        description = 'Stand-alone processing of the RPTKA approval (the plan to employ a foreign worker), valid for 6 months or less.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_6mo_or_less'
      AND name = 'Process IMTA & RPTKA Only (6 Months or Less)'
      AND description = 'Stand-alone processing of IMTA and RPTKA work permit documents, valid for 6 months or less.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '495 forward: other_imta_rptka_only_6mo_or_less skipped: it is missing or does not hold the expected name and description';
    END IF;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
BEGIN
    UPDATE practice_types
    SET name = 'Process IMTA & RPTKA Only (12 Months)',
        description = 'Stand-alone processing of IMTA and RPTKA work permit documents, valid for 12 months.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_12mo'
      AND name = 'Process RPTKA Only (12 Months)'
      AND description = 'Stand-alone processing of the RPTKA approval (the plan to employ a foreign worker), valid for 12 months.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '495 rollback: other_imta_rptka_only_12mo skipped: it is missing or does not hold the expected name and description';
    END IF;
    UPDATE practice_types
    SET name = 'Process IMTA & RPTKA Only (6 Months or Less)',
        description = 'Stand-alone processing of IMTA and RPTKA work permit documents, valid for 6 months or less.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'other_imta_rptka_only_6mo_or_less'
      AND name = 'Process RPTKA Only (6 Months or Less)'
      AND description = 'Stand-alone processing of the RPTKA approval (the plan to employ a foreign worker), valid for 6 months or less.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '495 rollback: other_imta_rptka_only_6mo_or_less skipped: it is missing or does not hold the expected name and description';
    END IF;
END
$$;
