-- 428: the subject company of a practice (spec CROSS-BLOCK-DIMENSIONS section 5, slice D3c-a). The
-- company a practice is ABOUT, set by staff from the companies actively linked to the practice's client. It is
-- NOT the payer: practices.invoice_company_id (migration 356) stays the company the invoice is addressed to,
-- and nothing here reads it or writes it. One subject per practice at most; no practice has one until a person
-- sets it, so there is no backfill and no ALTER on any existing table. It needs no table of another
-- migration of this directory, so it declares no dependency.
-- A practice that is deleted takes its row with it; a company that is deleted takes the rows that point at it.
-- The companies table is a legacy table that no file of db/migrations_v2 creates. Migration 383 references
-- it without a guard and this one does the same (356 skips itself on a schema that has no such table; here
-- a schema without it fails the migration). The forward half runs once: the table is new.

CREATE TABLE practice_subject_company (
    practice_id integer PRIMARY KEY REFERENCES practices(id) ON DELETE CASCADE,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    set_by varchar(255) NOT NULL,
    set_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX practice_subject_company_company_idx ON practice_subject_company (company_id);

-- Read-only consumers see the new table; guarded as in 396.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE practice_subject_company TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE practice_subject_company;
