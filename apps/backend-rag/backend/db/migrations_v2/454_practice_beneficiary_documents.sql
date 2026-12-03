-- A staff-reviewed personal document can support another client's practice.
-- This relation is internal. It neither transfers the file nor fills a delivery slot.
CREATE TABLE IF NOT EXISTS practice_beneficiary_documents (
    practice_id INTEGER NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    file_id TEXT NOT NULL CHECK (file_id <> ''),
    reviewed_by TEXT NOT NULL,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    withdrawn_at TIMESTAMPTZ,
    withdrawn_by TEXT,
    CHECK ((withdrawn_at IS NULL) = (withdrawn_by IS NULL)),
    PRIMARY KEY (practice_id, document_id)
);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON practice_beneficiary_documents TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- Keep existing audit evidence when rolling back an application release.
LOCK TABLE practice_beneficiary_documents IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_beneficiary_documents) THEN
        RAISE EXCEPTION 'Reviewed document links exist; preserve them before rolling back';
    END IF;
END $$;
DROP TABLE practice_beneficiary_documents;
