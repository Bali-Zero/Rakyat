-- depends: 410
-- Tax October 2026, the remaining eight practices, opened in Final delivery (owner order 2026-11-30, repeated 2026-12-01).
-- Data only, ids, codes and amounts only.
--
-- The tax team's October 2026 work was done and paid outside Kita. Migrations 403 (23 monthly), 404 (two closings) and
-- 410 (one internal) are on production; these 8 rows are the rest of the list whose client and company exist in the CRM:
-- six monthly reports, and two services of the SAME client and company (the annual corporate tax return of 2025 and the
-- corporate Coretax activation). Same mechanism as 403: each row is born at status 'on_process', payment_status 'paid',
-- so the only step left is the assignee's first proof upload in Final delivery, which completes the practice and books
-- the delivery bonus through the existing code. Nothing else is written: no invoice, no cash-out and no reconciliation
-- row (income is recorded later by accounting), and no client message is sent by the INSERT (the practices triggers
-- fire AFTER UPDATE only). These are normal client practices: client_visible is not set, the column default applies.
-- The completion mail stays as the product sends it today.
--
-- Fees are the amounts of the team's list. The band of the four monthly rows without a known count is the lowest
-- narrow band inside the wide band of the client's November practice (owner default; the exact band was not
-- available); the two rows of band 0-50 follow the fee.
--
-- created_at = inquiry_date = 2026-11-30 18:15 WITA (owner decision for every October row): a first proof uploaded
-- on December 1-5 counts for the November bonus month under the proof-grace rule of 2026-11-29. created_by stays
-- NULL. assigned_to is read from team_members by id, so no address is written here. source_idempotency_key is
-- 'manual-tax:2026-10:<client>:<company>:<code>' (the code is in the key because two rows share client and company),
-- so the file is re-runnable: a second run inserts nothing. The keys of 403 ('manual-tax:2026-10:<client>:<company>')
-- can never equal these (four segments against five), and none of these (client, company) pairs is in 403, 404 or
-- 410. The rollbacks of 403, 404 and 410 filter on the migration number in the metadata, so they never reach these
-- rows, and this one never reaches theirs.
--
-- Behaviour per database. None of the clients exists (fresh, CI, fixtures): a NOTICE, nothing inserted. At least one
-- exists (production): ALL rows must resolve (client not soft-deleted, company, the link between them, an active
-- practice type, an active bonus rate for the code, an active tax team member with an email), else RAISE EXCEPTION
-- naming the client id, the company id and the code, and nothing is inserted. After the insert every key must exist,
-- else RAISE EXCEPTION.
--
-- Locks: row share locks (FOR SHARE) on the reference rows it validates (client, company, link, practice type, bonus
-- rate, team member) for one short transaction, and no table-level lock beyond what an INSERT takes. No table
-- rewrite, no constraint or index change.
--
-- ROLLBACK, exactly (locks the candidates first): the rows carrying this key prefix and migration 420 that are still
-- on_process, with no delivery slot, title, fingerprint or completion, no bonus event, no ledger row, and no
-- document, invoice, document request, situation answer or required-document row (those cascade on delete), are deleted. A row that moved on, or that holds
-- any of those, keeps its state.
DO $$
DECLARE
    batch CONSTANT jsonb := '[
        [11432,4059,"tax_monthly_bundled_100_150","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2500000,"Monthly Tax Report October 2026"],
        [12760,2808,"tax_monthly_bundled_100_150","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2500000,"Monthly Tax Report October 2026"],
        [7640,3243,"tax_monthly_basic_200_250","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",3500000,"Monthly Tax Report October 2026"],
        [12758,4206,"tax_monthly_bundled_200_250","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",3500000,"Monthly Tax Report October 2026"],
        [10597,2060,"tax_monthly_basic_0_50","4db68732-1f66-420e-93f7-cedcad404779",1000000,"Monthly Tax Report October 2026"],
        [5471,4073,"tax_monthly_basic_0_50","4db68732-1f66-420e-93f7-cedcad404779",1500000,"Monthly Tax Report October 2026"],
        [11483,4065,"tax_annual_company","fa697daf-8d01-4e03-832a-a00626554a76",4000000,"Annual Tax Company (SPT Badan) 2025, done in October 2026"],
        [11483,4065,"tax_coretax_activation_company","fa697daf-8d01-4e03-832a-a00626554a76",1000000,"Coretax Activation Company, done in October 2026"]
    ]'::jsonb;
    expected CONSTANT integer := 8;
    opened_at CONSTANT timestamptz := TIMESTAMPTZ '2026-11-30 18:15:00+08';
    r record;
    present integer;
    inserted integer := 0;
    n integer;
    reason text;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('clients') IS NULL THEN
        RAISE NOTICE '420: no practices or clients table here; nothing inserted';
        RETURN;
    END IF;
    IF jsonb_array_length(batch) <> expected THEN
        RAISE EXCEPTION '420: the batch holds % rows, expected %', jsonb_array_length(batch), expected;
    END IF;

    SELECT count(*) INTO present FROM clients
     WHERE id IN (SELECT (e ->> 0)::integer FROM jsonb_array_elements(batch) e);
    IF present = 0 THEN
        RAISE NOTICE '420: none of the clients exists here; nothing inserted';
        RETURN;
    END IF;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        reason := NULL;
        IF r.fee < 0 THEN
            reason := 'negative fee';
        END IF;
        -- FOR SHARE: the reference rows stay as validated until this transaction commits.
        IF reason IS NULL THEN
            PERFORM 1 FROM clients WHERE id = r.client_id AND deleted_at IS NULL FOR SHARE;
            IF NOT FOUND THEN reason := 'client missing or deleted'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM companies WHERE id = r.company_id FOR SHARE;
            IF NOT FOUND THEN reason := 'company missing'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM client_company_links WHERE client_id = r.client_id AND company_id = r.company_id FOR SHARE;
            IF NOT FOUND THEN reason := 'company not linked to the client'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM practice_types WHERE code = r.code AND is_active FOR SHARE;
            IF NOT FOUND THEN reason := 'practice type missing or inactive'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM hr_bonus_rates WHERE practice_type_code = r.code AND is_active FOR SHARE;
            IF NOT FOUND THEN reason := 'no active bonus rate for the practice type'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM team_members
             WHERE id = r.member_id AND active IS TRUE AND lower(btrim(department)) = 'tax'
               AND NULLIF(btrim(email), '') IS NOT NULL FOR SHARE;
            IF NOT FOUND THEN reason := 'team member missing, inactive, not tax or without an email'; END IF;
        END IF;
        IF reason IS NOT NULL THEN
            RAISE EXCEPTION '420: client % company % code %: %; nothing inserted',
                r.client_id, r.company_id, r.code, reason;
        END IF;
    END LOOP;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee, e ->> 5 AS notes
          FROM jsonb_array_elements(batch) e
    LOOP
        INSERT INTO practices (
            client_id, practice_type_id, status, priority, quoted_price, assigned_to, notes, start_date,
            created_at, inquiry_date, payment_status, invoice_company_id, source_idempotency_key, metadata
        )
        SELECT r.client_id, pt.id, 'on_process', 'normal', r.fee, btrim(tm.email),
               r.notes, DATE '2026-11-30', opened_at, opened_at, 'paid', r.company_id,
               'manual-tax:2026-10:' || r.client_id || ':' || r.company_id || ':' || r.code,
               jsonb_build_object('manual_tax_process', jsonb_build_object(
                   'fiscal_month', '2026-10', 'migration', 420, 'ordered', 'owner, 2026-11-30',
                   'invoice', 'none: paid outside Kita', 'income', 'to be recorded by accounting'))
          FROM practice_types pt, team_members tm
         WHERE pt.code = r.code AND tm.id = r.member_id
        ON CONFLICT (source_idempotency_key) WHERE source_idempotency_key IS NOT NULL DO NOTHING;
        GET DIAGNOSTICS n = ROW_COUNT;
        inserted := inserted + n;
    END LOOP;
    -- Postcondition: every key exists now (a conflict with an earlier run counts as existing).
    SELECT count(*) INTO present FROM practices
     WHERE source_idempotency_key IN (
         SELECT 'manual-tax:2026-10:' || (e ->> 0) || ':' || (e ->> 1) || ':' || (e ->> 2)
           FROM jsonb_array_elements(batch) e);
    IF present <> expected THEN
        RAISE EXCEPTION '420: only % of % practices exist after the insert; nothing inserted', present, expected;
    END IF;
    RAISE NOTICE '420: % of % practices inserted', inserted, expected;
END $$;

-- === ROLLBACK ===
-- Only the untouched rows: still on_process, no delivery slot, title, fingerprint or completion, no bonus event, no
-- ledger row, no document, invoice, document request, situation answer or required-document row. The candidates are locked first (a writer holding a practice
-- finishes before the guards are read); the DELETE is a fresh statement, so its guards see what that writer committed.
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    PERFORM 1 FROM practices
     WHERE source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND metadata -> 'manual_tax_process' ->> 'migration' = '420'
     ORDER BY id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    DELETE FROM practices p
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '420'
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s WHERE s.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_titles t WHERE t.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_fingerprints f WHERE f.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events b WHERE b.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_document_requests q WHERE q.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_situation x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_required_documents rd WHERE rd.practice_id = p.id);
END $$;
