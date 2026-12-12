-- depends: 473
-- 475: one more row in the company-file map (spec BLOCK-3-TAX section 7.1, slice B3-12). Data only. The NIB in the file of
-- a practice's subject company can fill the card key business_licence_or_application_proof ("Business licence, or proof
-- that you applied for it"), which the BPJS registration card asks. A person still picks the paper and confirms it.
-- Left out on purpose: business_permit_proof (a copy of each licence the business holds): one NIB is not every licence.
-- Rollback limits: it takes out this one row, and is refused while any decision on this card key exists, whatever its state,
-- the state of its practice, and also when its paper is gone (as 473: a slot filled from the file keeps the record of why).
-- A practice row deleted by hand takes its slots and its decisions with it, so nothing filled by this row is left behind.
-- The lock is on the map because every confirm and decline reads it inside its own transaction: while one is open each
-- attempt fails at once (NOWAIT; the runner retries it a few times, then fails naming the blocker), a later one waits and
-- then finds the row gone.

INSERT INTO service_document_company_types (document_type, company_document_type, source)
VALUES ('business_licence_or_application_proof', 'nib', 'house')
ON CONFLICT (document_type, company_document_type) DO NOTHING;

-- === ROLLBACK ===
LOCK TABLE service_document_company_types IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions
               WHERE document_type = 'business_licence_or_application_proof') THEN
        RAISE EXCEPTION 'Company-file decisions on the business licence exist; preserve them before rolling back';
    END IF;
END $$;
DELETE FROM service_document_company_types
WHERE document_type = 'business_licence_or_application_proof' AND company_document_type = 'nib';
