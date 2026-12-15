-- ============================================================
-- 484_reconciliation_lookup_indexes.sql
-- depends: 238
-- Indexes for the two lookups the accounting page repeats for every listed transfer, and for
-- every confirm, reopen and undo: the log rows of one bank transfer (with the reversal that may
-- cancel each of them), and the cash-out rows linked to a transfer or to an invoice.
-- 238 indexed reconciliation_log by practice and date only, and weekly_cashout by neither link.
--
-- Consumers: reconcile_service.STANDING_CONFIRMATION_SQL and TRANSFER_APPLIED_SQL (spliced in
-- the reconciliation inbox, the matching transfer and confirm_payment), the linked cash-out
-- reads of reconcile_service and invoice_evidence.
-- The tables hold hundreds of rows, so a plain CREATE INDEX inside the transaction is enough.
-- Idempotent (IF NOT EXISTS). On a schema without the tables (CI applies migrations_v2 to an
-- empty schema) it skips with a NOTICE, as 440 does. No row changes.
-- Date: 2026-12-15
-- ============================================================

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $migration$
BEGIN
    IF to_regclass('reconciliation_log') IS NULL OR to_regclass('weekly_cashout') IS NULL THEN
        RAISE NOTICE 'Migration 484: accounting tables not present; skipping (CI/fresh schema).';
        RETURN;
    END IF;

    CREATE INDEX IF NOT EXISTS idx_recon_log_bank_txn
        ON reconciliation_log (bank_txn_id);
    CREATE INDEX IF NOT EXISTS idx_recon_log_reversal_of
        ON reconciliation_log (reversal_of_id)
        WHERE reversal_of_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_cashout_bank_txn
        ON weekly_cashout (linked_bank_txn_id)
        WHERE linked_bank_txn_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS idx_cashout_invoice
        ON weekly_cashout (linked_invoice_id)
        WHERE linked_invoice_id IS NOT NULL;
END
$migration$;

-- === ROLLBACK ===
SET LOCAL lock_timeout = '5s';
DROP INDEX IF EXISTS idx_cashout_invoice;
DROP INDEX IF EXISTS idx_cashout_bank_txn;
DROP INDEX IF EXISTS idx_recon_log_reversal_of;
DROP INDEX IF EXISTS idx_recon_log_bank_txn;
