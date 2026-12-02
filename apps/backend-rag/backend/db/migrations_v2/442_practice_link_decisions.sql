-- depends: 441
-- 442: a decision on a link of a practice (D5b-A). A person says "later" or "not needed" about a service
-- that a practice may lead to (a link of 441), with a reason; the decision belongs to ONE practice and ONE
-- link, as an answer belongs to one practice. It is a note for people: nothing else is computed from it.
-- link_id has no cascade on purpose: a link is switched off (active = false), never deleted.

CREATE TABLE practice_link_decisions (
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    link_id bigint NOT NULL REFERENCES service_links(id),
    state text NOT NULL CHECK (state IN ('later', 'not_needed')),
    reason text CHECK (reason IS NULL OR (btrim(reason) <> '' AND char_length(reason) <= 500)),
    decided_by text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (practice_id, link_id),
    CHECK (state <> 'not_needed' OR reason IS NOT NULL)
);

-- Read-only consumers see the new table; guarded as in 441.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_link_decisions TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- 441's rollback drops service_links and must NOT run while this table exists: this half goes first.
DROP TABLE practice_link_decisions;
