-- 424: the case of a practice (spec CROSS-BLOCK-DIMENSIONS section 5, slice D3a). A case groups the
-- practices that serve one goal of one party (the investor permit, the dependents' permits and the
-- company set-up of one client), so that each practice page can say "Part of: <case>, 2 of 7 done" and
-- link to the others. Staff propose and confirm a case; nothing groups practices on its own. A practice
-- is in one case at most. Three new tables; no ALTER on practices or any other existing table.
-- Three deliberate differences from the table sketch of the design:
--   * No client_id on the case. The client of a case is the client of its members; a stored copy could
--     drift from them. "Same client" is enforced when a practice is added.
--   * No closed_at and no waits_for_* columns. Nothing writes them in this slice; a case is open when it
--     has an open member, computed on read. The slice that writes those columns adds them.
--   * practice_case_declines is not in the sketch: a proposal can be declined, and the decline has to be
--     remembered somewhere. It silences the proposal of ONE practice and nothing else.
-- A practice that is deleted leaves its case; a case that is deleted leaves no member (ON DELETE
-- CASCADE both ways). The forward half runs once: the tables are new, so it is not guarded.

CREATE TABLE practice_cases (
    id bigserial PRIMARY KEY,
    title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 120),
    created_by varchar(255) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE practice_case_members (
    case_id bigint NOT NULL REFERENCES practice_cases(id) ON DELETE CASCADE,
    practice_id integer NOT NULL UNIQUE REFERENCES practices(id) ON DELETE CASCADE,
    added_by varchar(255) NOT NULL,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, practice_id)
);

CREATE TABLE practice_case_declines (
    practice_id integer PRIMARY KEY REFERENCES practices(id) ON DELETE CASCADE,
    declined_by varchar(255) NOT NULL,
    declined_at timestamptz NOT NULL DEFAULT now()
);

-- Read-only consumers see the new tables; guarded as in 396.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_cases, practice_case_members,
            practice_case_declines TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE practice_case_declines;
DROP TABLE practice_case_members;
DROP TABLE practice_cases;
