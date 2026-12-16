-- depends: 468
-- 470: the desk's openings, and the year end a claim was made under (spec BLOCK-3-TAX sections 5.2 and 5.8, slice
-- B3-4). duty_open_requests holds one row per desk opening (POST /api/crm/duties/open): a replay of the request finds
-- it and opens nothing. A claim has no request id of its own (5.2); a desk opening's ledger is this table.
-- practice_periods.fiscal_year_end_at_claim is the company's fiscal year end (MM-DD), as the engine reads it
-- (companies.custom_fields.fiscal_year_end when valid, else 12-31), when the claim was recorded, so the duty reads can
-- list an annual claim whose company's year end has changed since under To review (owner ruling of 2026-12-09 05:29
-- WITA). NULL means not recorded (a claim written by a machine still on the previous release during the rolling deploy)
-- and is never flagged. The backfill gives every existing claim its company's year end of today; on 2026-12-09 no
-- company has one set (Q46), so every row gets 12-31. custom_fields is read through to_jsonb(), so a json column (the
-- SQLModel bootstrap) and a jsonb one read alike; anything but an object with a valid MM-DD value reads as 12-31.

CREATE TABLE duty_open_requests (
    request_id uuid PRIMARY KEY,
    practice_id int NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    requested_by text NOT NULL,
    requested_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE practice_periods
    ADD COLUMN fiscal_year_end_at_claim text
    CONSTRAINT practice_periods_fiscal_year_end_at_claim_check CHECK (
        fiscal_year_end_at_claim ~ '^((0[13578]|1[02])-(0[1-9]|[12][0-9]|3[01])|(0[469]|11)-(0[1-9]|[12][0-9]|30)|02-(0[1-9]|[12][0-9]))$'
    );

UPDATE practice_periods pp
SET fiscal_year_end_at_claim = CASE
        WHEN (to_jsonb(c.custom_fields) ->> 'fiscal_year_end')
             ~ '^((0[13578]|1[02])-(0[1-9]|[12][0-9]|3[01])|(0[469]|11)-(0[1-9]|[12][0-9]|30)|02-(0[1-9]|[12][0-9]))$'
        THEN to_jsonb(c.custom_fields) ->> 'fiscal_year_end'
        ELSE '12-31'
    END
FROM companies c
WHERE c.id = pp.company_id;

-- Read-only consumers see the new table; guarded as in 441, 468 and 469. The new column is covered by 468's grant on
-- practice_periods (a table-level SELECT covers every column, later ones included).
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE duty_open_requests TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- The openings' ledger and the recorded year ends go; claims, practices and decisions stay. Roll back before 469 and 468.
ALTER TABLE practice_periods DROP COLUMN fiscal_year_end_at_claim;
DROP TABLE duty_open_requests;
