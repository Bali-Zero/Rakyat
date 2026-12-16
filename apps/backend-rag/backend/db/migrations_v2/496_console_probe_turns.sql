-- 496: one row per hour in which the backend took the turn to call the Claude Console once
-- (backend/services/hardening/console_probe.py).
--
-- The primary key limits the calls: turn is the number of the hour since 1970 on the clock of the database, and
-- the INSERT that takes it is one statement. However many processes run, restart or lose Redis, such an hour holds
-- one call at most, also when the ledger of costs did not get its row.
-- outcome is 'answered' or a class of failure. The closed list of classes is in the code (failure_class in
-- backend/llm/claude_oauth_client.py); the CHECK holds the shape only, one short word and never a sentence. A failure
-- before any seat was asked (no seat configured, no command line) is written here and not in llm_cost_events.
-- tokens_in is the prompt of an answered call as the API counted it. Over the limit of the code the outcome is
-- 'too_dear' and no turn is taken for 31 days from that row.
-- NULL: the call is under way, or nobody wrote how it ended (the process stopped or died, or a write failed). After a
-- few of these in 31 days (MAX_UNWRITTEN in the code) no turn is taken either: nobody knows what those calls took.
-- About 8,800 rows a year, a few bytes each: nothing prunes them.

CREATE TABLE console_probe_turns (
    turn       bigint PRIMARY KEY,
    claimed_at timestamptz NOT NULL DEFAULT now(),
    outcome    text CHECK (outcome ~ '^[a-z0-9_-]{1,40}$'),
    tokens_in  integer
);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE console_probe_turns TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- Only the turns go; what the calls cost stays in llm_cost_events. Without the table the probe makes no call.
DROP TABLE console_probe_turns;
