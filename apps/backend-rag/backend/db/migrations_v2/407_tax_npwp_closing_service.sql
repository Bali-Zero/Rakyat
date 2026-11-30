-- depends: 404
-- Migration 407: the NPWP Closing service, and the two October 2026 closings moved to it (owner order 2026-11-30).
--
-- The completion mail a client receives names the practice type (practice_types.name). The two closings opened by
-- 404 carry tax_close_pma_company, so the mail would read "Your Close PMA Company: first documents delivered ...
-- the remaining documents will follow", and one of the two clients also has a company dissolution open. This
-- migration adds the internal service tax_npwp_closing ("NPWP Closing", one upload box) and moves those two
-- practices to it. "Close PMA Company" is a public price-list item and is not touched.
--
-- 1. practice_types: tax_npwp_closing, category tax, no list price (priced case by case), no typical duration.
--    Upsert, as 157/398 write their rows. It is NOT on the public price list.
-- 2. hr_bonus_rates: 1,500,000 IDR, no forfeit rule, effective from 2026-11-01 (upsert, as 388/398).
-- 3. The move. A practice is moved only if it carries a source_idempotency_key 'manual-tax:2026-10:close:%' and
--    metadata.manual_tax_process.migration = 404, is still of type tax_close_pma_company, is still on_process, and
--    has no delivery evidence (titles, slots, fingerprints, completions) and no bonus event or ledger row
--    (the BEFORE UPDATE trigger practice_delivery_subject_guard refuses a type change once evidence exists).
--    A candidate that fails one of those is LEFT as it is with a NOTICE naming its id: this file never raises
--    because a proof was uploaded before the deploy. The candidates are locked first (ordered, FOR UPDATE) and the
--    UPDATE is a fresh statement, so its guards see what a concurrent writer committed. practices.practice_type_code
--    is not written by 404; it is set only on a row that already carries it. The UPDATE changes neither status nor
--    payment_status, so trg_practice_changed (notify_practice_change) emits nothing and no client mail goes out.
--    The moved rows record metadata.manual_tax_process.retyped_by_migration = 407.
--    An upload stages its file (a documents row with the marker 'case-delivery:<practice id>:...') BEFORE it locks
--    the practice, and refuses with a 409 if the practice's type changed in between. (a) A practice that already
--    has such a staged row is NOT moved (NOTICE), so the upload in flight completes on the old type. A documents
--    row without the marker (intake, client upload) does not block the move. (b) If the stage commits after the
--    move no SQL can see it: the upload is refused with a 409 and a private, unpublished row stays. The assignee's
--    retry of the same file is refused too ("Duplicate file", the stray row carries the old slot key); it passes
--    once that row is archived with the product's document archive route, and then completes the practice.
--
-- Data only; no client data. On a database without the two practices the UPDATE touches nothing.
-- Numbered 407: production's last executed migration is 405, and 406 is claimed by open PRs.

INSERT INTO practice_types (code, name, description, category, base_price, typical_duration_days, is_active)
VALUES ('tax_npwp_closing', 'NPWP Closing', 'Closing of a taxpayer number (NPWP) at the tax office',
        'tax', NULL, NULL, true)
ON CONFLICT (code) DO UPDATE SET
    name = EXCLUDED.name,
    description = EXCLUDED.description,
    category = EXCLUDED.category,
    base_price = EXCLUDED.base_price,
    typical_duration_days = EXCLUDED.typical_duration_days,
    is_active = true,
    updated_at = CURRENT_TIMESTAMP;

INSERT INTO hr_bonus_rates (practice_type_code, amount_idr, effective_from, is_active, notes)
VALUES ('tax_npwp_closing', 1500000, '2026-11-01', TRUE, 'NPWP closing, owner 2026-11-30')
ON CONFLICT (practice_type_code) DO UPDATE SET
    amount_idr = EXCLUDED.amount_idr, forfeit_below_idr = NULL, effective_from = EXCLUDED.effective_from,
    is_active = TRUE, effective_to = NULL, notes = EXCLUDED.notes, updated_at = now();

DO $$
DECLARE
    got numeric;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM practice_types WHERE code = 'tax_npwp_closing' AND is_active
                      AND name = 'NPWP Closing' AND category = 'tax' AND base_price IS NULL) THEN
        RAISE EXCEPTION 'migration 407: tax_npwp_closing is missing or not as ruled';
    END IF;
    SELECT amount_idr INTO got FROM hr_bonus_rates WHERE practice_type_code = 'tax_npwp_closing' AND is_active;
    IF got IS DISTINCT FROM 1500000 THEN
        RAISE EXCEPTION 'migration 407: rate of tax_npwp_closing is %, expected 1500000', got;
    END IF;
END $$;

-- 3a. Lock the candidates (ordered), so a writer holding one finishes before the guards are read.
DO $$
BEGIN
    IF (SELECT count(*) FROM pg_attribute
         WHERE attrelid = to_regclass('practices') AND NOT attisdropped
           AND attname IN ('metadata', 'source_idempotency_key', 'practice_type_code')) <> 3
       OR (SELECT count(*) FROM pg_attribute
            WHERE attrelid = to_regclass('documents') AND NOT attisdropped
              AND attname = 'intake_idempotency_key') <> 1 THEN
        RAISE NOTICE '407: this schema has no practices to move (no table, no 404 columns or no document markers); none moved';
        RETURN;
    END IF;
    PERFORM 1 FROM practices p
      WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
        AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
        AND p.practice_type_id = (SELECT id FROM practice_types WHERE code = 'tax_close_pma_company')
      ORDER BY p.id FOR UPDATE;
END $$;

-- 3b. Move the untouched ones; name the others.
DO $$
DECLARE
    r record;
    old_id integer;
    new_id integer;
    moved integer;
BEGIN
    IF (SELECT count(*) FROM pg_attribute
         WHERE attrelid = to_regclass('practices') AND NOT attisdropped
           AND attname IN ('metadata', 'source_idempotency_key', 'practice_type_code')) <> 3
       OR (SELECT count(*) FROM pg_attribute
            WHERE attrelid = to_regclass('documents') AND NOT attisdropped
              AND attname = 'intake_idempotency_key') <> 1 THEN
        RAISE NOTICE '407: this schema has no practices to move (no table, no 404 columns or no document markers); none moved';
        RETURN;
    END IF;
    SELECT id INTO old_id FROM practice_types WHERE code = 'tax_close_pma_company';
    SELECT id INTO new_id FROM practice_types WHERE code = 'tax_npwp_closing';
    IF old_id IS NULL THEN
        RAISE NOTICE '407: no tax_close_pma_company type here; no practice moved';
        RETURN;
    END IF;
    FOR r IN
        SELECT p.id FROM practices p
         WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
           AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
           AND p.practice_type_id = old_id
           AND (p.status IS DISTINCT FROM 'on_process'
                OR EXISTS (SELECT 1 FROM practice_delivery_titles x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM practice_delivery_slots x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM practice_delivery_fingerprints x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM practice_delivery_completions x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM hr_delivery_bonus_events x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM hr_bonus_ledger x WHERE x.practice_id = p.id)
                OR EXISTS (SELECT 1 FROM documents x WHERE x.intake_idempotency_key LIKE 'case-delivery:' || p.id || ':%'))
         ORDER BY p.id
    LOOP
        RAISE NOTICE '407: practice % is not untouched (status or delivery evidence or bonus row); left as it is', r.id;
    END LOOP;

    UPDATE practices p
       SET practice_type_id = new_id,
           practice_type_code = CASE WHEN p.practice_type_code IS NULL THEN NULL ELSE 'tax_npwp_closing' END,
           metadata = jsonb_set(p.metadata, '{manual_tax_process,retyped_by_migration}', '407'::jsonb, true),
           updated_at = CURRENT_TIMESTAMP
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
       AND p.practice_type_id = old_id
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_titles x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_fingerprints x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM documents x WHERE x.intake_idempotency_key LIKE 'case-delivery:' || p.id || ':%');
    GET DIAGNOSTICS moved = ROW_COUNT;
    RAISE NOTICE '407: % practices moved to tax_npwp_closing', moved;
END $$;

-- === ROLLBACK ===
-- The moved practices go back to tax_close_pma_company only where they are still on_process with no delivery
-- evidence and no bonus row, and still carry retyped_by_migration 407 (the key is removed). Candidates are locked
-- first, the UPDATE is a fresh statement. The rate row goes only if no practice uses the type and no bonus receipt or
-- ledger row exists for the code, else it stays active with a NOTICE; the practice type is DELETED only if no practice uses it, else it stays, inactive, with a NOTICE (never deleted in use).
DO $$
BEGIN
    IF (SELECT count(*) FROM pg_attribute
         WHERE attrelid = to_regclass('practices') AND NOT attisdropped
           AND attname IN ('metadata', 'source_idempotency_key', 'practice_type_code')) <> 3
       OR (SELECT count(*) FROM pg_attribute
            WHERE attrelid = to_regclass('documents') AND NOT attisdropped
              AND attname = 'intake_idempotency_key') <> 1 THEN
        RAISE NOTICE '407: this schema has no practices to move (no table, no 404 columns or no document markers); none moved';
        RETURN;
    END IF;
    PERFORM 1 FROM practices p
      WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
        AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
        AND p.metadata -> 'manual_tax_process' ->> 'retyped_by_migration' = '407'
      ORDER BY p.id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF (SELECT count(*) FROM pg_attribute
         WHERE attrelid = to_regclass('practices') AND NOT attisdropped
           AND attname IN ('metadata', 'source_idempotency_key', 'practice_type_code')) <> 3
       OR (SELECT count(*) FROM pg_attribute
            WHERE attrelid = to_regclass('documents') AND NOT attisdropped
              AND attname = 'intake_idempotency_key') <> 1 THEN
        RAISE NOTICE '407: this schema has no practices to move (no table, no 404 columns or no document markers); none moved';
        RETURN;
    END IF;
    UPDATE practices p
       SET practice_type_id = (SELECT id FROM practice_types WHERE code = 'tax_close_pma_company'),
           practice_type_code = CASE WHEN p.practice_type_code IS NULL THEN NULL ELSE 'tax_close_pma_company' END,
           metadata = p.metadata #- '{manual_tax_process,retyped_by_migration}',
           updated_at = CURRENT_TIMESTAMP
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:close:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '404'
       AND p.metadata -> 'manual_tax_process' ->> 'retyped_by_migration' = '407'
       AND p.practice_type_id = (SELECT id FROM practice_types WHERE code = 'tax_npwp_closing')
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_titles x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_fingerprints x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM documents x WHERE x.intake_idempotency_key LIKE 'case-delivery:' || p.id || ':%');
END $$;
DO $$
DECLARE
    tid integer;
BEGIN
    SELECT id INTO tid FROM practice_types WHERE code = 'tax_npwp_closing';
    IF EXISTS (SELECT 1 FROM hr_delivery_bonus_events WHERE service_code = 'tax_npwp_closing')
       OR EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE practice_type_code = 'tax_npwp_closing') THEN
        RAISE NOTICE 'migration 407 rollback: a bonus receipt exists for tax_npwp_closing; its rate stays';
    ELSIF tid IS NOT NULL AND to_regclass('practices') IS NOT NULL
          AND EXISTS (SELECT 1 FROM practices WHERE practice_type_id = tid) THEN
        RAISE NOTICE 'migration 407 rollback: a practice still uses tax_npwp_closing; its rate stays, active';
    ELSE
        DELETE FROM hr_bonus_rates WHERE practice_type_code = 'tax_npwp_closing';
    END IF;
    IF tid IS NULL THEN RETURN; END IF;
    IF to_regclass('practices') IS NOT NULL
       AND EXISTS (SELECT 1 FROM practices WHERE practice_type_id = tid) THEN
        UPDATE practice_types SET is_active = false, updated_at = CURRENT_TIMESTAMP WHERE id = tid;
        RAISE NOTICE 'migration 407 rollback: tax_npwp_closing is used by a practice and stays, inactive';
    ELSE
        BEGIN
            DELETE FROM practice_types WHERE id = tid;
        EXCEPTION WHEN foreign_key_violation THEN
            UPDATE practice_types SET is_active = false, updated_at = CURRENT_TIMESTAMP WHERE id = tid;
            RAISE NOTICE 'migration 407 rollback: tax_npwp_closing is referenced and stays, inactive';
        END;
    END IF;
END $$;