-- practice_types: closing a company is two services, each with its own text (lane fix-visa).
--
-- WHAT: description of 2 rows. "Dissolving Company" (13,000,000) had none: it now says the deed and the licences, for a local company and
-- for a PT PMA. "Close PMA Company" (6 to 7.5 million) said "Full closure ... including notarial deed, BKPM and tax authority
-- deregistration": it now says the tax closure only. Each says that the other part is a separate service.
--
-- WHY: the owner said on 2026-12-25 that 13 million is the company process and 6 to 7.5 million is the tax closure. The price sheet
-- (backend/data/bali_zero_official_prices_2026.json) and its copy for the site change in the same pull request.
--
-- GUARD: one UPDATE per row, WHERE code (the primary key of production is in the comment) and the changed column IS NOT DISTINCT FROM its
-- stored value, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. The file holds no
-- RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- NOT HERE: codes, names, prices, categories; the proofs that each service asks for at delivery; "NPWP Closing" (id 203).
--
-- EXPECTED: 2 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- company_dissolving (id 129)
    UPDATE practice_types SET
        description = 'Dissolution and liquidation of an Indonesian limited company, local (PMDN) or foreign-owned (PT PMA): the notarial dissolution deed and the closing of its licences. The tax closure is a separate service.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'company_dissolving'
      AND description IS NOT DISTINCT FROM NULL;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '509 forward: row company_dissolving (id 129 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- tax_close_pma_company (id 118)
    UPDATE practice_types SET
        description = 'Range Rp 6.000.000 – 7.500.000. Tax closure of an Indonesian foreign-owned limited company (PT PMA): its deregistration with the tax authority. The notarial deed and the closing of the licences are a separate service. Process up to 1 year.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'tax_close_pma_company'
      AND description IS NOT DISTINCT FROM 'Range Rp 6.000.000 – 7.500.000. Full closure and deregistration of an Indonesian PT PMA, including notarial deed, BKPM and tax authority deregistration. Process up to 1 year.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '509 forward: row tax_close_pma_company (id 118 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '509 forward: % of 2 rows changed', total;
END
$$;

-- === ROLLBACK ===
DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- company_dissolving (id 129)
    UPDATE practice_types SET
        description = NULL,
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'company_dissolving'
      AND description IS NOT DISTINCT FROM 'Dissolution and liquidation of an Indonesian limited company, local (PMDN) or foreign-owned (PT PMA): the notarial dissolution deed and the closing of its licences. The tax closure is a separate service.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '509 rollback: row company_dissolving (id 129 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- tax_close_pma_company (id 118)
    UPDATE practice_types SET
        description = 'Range Rp 6.000.000 – 7.500.000. Full closure and deregistration of an Indonesian PT PMA, including notarial deed, BKPM and tax authority deregistration. Process up to 1 year.',
        updated_at = CURRENT_TIMESTAMP
    WHERE code = 'tax_close_pma_company'
      AND description IS NOT DISTINCT FROM 'Range Rp 6.000.000 – 7.500.000. Tax closure of an Indonesian foreign-owned limited company (PT PMA): its deregistration with the tax authority. The notarial deed and the closing of the licences are a separate service. Process up to 1 year.';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '509 rollback: row tax_close_pma_company (id 118 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '509 rollback: % of 2 rows changed', total;
END
$$;
