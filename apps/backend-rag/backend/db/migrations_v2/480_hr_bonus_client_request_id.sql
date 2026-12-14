-- ============================================================
-- 480_hr_bonus_client_request_id.sql
-- A manual bonus entered on kita can carry the client's idempotency
-- key: hr_bonus_ledger gains an optional client_request_id (UUID) with
-- a partial unique index, so a retry of an unconfirmed "Add bonus"
-- submit cannot create the same bonus twice.
-- Date: 2026-12-14
--
-- The Add bonus dialog keeps the draft when the answer is lost
-- (timeout, 502, network drop) and the user can press Add bonus again.
-- The dialog now sends one client_request_id per attempted payload
-- (same payload retried -> same id, like the editorial entry dialog);
-- this column is where the server remembers it.
--
-- Partial index, never a full UNIQUE: rows without a key (every
-- existing row, practice bonuses, manual bonuses from older clients)
-- stay outside it, because NULL never collides in a unique index.
-- One key therefore names at most one bonus forever.
--
-- hr_bonus_ledger is created by the legacy python migration_068, not by
-- a v2 file: a database without it must FAIL here. CI builds it in
-- scripts/ci_bootstrap_schema.py.
--
-- Idempotent by construction: ADD COLUMN IF NOT EXISTS and
-- CREATE UNIQUE INDEX IF NOT EXISTS make a re-apply a no-op.
--
-- Must be kept in sync with:
--   - backend/app/services/hr/hr_service.py (create_manual_bonus)
--   - backend/app/routers/hr.py (ManualBonusCreate.client_request_id)
-- ============================================================

SET lock_timeout = '5s';
SET statement_timeout = '60s';

ALTER TABLE hr_bonus_ledger ADD COLUMN IF NOT EXISTS client_request_id UUID;

COMMENT ON COLUMN hr_bonus_ledger.client_request_id IS
    'Idempotency key the kita client generated for one manual-bonus submit; a retry of the same payload reuses it and must not insert twice. Admin write only, never served.';

-- CREATE INDEX CONCURRENTLY cannot run in the migration transaction;
-- a plain CREATE UNIQUE INDEX here is fine: the table is small and the
-- runner's lock_timeout bounds the wait.
CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_bonus_client_request_id
    ON hr_bonus_ledger (client_request_id)
    WHERE client_request_id IS NOT NULL;

-- === ROLLBACK ===
DROP INDEX IF EXISTS uq_hr_bonus_client_request_id;
ALTER TABLE hr_bonus_ledger DROP COLUMN IF EXISTS client_request_id;
