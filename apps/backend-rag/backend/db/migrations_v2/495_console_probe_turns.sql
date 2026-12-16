-- 495: one row per hour in which the backend took the turn to call the Claude Console once
-- (backend/services/hardening/console_probe.py).
--
-- The primary key IS the spending limit: turn is the number of the hour since 1970 on the clock of the
-- database, and the INSERT that takes it is one statement. However many processes run, restart or lose Redis,
-- an hour holds one call at most, also when the ledger of costs did not get its row.
-- outcome is 'answered' or a class of failure from a closed list, never a text. It is written for every turn, so a
-- failure before any seat was asked (no seat configured, no command line) is not lost, as it is in llm_cost_events.
-- NULL means that the process died between the two. About 8,800 rows a year, a few bytes each: nothing prunes them.

CREATE TABLE console_probe_turns (
    turn       bigint PRIMARY KEY,
    claimed_at timestamptz NOT NULL DEFAULT now(),
    outcome    text CHECK (outcome ~ '^[a-z0-9_-]{1,40}$')
);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE console_probe_turns TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- Only the turns go; what the calls cost stays in llm_cost_events. Without the table the probe makes no call.
DROP TABLE console_probe_turns;
