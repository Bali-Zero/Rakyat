-- depends: 399
-- HR bonus correction (owner decision 2026-12-04). Data only, ids and amounts only, no names.
--
-- One November 2026 practice bonus had already been paid: ledger row 669 (practice 1375, employee 7,
-- 200000 IDR). It was approved on 2026-12-02 before that was known, and the product rejects only a
-- PENDING row (POST /api/hr/bonuses/{id}/reject answers 409 on an approved one). This migration rejects it:
-- status 'rejected' plus a marker in notes, nothing else. hr_bonus_run_inputs reads only 'pending' and
-- 'approved' rows, so the November run can no longer pay it; the practice award path finds the row by
-- practice and employee whatever its status, so nothing awards it again.
--
-- The row is matched by id and then ASSERTED against the production measurement of 2026-12-05 (read-only,
-- scripts/pg.sh): practice 1375, employee 7, 200000 IDR, source 'practice', status 'approved', awarded in
-- November 2026 (Bali time), no notes, no salary period, no run, no deferral, and the November 2026 bonus
-- month still open (no run row). When a fact differs the migration gives a NOTICE and changes nothing: a
-- failing release_command would block every later deploy. A correction is a later migration. Only status,
-- notes and updated_at (the ledger's trigger) change; practice_id and employee_id are never in the SET, so
-- the practice and delivery-eligibility triggers do not fire. approved_by and approved_at keep the
-- approval that is being undone; the marker says who rejected it and why.
--
-- THIS MIGRATION NEVER WAITS. The allocation lock and the bonus month lock are try-locks raising 55P03,
-- the row is locked NOWAIT, and run_with_lock_retry retries the whole file. Do not add an EXCEPTION
-- handler: it could swallow the 55P03. Lock order is the HR writers' own (hr_service._lock_bonus_month):
-- allocation lock (shared, as reject_bonus takes it), bonus row, bonus month (shared, as every writer that
-- changes a month's money takes it; the run approval holds it exclusive, so the two never interleave).
--
-- Idempotent: once row 669 carries the marker, a second run is a NOTICE.
--
-- ROLLBACK, exactly: row 669 goes back to approved with notes NULL when it still carries the marker, is
-- still rejected, and the November 2026 bonus month is still open. Otherwise a NOTICE and nothing.
DO $$
DECLARE
    marker CONSTANT text := 'Rejected by migration 456: this bonus had already been paid (owner 2026-12-04)';
    r record;
    changed integer;
BEGIN
    IF to_regclass('hr_bonus_ledger') IS NULL OR to_regclass('hr_bonus_runs') IS NULL THEN
        RAISE NOTICE '456: no bonus ledger or bonus run table here; nothing rejected';
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE id = 669 AND status = 'rejected' AND notes = marker) THEN
        RAISE NOTICE '456: row 669 is already rejected; nothing changed';
        RETURN;
    END IF;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_payout_allocation')) THEN
        RAISE EXCEPTION '456: bonus payout allocation is busy' USING ERRCODE = '55P03';
    END IF;
    SELECT id, practice_id, employee_id, amount_idr, source, status::text AS status, notes,
           payroll_period_id, bonus_run_id, deferred_from,
           date_trunc('month', awarded_at AT TIME ZONE 'Asia/Makassar')::date AS award_month
      INTO r
      FROM hr_bonus_ledger WHERE id = 669
       FOR UPDATE NOWAIT;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-11')) THEN
        RAISE EXCEPTION '456: the 2026-11 bonus month is busy' USING ERRCODE = '55P03';
    END IF;

    IF r.id IS NULL
       OR r.practice_id IS DISTINCT FROM 1375 OR r.employee_id IS DISTINCT FROM 7
       OR r.amount_idr IS DISTINCT FROM 200000 OR r.source IS DISTINCT FROM 'practice'
       OR r.status IS DISTINCT FROM 'approved' OR r.notes IS NOT NULL
       OR r.payroll_period_id IS NOT NULL OR r.bonus_run_id IS NOT NULL OR r.deferred_from IS NOT NULL
       OR r.award_month IS DISTINCT FROM DATE '2026-11-01'
    THEN
        RAISE NOTICE '456: row 669 is not the measured row (found %); nothing rejected', to_jsonb(r);
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM hr_bonus_runs WHERE bonus_month = DATE '2026-11-01') THEN
        RAISE NOTICE '456: the November 2026 bonus run is already closed; nothing rejected';
        RETURN;
    END IF;

    UPDATE hr_bonus_ledger SET status = 'rejected', notes = marker
     WHERE id = 669 AND status = 'approved';
    GET DIAGNOSTICS changed = ROW_COUNT;
    RAISE NOTICE '456: % row rejected (669, 200000 IDR)', changed;
END $$;

-- === ROLLBACK ===
-- Same locks in the same order, then only the marked row comes back to approved while its month is open.
DO $$
DECLARE
    marker CONSTANT text := 'Rejected by migration 456: this bonus had already been paid (owner 2026-12-04)';
    restored integer;
BEGIN
    IF to_regclass('hr_bonus_ledger') IS NULL OR to_regclass('hr_bonus_runs') IS NULL THEN RETURN; END IF;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_payout_allocation')) THEN
        RAISE EXCEPTION '456: bonus payout allocation is busy' USING ERRCODE = '55P03';
    END IF;
    PERFORM 1 FROM hr_bonus_ledger WHERE id = 669 FOR UPDATE NOWAIT;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-11')) THEN
        RAISE EXCEPTION '456: the 2026-11 bonus month is busy' USING ERRCODE = '55P03';
    END IF;
    IF EXISTS (SELECT 1 FROM hr_bonus_runs WHERE bonus_month = DATE '2026-11-01') THEN
        RAISE NOTICE '456: the November 2026 bonus run is closed; row 669 stays rejected';
        RETURN;
    END IF;
    UPDATE hr_bonus_ledger SET status = 'approved', notes = NULL
     WHERE id = 669 AND status = 'rejected' AND notes = marker
       AND payroll_period_id IS NULL AND bonus_run_id IS NULL;
    GET DIAGNOSTICS restored = ROW_COUNT;
    RAISE NOTICE '456: % row restored to approved', restored;
END $$;
