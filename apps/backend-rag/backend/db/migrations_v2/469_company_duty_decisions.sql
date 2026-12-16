-- depends: 468
-- 469: the decisions a person takes on a company's recurring duty (spec BLOCK-3-TAX section 5.2, slice B3-3). One row
-- per decision: not_needed (this period is not done for this company), stop_from (nothing from this period on) and
-- resume (proposals restart at this period). Keyed by company, duty and period like a claim; append-only; a request id
-- makes a replayed decision find the first one. Created here because both duty reads (the desk and the company
-- history) honour it; it stays empty until B3-4's write route fills it. The latest-decision index serves both reads.
-- No ALTER on an existing table. The forward half runs once: the table is new.

CREATE TABLE company_duty_decisions (
    id bigserial PRIMARY KEY,
    company_id int NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    duty_key varchar(40) NOT NULL REFERENCES duty_kinds(key),
    period_key text NOT NULL CHECK (period_key ~ '^([0-9]{4}-(0[1-9]|1[0-2])|[0-9]{4}-Q[1-4]|FY[0-9]{4})$'),
    decision text NOT NULL CHECK (decision IN ('not_needed', 'stop_from', 'resume')),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    request_id uuid UNIQUE,
    decided_by text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX company_duty_decisions_latest ON company_duty_decisions
    (company_id, duty_key, decided_at DESC, id DESC);

-- Read-only consumers see the new table; guarded as in 441 and 468.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE company_duty_decisions TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- The decisions go with the table. 468's rollback drops duty_kinds, which this table references: 469 rolls back first.
DROP TABLE company_duty_decisions;
