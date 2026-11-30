-- depends: 403
-- Tax October 2026, one INTERNAL monthly practice, opened in Final delivery (owner order 2026-11-30 / 2026-12-01).
-- Data only, ids, codes and amounts only.
--
-- The group's own tax company had its October 2026 monthly tax report done by the tax team like any client's, and the
-- owner approved that the assignee earns the delivery bonus for it. It is entered as an INTERNAL practice: no fee
-- (quoted_price 0) and hidden from the client side (client_visible FALSE). Same mechanism as 403 and 404: the row is
-- born at status 'on_process', payment_status 'paid', so the only step left is the assignee's first proof upload in
-- Final delivery, which completes it and books the bonus through the existing code. Nothing else is written: no
-- invoice, no cash-out and no reconciliation row, and no client message is sent by the INSERT (the practices
-- triggers fire AFTER UPDATE only). client_visible FALSE keeps the uploaded document, the portal message and the
-- timeline event of the completion away from the client side. It does NOT gate the completion mail: the status
-- listener mails any client record that has an address, so at the first proof the linked record receives the
-- completion mail in its NEUTRAL wording ("process is complete", no document named). The owner was told.
--
-- created_at = inquiry_date = 2026-11-30 18:15 WITA (owner decision for every October row): a first proof uploaded
-- on December 1-5 counts for the November bonus month under the proof-grace rule of 2026-11-29. created_by stays
-- NULL. assigned_to is read from team_members by id, so no address is written here. source_idempotency_key
-- ('manual-tax:2026-10:internal:...') makes the file re-runnable: a second run inserts nothing. The rollbacks of 403
-- and 404 filter on the migration number in the metadata, so they never reach this row, and this one never reaches
-- theirs.
--
-- Behaviour per database. The client does not exist (fresh, CI, fixtures): a NOTICE, nothing inserted. It exists
-- (production): the client (not soft-deleted), the company, the link between them, an active practice type, an
-- active bonus rate for the code and an active tax team member with an email must ALL resolve, else RAISE EXCEPTION
-- naming the client id and the reason, and nothing is inserted. After the insert the key must exist, else RAISE
-- EXCEPTION. A fee of 0 is accepted: the only CHECK on practices is on discount_amount.
--
-- Locks: row share locks (FOR SHARE) on the reference rows it validates (client, company, link, practice type, bonus
-- rate, team member) for one short transaction, and no table-level lock beyond what an INSERT takes. No table
-- rewrite, no constraint or index change.
--
-- ROLLBACK, exactly (locks the candidate first): the row carrying this key and migration 410 that is still
-- on_process, with no delivery slot, title, fingerprint or completion, no bonus event, no ledger row, and no
-- document, invoice or document request (those cascade on delete), is deleted. A row that moved on, or that holds
-- any of those, keeps its state.
DO $$
DECLARE
    batch CONSTANT jsonb := '[
        [5912,1386,"tax_monthly_basic_0_50","4db68732-1f66-420e-93f7-cedcad404779",0]
    ]'::jsonb;
    expected CONSTANT integer := 1;
    opened_at CONSTANT timestamptz := TIMESTAMPTZ '2026-11-30 18:15:00+08';
    r record;
    present integer;
    inserted integer := 0;
    n integer;
    reason text;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('clients') IS NULL THEN
        RAISE NOTICE '410: no practices or clients table here; nothing inserted';
        RETURN;
    END IF;
    IF jsonb_array_length(batch) <> expected THEN
        RAISE EXCEPTION '410: the batch holds % rows, expected %', jsonb_array_length(batch), expected;
    END IF;

    SELECT count(*) INTO present FROM clients
     WHERE id IN (SELECT (e ->> 0)::integer FROM jsonb_array_elements(batch) e);
    IF present = 0 THEN
        RAISE NOTICE '410: the client does not exist here; nothing inserted';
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
            RAISE EXCEPTION '410: client % company %: %; nothing inserted', r.client_id, r.company_id, reason;
        END IF;
    END LOOP;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        INSERT INTO practices (
            client_id, practice_type_id, status, priority, quoted_price, assigned_to, notes, start_date,
            created_at, inquiry_date, payment_status, invoice_company_id, client_visible, source_idempotency_key,
            metadata
        )
        SELECT r.client_id, pt.id, 'on_process', 'normal', r.fee, btrim(tm.email),
               'Monthly Tax Report October 2026 (internal)', DATE '2026-11-30', opened_at, opened_at, 'paid',
               r.company_id, FALSE,
               'manual-tax:2026-10:internal:' || r.client_id || ':' || r.company_id,
               jsonb_build_object('manual_tax_process', jsonb_build_object(
                   'migration', 410, 'period', '2026-10', 'internal', true, 'fiscal_month', '2026-10',
                   'ordered', 'owner, 2026-11-30',
                   'invoice', 'none: internal practice', 'income', 'none: internal practice'))
          FROM practice_types pt, team_members tm
         WHERE pt.code = r.code AND tm.id = r.member_id
        ON CONFLICT (source_idempotency_key) WHERE source_idempotency_key IS NOT NULL DO NOTHING;
        GET DIAGNOSTICS n = ROW_COUNT;
        inserted := inserted + n;
    END LOOP;
    -- Postcondition: the key exists now (a conflict with an earlier run counts as existing).
    SELECT count(*) INTO present FROM practices
     WHERE source_idempotency_key IN (
         SELECT 'manual-tax:2026-10:internal:' || (e ->> 0) || ':' || (e ->> 1) FROM jsonb_array_elements(batch) e);
    IF present <> expected THEN
        RAISE EXCEPTION '410: only % of % practices exist after the insert; nothing inserted', present, expected;
    END IF;
    RAISE NOTICE '410: % of % practices inserted', inserted, expected;
END $$;

-- === ROLLBACK ===
-- Only the untouched row: still on_process, no delivery slot, title, fingerprint or completion, no bonus event, no
-- ledger row, no document, invoice or document request. The candidate is locked first (a writer holding the practice
-- finishes before the guards are read); the DELETE is a fresh statement, so its guards see what that writer committed.
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    PERFORM 1 FROM practices
     WHERE source_idempotency_key LIKE 'manual-tax:2026-10:internal:%'
       AND metadata -> 'manual_tax_process' ->> 'migration' = '410'
     ORDER BY id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    DELETE FROM practices p
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:internal:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '410'
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s WHERE s.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_titles t WHERE t.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_fingerprints f WHERE f.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events b WHERE b.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_document_requests q WHERE q.practice_id = p.id);
END $$;
