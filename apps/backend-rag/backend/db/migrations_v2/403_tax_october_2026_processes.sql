-- depends: 402
-- Tax October 2026 monthly processes, opened in Final delivery (owner order 2026-11-30). Data only, ids and amounts only.
--
-- The tax team's monthly tax work of October 2026 was done and paid outside Kita. Each of the 23 rows below
-- is born as a practice at status 'on_process', payment_status 'paid', so the only step left is the assignee's
-- first proof upload in Final delivery: it completes the practice and earns the delivery bonus through the
-- existing code. Nothing else is written: no invoice, no cash-out and no reconciliation row (income is recorded
-- later by accounting), and no client message is sent by the INSERT (the practices triggers fire AFTER UPDATE only).
-- The completion mail to the client stays as the product sends it today (owner decision 2).
--
-- created_at = inquiry_date = 2026-11-30 18:15 WITA, the moment of the order: a first proof uploaded on
-- December 1-5 counts for the November bonus month under the proof-grace rule of 2026-11-29. created_by stays
-- NULL (no reader needs it: the ownership checks fall back on assigned_to). assigned_to is read from team_members
-- by id, so no address is written here. source_idempotency_key makes the file re-runnable: a second run inserts
-- nothing.
--
-- Behaviour per database. None of the 23 client ids exists (fresh, CI, fixtures): a NOTICE, nothing inserted.
-- At least one exists (production): ALL 23 must resolve (client, company, a link between them, an active practice
-- type, an active tax team member), else RAISE EXCEPTION naming the client id and the reason, and nothing is
-- inserted (the whole statement rolls back).
--
-- squawk: one short INSERT of 23 rows into practices; no lock beyond the row inserts, no table rewrite, no
-- constraint or index change.
--
-- ROLLBACK, exactly (locks the candidates first): the rows carrying these keys that are still on_process, with no delivery slot, no
-- completion record and no bonus event, are deleted. A row that moved on keeps its state.
DO $$
DECLARE
    batch CONSTANT jsonb := '[
        [12714,2812,"tax_monthly_basic_0_50","4db68732-1f66-420e-93f7-cedcad404779",1500000],
        [10556,4172,"tax_monthly_bundled_0_50","4db68732-1f66-420e-93f7-cedcad404779",2500000],
        [12009,4111,"tax_monthly_bundled_0_50","4db68732-1f66-420e-93f7-cedcad404779",2200000],
        [10626,2123,"tax_monthly_bundled_0_50","4db68732-1f66-420e-93f7-cedcad404779",1550000],
        [9851,2055,"tax_monthly_bundled_0_50","4db68732-1f66-420e-93f7-cedcad404779",2200000],
        [12811,4229,"tax_monthly_basic_0_50","4db68732-1f66-420e-93f7-cedcad404779",1500000],
        [12441,4221,"tax_monthly_bundled_0_50","fa697daf-8d01-4e03-832a-a00626554a76",2500000],
        [12370,4224,"tax_monthly_bundled_50_100","fa697daf-8d01-4e03-832a-a00626554a76",3500000],
        [12103,2711,"tax_monthly_bundled_0_50","fa697daf-8d01-4e03-832a-a00626554a76",2200000],
        [11873,4227,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [11493,2366,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [7169,2584,"tax_monthly_bundled_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [5173,4114,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [12807,4191,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [11478,1467,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",2200000],
        [5636,3097,"tax_monthly_basic_0_50","fa697daf-8d01-4e03-832a-a00626554a76",1500000],
        [12252,1446,"tax_monthly_bundled_50_100","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",3000000],
        [10624,1960,"tax_monthly_basic_0_50","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",1500000],
        [11470,2938,"tax_monthly_bundled_0_50","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2200000],
        [12808,4220,"tax_monthly_bundled_0_50","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2500000],
        [11563,4166,"tax_monthly_bundled_0_50","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2500000],
        [11787,4202,"tax_monthly_basic_0_50","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",2000000],
        [12431,2380,"tax_monthly_bundled_50_100","5d63fe86-4b88-4ee0-be9b-18bf5996ee91",3000000]
    ]'::jsonb;
    expected CONSTANT integer := 23;
    opened_at CONSTANT timestamptz := TIMESTAMPTZ '2026-11-30 18:15:00+08';
    r record;
    present integer;
    inserted integer := 0;
    n integer;
    reason text;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('clients') IS NULL THEN
        RAISE NOTICE '403: no practices or clients table here; nothing inserted';
        RETURN;
    END IF;
    IF jsonb_array_length(batch) <> expected THEN
        RAISE EXCEPTION '403: the batch holds % rows, expected %', jsonb_array_length(batch), expected;
    END IF;

    SELECT count(*) INTO present FROM clients
     WHERE id IN (SELECT (e ->> 0)::integer FROM jsonb_array_elements(batch) e);
    IF present = 0 THEN
        RAISE NOTICE '403: none of the % clients exists here; nothing inserted', expected;
        RETURN;
    END IF;

    FOR r IN
        SELECT (e ->> 0)::integer AS client_id, (e ->> 1)::integer AS company_id, e ->> 2 AS code,
               e ->> 3 AS member_id, (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        reason := NULL;
        -- FOR SHARE: the reference rows stay as validated until this statement commits.
        PERFORM 1 FROM clients WHERE id = r.client_id FOR SHARE;
        IF NOT FOUND THEN
            reason := 'client missing';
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
            PERFORM 1 FROM team_members
             WHERE id = r.member_id AND active IS TRUE AND lower(btrim(department)) = 'tax'
               AND NULLIF(btrim(email), '') IS NOT NULL FOR SHARE;
            IF NOT FOUND THEN reason := 'team member missing, inactive, not tax or without an email'; END IF;
        END IF;
        IF reason IS NOT NULL THEN
            RAISE EXCEPTION '403: client % company %: %; nothing inserted', r.client_id, r.company_id, reason;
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
               'Monthly Tax Report October 2026', DATE '2026-11-30', opened_at, opened_at, 'paid', r.company_id,
               'manual-tax:2026-10:' || r.client_id || ':' || r.company_id,
               jsonb_build_object('manual_tax_process', jsonb_build_object(
                   'fiscal_month', '2026-10', 'migration', 403, 'ordered', 'owner, 2026-11-30',
                   'invoice', 'none: paid outside Kita', 'income', 'to be recorded by accounting'))
          FROM practice_types pt, team_members tm
         WHERE pt.code = r.code AND tm.id = r.member_id
        ON CONFLICT (source_idempotency_key) WHERE source_idempotency_key IS NOT NULL DO NOTHING;
        GET DIAGNOSTICS n = ROW_COUNT;
        inserted := inserted + n;
    END LOOP;
    -- Postcondition: every one of the 23 keys exists now (a conflict with an earlier run counts as existing).
    SELECT count(*) INTO present FROM practices
     WHERE source_idempotency_key IN (
         SELECT 'manual-tax:2026-10:' || (e ->> 0) || ':' || (e ->> 1) FROM jsonb_array_elements(batch) e);
    IF present <> expected THEN
        RAISE EXCEPTION '403: only % of % practices exist after the insert; nothing inserted', present, expected;
    END IF;
    RAISE NOTICE '403: % of % practices inserted', inserted, expected;
END $$;

-- === ROLLBACK ===
-- Only the untouched rows: still on_process, no delivery slot, no completion, no bonus event, no ledger row.
-- The candidates are locked first (a writer holding a practice, such as a waiver, finishes before the guards
-- are read); the DELETE is a fresh statement, so its guards see what that writer committed.
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    PERFORM 1 FROM practices
     WHERE source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND metadata -> 'manual_tax_process' ->> 'migration' = '403'
     ORDER BY id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    DELETE FROM practices p
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '403'
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s WHERE s.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events b WHERE b.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id);
END $$;
