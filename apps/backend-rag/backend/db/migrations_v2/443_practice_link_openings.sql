-- depends: 442
-- 443: what was opened from a link of a practice (D5b-B). A person opens a linked service from a practice with
-- one click: a new practice of a type of the link's to-group. One row per opening, written in the same
-- transaction as the practice it opened, so a practice and its opening row exist together or not at all.
-- request_id is one intention to open: a replay of it finds this row and opens nothing.
-- Deleting an opened practice deletes its opening row (the link then reads as not opened); deleting the source
-- practice deletes its opening rows and leaves the practices it opened. link_id has no cascade on purpose: a link
-- is switched off (active = false), never deleted.

CREATE TABLE practice_link_openings (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    link_id bigint NOT NULL REFERENCES service_links(id),
    request_id uuid NOT NULL UNIQUE,
    opened_practice_id integer NOT NULL UNIQUE REFERENCES practices(id) ON DELETE CASCADE,
    acknowledged_early boolean NOT NULL DEFAULT false,
    notify_requested boolean NOT NULL DEFAULT false,
    opened_by text NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    CHECK (opened_practice_id <> practice_id)
);

CREATE INDEX practice_link_openings_source ON practice_link_openings (practice_id, link_id);

-- Read-only consumers see the new table; guarded as in 441.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_link_openings TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- This half goes before 441's, whose rollback drops service_links: this table holds a foreign key on it.
DROP TABLE practice_link_openings;
