-- depends: 454
-- 473: company-file reuse (spec BLOCK-2-COMPANY section 5, slice B2-7). Two new tables, no ALTER on any existing table.
-- service_document_company_types says which company-file type can fill a card key (rule 2); six house rows. Left out on purpose:
-- premises_lease_agreement, sertifikat_standar (rule 5: a fact of a premises) and company_bank_statement (period-bound).
-- practice_company_document_reuse_decisions is a person's decision on a company-file proposal, append-only: a withdrawal is a row
-- that ends a confirmation, never an UPDATE or DELETE. company_id is a plain id, no foreign key, on purpose (as 454's
-- from_practice_id): a decision is inserted while the practice row is locked and a key on the company would add a second lock.
-- company_document_id is a real key, ON DELETE SET NULL: a company paper that is deleted leaves the decision, shown as "removed".
-- Rollback limit: refused while any decision exists (as 459 and 461); the slots those decisions filled would otherwise stay
-- verified with no record of why.

CREATE TABLE service_document_company_types (
    document_type varchar(50) NOT NULL,
    company_document_type varchar(100) NOT NULL,
    source text NOT NULL CHECK (source IN ('house')),
    PRIMARY KEY (document_type, company_document_type)
);

INSERT INTO service_document_company_types (document_type, company_document_type, source) VALUES
    ('company_nib', 'nib', 'house'),
    ('establishment_decree', 'sk_decree', 'house'),
    ('establishment_decree', 'sk_menhumkam', 'house'),
    ('company_deed', 'akta_pendirian', 'house'),
    ('company_deed', 'akta_perubahan', 'house'),
    ('company_npwp', 'npwp', 'house');

CREATE TABLE practice_company_document_reuse_decisions (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    company_id integer NOT NULL,
    company_document_id integer REFERENCES company_documents(id) ON DELETE SET NULL,
    state text NOT NULL CHECK (state IN ('confirmed', 'declined', 'withdrawn')),
    ends_decision_id bigint REFERENCES practice_company_document_reuse_decisions(id),
    decided_by text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((state = 'withdrawn') = (ends_decision_id IS NOT NULL))
);

CREATE UNIQUE INDEX practice_company_reuse_declined_idx
    ON practice_company_document_reuse_decisions (practice_id, document_type, company_document_id)
    WHERE state = 'declined';
CREATE UNIQUE INDEX practice_company_reuse_withdrawn_idx
    ON practice_company_document_reuse_decisions (ends_decision_id)
    WHERE state = 'withdrawn';
CREATE INDEX practice_company_reuse_slot_idx
    ON practice_company_document_reuse_decisions (practice_id, document_type, id);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE service_document_company_types, practice_company_document_reuse_decisions
            TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
LOCK TABLE practice_company_document_reuse_decisions IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions) THEN
        RAISE EXCEPTION 'Company-file reuse decisions exist; preserve them before rolling back';
    END IF;
END $$;
DROP TABLE practice_company_document_reuse_decisions;
DROP TABLE service_document_company_types;
