-- depends: 499
-- Migration 500: broker_jobs accepts a job that no WhatsApp message owns (mode 'web').
--
-- The public visa chat falls back to the ChatGPT bridge when every Console seat fails (owner order
-- 2026-12-24). Its question has no wa_outbox row and no meta_inbox thread, so the two parent columns
-- become nullable for that mode only: a 'serve' or 'shadow' row still cannot exist without both.
-- broker_jobs_shadow_needs_expiry (migration 270) already asks an expires_at of every mode but 'serve'.
-- Schema only, no row is rewritten. Numbered 500: 499 is the last migration on main when this was written.

ALTER TABLE broker_jobs ALTER COLUMN outbox_id DROP NOT NULL;
ALTER TABLE broker_jobs ALTER COLUMN thread_id DROP NOT NULL;

ALTER TABLE broker_jobs DROP CONSTRAINT IF EXISTS broker_jobs_mode_check;
ALTER TABLE broker_jobs
    ADD CONSTRAINT broker_jobs_mode_check CHECK (mode IN ('serve', 'shadow', 'web'));

ALTER TABLE broker_jobs DROP CONSTRAINT IF EXISTS broker_jobs_parents_match_mode;
ALTER TABLE broker_jobs
    ADD CONSTRAINT broker_jobs_parents_match_mode CHECK (
        (mode = 'web' AND outbox_id IS NULL AND thread_id IS NULL)
        OR (mode <> 'web' AND outbox_id IS NOT NULL AND thread_id IS NOT NULL)
    );

-- === ROLLBACK ===
DELETE FROM broker_jobs WHERE mode = 'web';
ALTER TABLE broker_jobs DROP CONSTRAINT IF EXISTS broker_jobs_parents_match_mode;
ALTER TABLE broker_jobs DROP CONSTRAINT IF EXISTS broker_jobs_mode_check;
ALTER TABLE broker_jobs
    ADD CONSTRAINT broker_jobs_mode_check CHECK (mode IN ('serve', 'shadow'));
ALTER TABLE broker_jobs ALTER COLUMN outbox_id SET NOT NULL;
ALTER TABLE broker_jobs ALTER COLUMN thread_id SET NOT NULL;
