-- depends: 403
-- Tax October 2026 NPWP closings, opened in Final delivery (owner order 2026-11-30). Data only, ids and amounts only.
--
-- The two "NPWP closing" services of October 2026 were done and paid outside Kita and are entered as the practice
-- type tax_close_pma_company. Each of the 2 rows below is born as a practice at status 'on_process',
-- payment_status 'paid', so the only step left is the assignee's first proof upload in Final delivery: it
-- completes the practice and earns the delivery bonus through the existing code. Nothing else is written: no
-- invoice, no cash-out and no reconciliation row (income is recorded later by accounting), and no client message
-- is sent by the INSERT (the practices triggers fire AFTER UPDATE only). Same contract as 403.
--
-- created_at = inquiry_date = 2026-11-30 18:15 WITA, the moment of the order: a first proof uploaded on
-- December 1-5 counts for the November bonus month under the proof-grace rule of 2026-11-29. created_by stays
-- NULL (no reader needs it: the ownership checks fall back on assigned_to). assigned_to is read from team_members
-- by id, so no address is written here. source_idempotency_key ('manual-tax:2026-10:close:...') makes the file
-- re-runnable: a second run inserts nothing. It never overlaps 403's keys, and the rollback filters on this
-- prefix and on migration 404 in the metadata.
--
-- Behaviour per database. None of the 2 client ids exists (fresh, CI, fixtures): a NOTICE, nothing inserted.
-- At least one exists (production): BOTH must resolve (client, company, a link between them, an active practice
-- type, an active tax team member), else RAISE EXCEPTION naming the client id and the reason, and nothing is
-- inserted (the whole statement rolls back). After the inserts both keys must exist, else RAISE EXCEPTION.
--
-- One link is inserted too. The owner put the second closing under a live client record of the company's
-- commissioner, and that client was not linked to the company yet, so the block inserts the missing
-- client_company_links row (role 'commissioner', 50.00 percent, status 'active', a marker in notes) before it
-- checks the link. An existing link of any status is left untouched (ON CONFLICT DO NOTHING). A client must exist
-- and not be soft-deleted. If any later validation raises, the link goes away with the transaction; on the NOTICE
-- path nothing at all is inserted.
--
-- Locks: the block takes row share locks (FOR SHARE) on the reference rows it validates (client, company, link,
-- practice type, team member) for one short transaction, and no table-level lock beyond what an INSERT takes
-- (the practices rows and the one link row).
-- No table rewrite, no constraint or index change.
--
-- ROLLBACK, exactly (locks the candidates first): the rows carrying these keys that are still on_process, with
-- no delivery slot, no completion record, no bonus event and no ledger row, are deleted. A row that moved on
-- keeps its state; a row of 403 is never touched. The link the block inserted is deleted only if it still carries
-- its marker and no practice of that client and company remains.
DO $$
DECLARE
    batch CONSTANT jsonb := '[
        [523,2631,"tax_close_pma_company","4db68732-1f66-420e-93f7-cedcad404779",6000000],
        [12289,1587,"tax_close_pma_company","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",6000000]
    ]'::jsonb;
    links CONSTANT jsonb := '[
        [12289,1587,"commissioner",50.00]
    ]'::jsonb;
    link_note CONSTANT text := 'Commissioner per the company deed; linked by migration 404 (owner order 2026-11-30)';
    expected CONSTANT integer := 2;
    opened_at CONSTANT timestamptz := TIMESTAMPTZ '2026-11-30 18:15:00+08';
    r record;
    present integer;
    inserted integer := 0;
    n integer;
    reason text;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('clients') IS NULL THEN
        RAISE NOTICE '404: no practices or clients table here; nothing inserted';
        RETURN;
    END IF;
    IF jsonb_array_length(batch) <> expected THEN
        RAISE EXCEPTION '404: the batch holds % rows, expected %', jsonb_array_length(batch), expected;
    END IF;

    SELECT count(*) INTO present FROM clients
     WHERE id IN (SELECT (e ->> 0)::integer FROM jsonb_array_elements(batch) e);
    IF present = 0 THEN
        RAISE NOTICE '404: none of the % clients exists here; nothing inserted', expected;
        RETURN;
    END IF;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        reason := NULL;
        -- FOR SHARE: the reference rows stay as validated until this transaction commits.
        PERFORM 1 FROM clients WHERE id = r.client_id AND deleted_at IS NULL FOR SHARE;
        IF NOT FOUND THEN
            reason := 'client missing or deleted';
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM companies WHERE id = r.company_id FOR SHARE;
            IF NOT FOUND THEN reason := 'company missing'; END IF;
        END IF;
        IF reason IS NULL THEN
            INSERT INTO client_company_links (client_id, company_id, role, ownership_percentage, status, notes)
            SELECT (l ->> 0)::integer, (l ->> 1)::integer, l ->> 2, (l ->> 3)::numeric, 'active', link_note
              FROM jsonb_array_elements(links) l
             WHERE (l ->> 0)::integer = r.client_id AND (l ->> 1)::integer = r.company_id
            ON CONFLICT (client_id, company_id) DO NOTHING;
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
            PERFORM 1 FROM team_members
             WHERE id = r.member_id AND active IS TRUE AND lower(btrim(department)) = 'tax'
               AND NULLIF(btrim(email), '') IS NOT NULL FOR SHARE;
            IF NOT FOUND THEN reason := 'team member missing, inactive, not tax or without an email'; END IF;
        END IF;
        IF reason IS NOT NULL THEN
            RAISE EXCEPTION '404: client % company %: %; nothing inserted', r.client_id, r.company_id, reason;
        END IF;
    END LOOP;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        INSERT INTO practices (
            client_id, practice_type_id, status, priority, quoted_price, assigned_to, notes, start_date,
            created_at, inquiry_date, payment_status, invoice_company_id, source_idempotency_key, metadata
        )
        SELECT r.client_id, pt.id, 'on_process', 'normal', r.fee, btrim(tm.email),
               'NPWP closing, October 2026', DATE '2026-11-30', opened_at, opened_at, 'paid', r.company_id,
               'manual-tax:2026-10:close:' || r.client_id || ':' || r.company_id,
               jsonb_build_object('manual_tax_process', jsonb_build_object(
                   'fiscal_month', '2026-10', 'migration', 404, 'ordered', 'owner, 2026-11-30',
                   'invoice', 'none: paid outside Kita', 'income', 'to be recorded by accounting'))
          FROM practice_types pt, team_members tm
         WHERE pt.code = r.code AND tm.id = r.member_id
        ON CONFLICT (source_idempotency_key) WHERE source_idempotency_key IS NOT NULL DO NOTHING;
        GET DIAGNOSTICS n = ROW_COUNT;
        inserted := inserted + n;
    END LOOP;
    -- Postcondition: every expected key exists now (a conflict with an earlier run counts as existing).
    SELECT count(*) INTO present FROM practices
     WHERE source_idempotency_key IN (
         SELECT 'manual-tax:2026-10:close:' || (e ->> 0) || ':' || (e ->> 1) FROM jsonb_array_elements(batch) e);
    IF present <> expected THEN
        RAISE EXCEPTION '404: only % of % practices exist after the insert; nothing inserted', present, expected;
    END IF;
    RAISE NOTICE '404: % of % practices inserted', inserted, expected;
END $$;

-- === ROLLBACK ===
-- Only the untouched rows: still on_process, no delivery slot, no completion, no bonus event, no ledger row.
-- The candidates are locked first (a writer holding a practice, such as a waiver, finishes before the guards
-- are read); the DELETE is a fresh statement, so its guards see what that writer committed.
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    PERFORM 1 FROM practices
     WHERE source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
       AND metadata -> 'manual_tax_process' ->> 'migration' = '404'
     ORDER BY id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    DELETE FROM practices p
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s WHERE s.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events b WHERE b.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id);
    -- The link this migration created goes only when it still carries its marker and nothing uses it any more.
    IF to_regclass('client_company_links') IS NOT NULL THEN
        DELETE FROM client_company_links k
         WHERE k.notes = 'Commissioner per the company deed; linked by migration 404 (owner order 2026-11-30)'
           AND NOT EXISTS (SELECT 1 FROM practices q
                            WHERE q.client_id = k.client_id AND q.invoice_company_id = k.company_id)
           AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s JOIN practices q ON q.id = s.practice_id
                            WHERE q.client_id = k.client_id AND s.company_id = k.company_id);
    END IF;
END $$;
