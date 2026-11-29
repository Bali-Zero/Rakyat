-- depends: 400
-- Bonus reform G2a (owner rule 2026-11-29): a bonus month's proof may be uploaded until the 5th of the next
-- month; two reminder emails per person per month (first from the 30th, last on the 4th). This table is the
-- claim ledger that makes them idempotent across machines and restarts: one row per (month, person, kind),
-- claimed with INSERT ... ON CONFLICT before the send and marked sent/rejected/uncertain after it (every attempt
-- of a row carries the same provider idempotency key). Ids only, no names.
-- Release window: every object is new and read by nothing but the new image; the old image ignores it.
-- Rollback: a plain DROP (a reminder row is a log, not money; dropping it can only re-send a reminder).
CREATE TABLE IF NOT EXISTS hr_proof_reminders (
    id BIGSERIAL PRIMARY KEY,
    bonus_month DATE NOT NULL
        CHECK (bonus_month >= DATE '2026-11-01' AND EXTRACT(DAY FROM bonus_month) = 1),
    employee_id INTEGER NOT NULL REFERENCES hr_employees(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('first', 'last')),
    practice_ids INTEGER[] NOT NULL,
    status TEXT NOT NULL DEFAULT 'claimed' CHECK (status IN
        ('claimed', 'sent', 'rejected', 'uncertain', 'gave_up', 'skipped_empty')),
    attempts INTEGER NOT NULL DEFAULT 1,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ,
    UNIQUE (bonus_month, employee_id, kind)
);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE hr_proof_reminders TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS hr_proof_reminders;
