-- A practice at the authority (V4): the day it was filed, the authority's reference, the usual
-- window of its service in Indonesian working days, the day an answer is expected, the follow-ups
-- and the answer. New tables only. A practice has at most one filing without an answer.
CREATE TABLE practice_filings (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    filed_on date NOT NULL,
    authority_reference text CHECK (btrim(authority_reference) <> ''),
    usual_days_min integer,
    usual_days_max integer,
    expected_by date,
    answered_on date,
    answer text CHECK (answer IN ('issued', 'refused', 'more_documents')),
    recorded_by text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    answered_by text,
    CHECK ((usual_days_min IS NULL) = (usual_days_max IS NULL)),
    CHECK (usual_days_min IS NULL OR (usual_days_min >= 0 AND usual_days_min <= usual_days_max)),
    CHECK (expected_by IS NULL OR expected_by >= filed_on),
    CHECK ((answer IS NULL) = (answered_on IS NULL)),
    CHECK ((answer IS NULL) = (answered_by IS NULL)),
    CHECK (answered_on IS NULL OR answered_on >= filed_on)
);
CREATE UNIQUE INDEX practice_filings_one_open ON practice_filings (practice_id)
    WHERE answer IS NULL;
CREATE INDEX practice_filings_by_practice ON practice_filings (practice_id, filed_on DESC, id DESC);

CREATE TABLE practice_filing_followups (
    id bigserial PRIMARY KEY,
    filing_id bigint NOT NULL REFERENCES practice_filings(id) ON DELETE CASCADE,
    noted_on date NOT NULL,
    note text NOT NULL CHECK (btrim(note) <> ''),
    noted_by text NOT NULL,
    noted_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX practice_filing_followups_by_filing ON practice_filing_followups (filing_id, noted_on, id);

-- Read-only consumers see the new tables; guarded as in 396.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_filings, practice_filing_followups TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
LOCK TABLE practice_filings IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_filings) THEN
        RAISE EXCEPTION 'Filings exist; preserve them before rolling back';
    END IF;
END $$;
DROP TABLE practice_filing_followups;
DROP TABLE practice_filings;
