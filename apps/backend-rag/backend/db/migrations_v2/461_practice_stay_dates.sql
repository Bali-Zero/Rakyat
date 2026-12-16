-- The clock after delivery (V5): the day the client enters Indonesia on a delivered visa, proposed
-- or confirmed, and what staff answered about the extension. The end of stay and the extension day
-- are derived at read time from the visa card and never stored. New table only; one row per practice.
CREATE TABLE practice_stay_dates (
    practice_id integer PRIMARY KEY REFERENCES practices(id) ON DELETE CASCADE,
    entry_date date NOT NULL,
    entry_source text NOT NULL CHECK (entry_source IN ('proposed', 'confirmed')),
    written_by text NOT NULL CHECK (btrim(written_by) <> ''),
    written_at timestamptz NOT NULL DEFAULT now(),
    confirmed_by text,
    confirmed_at timestamptz,
    extension text CHECK (extension IN ('opened', 'not_needed')),
    extension_practice_id integer REFERENCES practices(id) ON DELETE SET NULL,
    extension_by text,
    extension_at timestamptz,
    CHECK ((entry_source = 'confirmed') = (confirmed_by IS NOT NULL)),
    CHECK ((confirmed_by IS NULL) = (confirmed_at IS NULL)),
    CHECK ((extension IS NULL) = (extension_by IS NULL)),
    CHECK ((extension_by IS NULL) = (extension_at IS NULL)),
    CHECK (extension_practice_id IS NULL OR extension IS NOT DISTINCT FROM 'opened'),
    CHECK (extension_practice_id IS NULL OR extension_practice_id <> practice_id)
);
CREATE UNIQUE INDEX practice_stay_dates_one_extension ON practice_stay_dates (extension_practice_id)
    WHERE extension_practice_id IS NOT NULL;

-- Read-only consumers see the new table; guarded as in 396 and 459.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_stay_dates TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
LOCK TABLE practice_stay_dates IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_stay_dates) THEN
        RAISE EXCEPTION 'Stay dates exist; preserve them before rolling back';
    END IF;
END $$;
DROP TABLE practice_stay_dates;
