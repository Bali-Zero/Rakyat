-- depends: 424
-- A person's decision on a proposed document reuse; confirmations are an append-only log.
CREATE TABLE practice_document_reuse_decisions (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    from_practice_id integer REFERENCES practices(id) ON DELETE SET NULL,
    document_id integer REFERENCES documents(id) ON DELETE SET NULL,
    state text NOT NULL CHECK (state IN ('confirmed', 'declined')),
    decided_by text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX practice_document_reuse_declined_idx
    ON practice_document_reuse_decisions (practice_id, document_type, from_practice_id)
    WHERE state = 'declined';

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_document_reuse_decisions TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE practice_document_reuse_decisions;
