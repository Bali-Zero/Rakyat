-- depends: 399
-- HR bonus correction (owner decision 2026-12-05). Data only, ids and amounts only, no names.
--
-- Three manual bonus rows were awarded on 2026-12-04 (Bali) for November and were paid outside the system
-- before the November bonus run: 897 (employee 2, 400000), 898 (employee 3, 1750000), 899 (employee 4,
-- 700000). They move to the November 2026 bonus month (awarded_at 2026-11-30 12:00 Bali, the noon the manual
-- form uses) and are recorded as paid, so neither the November run nor the December run can pay them again:
-- hr_bonus_run_inputs and hr_payroll_bonus_inputs read only 'pending' and 'approved' rows.
-- 399's ck_hr_bonus_paid_has_payout wants a payout for a paid row awarded from November 2026 on and no
-- bonus run exists (creating one would close November), so the rows are booked on the paid November 2026
-- salary period (44), as 394 booked rows 645-649. The November payslips are immutable and do not change:
-- the marker in notes says these three were paid outside them.
--
-- The rows are matched by id and ASSERTED against the production measurement of 2026-12-05 (read-only,
-- scripts/pg.sh): approved, manual, no practice, that employee and amount, no period, no run, no deferral,
-- no deferral cause, no notes, awarded at exactly 2026-12-04 04:00 UTC. When a fact differs, when the
-- November or the December bonus month is closed (a run exists for it), or when period 44 is not the paid
-- November 2026 salary, the migration gives a NOTICE and changes nothing: a failing release_command would
-- block every later deploy. A correction is a later migration. Only awarded_at, status, payroll_period_id,
-- notes and updated_at (the ledger's trigger) change; practice_id and employee_id are never in the SET, so
-- the practice triggers do not fire.
--
-- THIS MIGRATION NEVER WAITS. The allocation lock and the month locks are try-locks raising 55P03, the rows
-- and the period are locked NOWAIT, and run_with_lock_retry retries the whole file. Do not add an EXCEPTION
-- handler: it could swallow the 55P03. Lock order is the HR writers' own: allocation lock, bonus rows, month
-- locks (the November and December bonus months the rows enter and leave, shared like any writer adding to
-- a month; the November payroll month whose paid period they join, exclusive as 394), period row.
--
-- Idempotent: once the three rows carry the marker and are paid on period 44, a second run is a NOTICE.
--
-- ROLLBACK, exactly: the rows that still carry the marker, are still paid on period 44 and still awarded
-- 2026-11-30 04:00 UTC go back to approved, no period, notes NULL, awarded 2026-12-04 04:00 UTC. It refuses when the December bonus month
-- has been closed since: roll forward from there.
DO $$
DECLARE
    ids CONSTANT bigint[] := ARRAY[897, 898, 899];
    november_period CONSTANT integer := 44;
    old_awarded CONSTANT timestamptz := '2026-12-04 04:00:00+00';
    new_awarded CONSTANT timestamptz := '2026-11-30 04:00:00+00';
    marker CONSTANT text := 'Paid outside the system with the November 2026 bonuses; recorded on the paid November 2026 salary period by migration 456 (owner 2026-12-05)';
    already integer;
    matched integer;
    moved integer;
BEGIN
    IF to_regclass('hr_bonus_ledger') IS NULL OR to_regclass('hr_payroll_periods') IS NULL
       OR to_regclass('hr_bonus_runs') IS NULL OR to_regclass('hr_bonus_deferral_causes') IS NULL THEN
        RAISE NOTICE '456: no bonus ledger here; nothing changed';
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE id = ANY(ids)) THEN
        RAISE NOTICE '456: rows 897-899 do not exist here; nothing changed';
        RETURN;
    END IF;
    IF NOT pg_try_advisory_xact_lock(hashtext('hr_bonus_payout_allocation')) THEN
        RAISE EXCEPTION '456: bonus payout allocation is busy' USING ERRCODE = '55P03';
    END IF;
    PERFORM 1 FROM hr_bonus_ledger WHERE id = ANY(ids) ORDER BY id FOR UPDATE NOWAIT;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-11')) THEN
        RAISE EXCEPTION '456: the November 2026 bonus month is being closed' USING ERRCODE = '55P03';
    END IF;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-12')) THEN
        RAISE EXCEPTION '456: the December 2026 bonus month is being closed' USING ERRCODE = '55P03';
    END IF;
    IF NOT pg_try_advisory_xact_lock(hashtext('hr_payroll_month:2026-11')) THEN
        RAISE EXCEPTION '456: the November 2026 payroll month is busy' USING ERRCODE = '55P03';
    END IF;
    PERFORM 1 FROM hr_payroll_periods WHERE id = november_period FOR SHARE NOWAIT;

    SELECT count(*) INTO already FROM hr_bonus_ledger
     WHERE id = ANY(ids) AND notes = marker AND status = 'paid'
       AND payroll_period_id = november_period AND awarded_at = new_awarded;
    IF already = cardinality(ids) THEN
        RAISE NOTICE '456: rows 897-899 are already paid on period 44 in November; nothing changed';
        RETURN;
    END IF;
    IF hr_bonus_month_closed(DATE '2026-11-01') OR hr_bonus_month_closed(DATE '2026-12-01') THEN
        RAISE NOTICE '456: the November or the December 2026 bonus month is closed; nothing changed';
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM hr_payroll_periods
                   WHERE id = november_period AND payroll_year = 2026 AND payroll_month = 11
                     AND status = 'paid') THEN
        RAISE NOTICE '456: period 44 is not the paid November 2026 salary; nothing changed';
        RETURN;
    END IF;
    SELECT count(*) INTO matched FROM (VALUES
        (897::bigint, 2, 400000::bigint), (898::bigint, 3, 1750000::bigint), (899::bigint, 4, 700000::bigint)
    ) AS t(id, employee_id, amount_idr)
    JOIN hr_bonus_ledger b ON b.id = t.id AND b.employee_id = t.employee_id AND b.amount_idr = t.amount_idr
    WHERE b.status = 'approved' AND b.source = 'manual' AND b.practice_id IS NULL
      AND b.payroll_period_id IS NULL AND b.bonus_run_id IS NULL AND b.deferred_from IS NULL
      AND b.notes IS NULL AND b.awarded_at = old_awarded
      AND NOT EXISTS (SELECT 1 FROM hr_bonus_deferral_causes c WHERE c.bonus_id = b.id);
    IF matched <> cardinality(ids) THEN
        RAISE NOTICE '456: % of rows 897-899 match the measured facts (expected 3); nothing changed', matched;
        RETURN;
    END IF;
    UPDATE hr_bonus_ledger
       SET awarded_at = new_awarded, status = 'paid', payroll_period_id = november_period, notes = marker
     WHERE id = ANY(ids) AND status = 'approved' AND payroll_period_id IS NULL AND awarded_at = old_awarded;
    GET DIAGNOSTICS moved = ROW_COUNT;
    RAISE NOTICE '456: % rows moved to November 2026 and recorded as paid on period 44', moved;
END $$;

-- === ROLLBACK ===
-- Same locks in the same order, then only the marked rows still paid on period 44 come back.
DO $$
DECLARE
    ids CONSTANT bigint[] := ARRAY[897, 898, 899];
    november_period CONSTANT integer := 44;
    old_awarded CONSTANT timestamptz := '2026-12-04 04:00:00+00';
    new_awarded CONSTANT timestamptz := '2026-11-30 04:00:00+00';
    marker CONSTANT text := 'Paid outside the system with the November 2026 bonuses; recorded on the paid November 2026 salary period by migration 456 (owner 2026-12-05)';
BEGIN
    IF to_regclass('hr_bonus_ledger') IS NULL THEN RETURN; END IF;
    IF NOT EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE id = ANY(ids) AND notes = marker) THEN RETURN; END IF;
    IF NOT pg_try_advisory_xact_lock(hashtext('hr_bonus_payout_allocation')) THEN
        RAISE EXCEPTION '456: bonus payout allocation is busy' USING ERRCODE = '55P03';
    END IF;
    PERFORM 1 FROM hr_bonus_ledger WHERE id = ANY(ids) ORDER BY id FOR UPDATE NOWAIT;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-11')) THEN
        RAISE EXCEPTION '456: the November 2026 bonus month is being closed' USING ERRCODE = '55P03';
    END IF;
    IF NOT pg_try_advisory_xact_lock_shared(hashtext('hr_bonus_month:2026-12')) THEN
        RAISE EXCEPTION '456: the December 2026 bonus month is being closed' USING ERRCODE = '55P03';
    END IF;
    IF NOT pg_try_advisory_xact_lock(hashtext('hr_payroll_month:2026-11')) THEN
        RAISE EXCEPTION '456: the November 2026 payroll month is busy' USING ERRCODE = '55P03';
    END IF;
    IF hr_bonus_month_closed(DATE '2026-12-01') THEN
        RAISE EXCEPTION 'Preserve the closed December 2026 bonus month: roll migration 456 forward instead';
    END IF;
    UPDATE hr_bonus_ledger
       SET awarded_at = old_awarded, status = 'approved', payroll_period_id = NULL, notes = NULL
     WHERE id = ANY(ids) AND notes = marker AND status = 'paid' AND awarded_at = new_awarded
       AND payroll_period_id = november_period AND bonus_run_id IS NULL;
END $$;
