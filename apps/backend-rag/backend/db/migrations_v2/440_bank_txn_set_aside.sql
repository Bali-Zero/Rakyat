-- ============================================================
-- 440_bank_txn_set_aside.sql
-- depends: 238
-- A fifth reconciled_status for bank_transactions: 'set_aside'. The payments the sales agent's
-- clients make go to a place apart so they do not weigh on the accountant's daily work and the
-- owner computes the agent's margin there (owner decision 2026-12-01/02). Until now the
-- accountant parked them in 'ignored'.
--
-- ck_bank_txn_reconciled_status (238) admitted unmatched, matched, manual, ignored. This drops
-- it and adds it back with 'set_aside' as well. No row changes: the forward moves no data.
-- Consumers: reconcile_service.set_aside_transaction (writes the status), reopen_transaction,
-- cashout_service.list_bank_transactions, done_today_service and the accounting API.
-- Idempotent (DROP IF EXISTS, then ADD): applying it twice is safe. On a schema without the
-- table (CI applies migrations_v2 to an empty schema) it skips with a NOTICE, as 374 does.
-- Date: 2026-12-02
-- ============================================================

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $migration$
BEGIN
    IF to_regclass('bank_transactions') IS NULL THEN
        RAISE NOTICE 'Migration 440: bank_transactions not present; skipping (CI/fresh schema).';
        RETURN;
    END IF;

    ALTER TABLE bank_transactions DROP CONSTRAINT IF EXISTS ck_bank_txn_reconciled_status;
    ALTER TABLE bank_transactions
        ADD CONSTRAINT ck_bank_txn_reconciled_status
        CHECK (reconciled_status IN ('unmatched', 'matched', 'manual', 'ignored', 'set_aside'));
END
$migration$;

-- === ROLLBACK ===
-- A set-aside transfer goes back to 'ignored' (its log row keeps the reason), then the
-- four-value check of 238 is restored.
DO $migration$
BEGIN
    IF to_regclass('bank_transactions') IS NULL THEN
        RAISE NOTICE 'Rollback 440: bank_transactions not present; skipping.';
        RETURN;
    END IF;

    UPDATE bank_transactions SET reconciled_status = 'ignored' WHERE reconciled_status = 'set_aside';
    ALTER TABLE bank_transactions DROP CONSTRAINT IF EXISTS ck_bank_txn_reconciled_status;
    ALTER TABLE bank_transactions
        ADD CONSTRAINT ck_bank_txn_reconciled_status
        CHECK (reconciled_status IN ('unmatched', 'matched', 'manual', 'ignored'));
END
$migration$;
