-- depends: 356, 381, 428, 441
-- 468: the period identity of a practice (spec BLOCK-3-TAX section 5, slice B3-2). A period is the tax or reporting
-- period the work discharges (2026-11, 2026-Q4, FY2026), not the month the work is done in. Three tables: duty_kinds
-- (what a recurring duty is, keyed by its D5 group of 441), duty_claimers (which practice types may hold a claim on a
-- duty, retired tiers included so their open practices can take a period) and practice_periods (one practice
-- discharges one company's duty for one period; the partial unique index on (company, duty, period) among live claims is
-- the dedup, whoever writes). Rows resolved by service_groups.key and practice_types.code, never by an id: a group or a
-- code absent from a database gets nothing and does not fail. The backfill writes the 30 monthly claims of the manual
-- import of 2026-11-30 (metadata.manual_tax_process.fiscal_month, company = invoice_company_id) and the 9 LKPM Q3 2026
-- claims of the historical import (381; discharged on the completion date, receipts parsed from the record); a key with
-- two candidates is skipped with a NOTICE naming them; no subject is set and no practice is written. No ALTER on an
-- existing table. The forward half runs once: the tables are new.

CREATE TABLE duty_kinds (
    key varchar(40) PRIMARY KEY REFERENCES service_groups(key),
    unit text NOT NULL CHECK (unit IN ('month', 'quarter', 'year')),
    rule_ids text[] NOT NULL CHECK (cardinality(rule_ids) >= 1),
    opens text NOT NULL CHECK (opens IN ('period_start', 'period_end')),
    look_back int NOT NULL CHECK (look_back BETWEEN 1 AND 12)
);

CREATE TABLE duty_claimers (
    duty_key varchar(40) NOT NULL REFERENCES duty_kinds(key),
    practice_type_id int NOT NULL REFERENCES practice_types(id),
    PRIMARY KEY (duty_key, practice_type_id)
);

CREATE TABLE practice_periods (
    id bigserial PRIMARY KEY,
    practice_id int NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    company_id int NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    duty_key varchar(40) NOT NULL REFERENCES duty_kinds(key),
    period_key text NOT NULL CHECK (period_key ~ '^([0-9]{4}-(0[1-9]|1[0-2])|[0-9]{4}-Q[1-4]|FY[0-9]{4})$'),
    discharged_on date,
    discharge_references text[],
    discharged_by text,
    released_at timestamptz,
    recorded_by text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((discharged_on IS NULL) = (discharged_by IS NULL)),
    CHECK (discharge_references IS NULL OR (discharged_on IS NOT NULL AND cardinality(discharge_references) >= 1))
);

CREATE UNIQUE INDEX practice_periods_one_live ON practice_periods (company_id, duty_key, period_key)
    WHERE released_at IS NULL;
CREATE INDEX practice_periods_by_practice ON practice_periods (practice_id);

-- Read-only consumers see the new tables; guarded as in 441.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE duty_kinds, duty_claimers, practice_periods TO nuzantara_readonly;
    END IF;
END $$;

-- Duties: three, each only where its group exists (a group absent from a database inserts nothing).
INSERT INTO duty_kinds (key, unit, rule_ids, opens, look_back)
SELECT v.key, v.unit, v.rule_ids::text[], v.opens, v.look_back
FROM (VALUES
    ('monthly_tax', 'month', '{pph21_payment,pph23_26_payment,pph25_installment,spt_masa_pph21,spt_masa_pph23_26,spt_masa_ppn}', 'period_start', 3),
    ('investment_report', 'quarter', '{lkpm_quarterly}', 'period_end', 2),
    ('annual_company_tax', 'year', '{spt_tahunan_badan}', 'period_end', 1)
) AS v(key, unit, rule_ids, opens, look_back)
JOIN service_groups g ON g.key = v.key
ON CONFLICT (key) DO NOTHING;

-- Claimers: the members of the duty's own group, then the retired tiers and the bundled tiers by code. No
-- is_active filter: a retired claimer is a claimer. A code that is absent from a database inserts nothing.
INSERT INTO duty_claimers (duty_key, practice_type_id)
SELECT k.key, m.practice_type_id
FROM duty_kinds k
JOIN service_group_members m ON m.group_key = k.key
UNION
SELECT v.duty_key, pt.id
FROM (VALUES
    ('monthly_tax', 'tax_monthly_basic_100_200'),
    ('monthly_tax', 'tax_monthly_basic_200_plus'),
    ('monthly_tax', 'tax_monthly_bundled_100_200'),
    ('monthly_tax', 'tax_monthly_bundled_200_plus'),
    ('investment_report', 'tax_monthly_bundled_0_50'),
    ('investment_report', 'tax_monthly_bundled_50_100'),
    ('investment_report', 'tax_monthly_bundled_100_150'),
    ('investment_report', 'tax_monthly_bundled_150_200'),
    ('investment_report', 'tax_monthly_bundled_200_250'),
    ('investment_report', 'tax_monthly_bundled_250_300'),
    ('investment_report', 'tax_monthly_bundled_300_350'),
    ('investment_report', 'tax_monthly_bundled_350_400'),
    ('investment_report', 'tax_monthly_bundled_400_plus'),
    ('investment_report', 'tax_monthly_bundled_100_200'),
    ('investment_report', 'tax_monthly_bundled_200_plus'),
    ('investment_report', 'tax_lkpm_quarterly_historical'),
    ('annual_company_tax', 'tax_monthly_bundled_0_50'),
    ('annual_company_tax', 'tax_monthly_bundled_50_100'),
    ('annual_company_tax', 'tax_monthly_bundled_100_150'),
    ('annual_company_tax', 'tax_monthly_bundled_150_200'),
    ('annual_company_tax', 'tax_monthly_bundled_200_250'),
    ('annual_company_tax', 'tax_monthly_bundled_250_300'),
    ('annual_company_tax', 'tax_monthly_bundled_300_350'),
    ('annual_company_tax', 'tax_monthly_bundled_350_400'),
    ('annual_company_tax', 'tax_monthly_bundled_400_plus'),
    ('annual_company_tax', 'tax_monthly_bundled_100_200'),
    ('annual_company_tax', 'tax_monthly_bundled_200_plus')
) AS v(duty_key, code)
JOIN duty_kinds k ON k.key = v.duty_key
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (duty_key, practice_type_id) DO NOTHING;

-- Backfill: the claims the two imports already made. practices.metadata is read through to_jsonb(p), so a database
-- whose practices table has no metadata column (a fresh CI schema) yields no candidates instead of a parse error. The company is the practice's subject when it has one, else
-- its invoice company; the practice's type must be a claimer of the duty; a cancelled practice and a company that
-- does not exist are left out. The candidates sit in a temporary table so the NOTICE and the insert read the same rows.
CREATE TEMP TABLE pp_468_candidates AS
SELECT 'monthly_tax'::text AS duty_key,
       coalesce(s.company_id, p.invoice_company_id) AS company_id,
       to_jsonb(p)->'metadata'->'manual_tax_process'->>'fiscal_month' AS period_key,
       p.id AS practice_id,
       NULL::date AS discharged_on,
       NULL::text[] AS discharge_references
FROM practices p
JOIN practice_types pt ON pt.id = p.practice_type_id
JOIN duty_claimers dc ON dc.duty_key = 'monthly_tax' AND dc.practice_type_id = p.practice_type_id
LEFT JOIN practice_subject_company s ON s.practice_id = p.id
JOIN companies c ON c.id = coalesce(s.company_id, p.invoice_company_id)
WHERE pt.category IN ('tax_monthly', 'tax_monthly_bundled')
  AND to_jsonb(p)->'metadata'->'manual_tax_process'->>'fiscal_month' ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'
  AND p.invoice_company_id IS NOT NULL
  AND lower(btrim(p.status)) NOT IN ('cancelled', 'canceled')
UNION ALL
SELECT 'investment_report'::text,
       coalesce(s.company_id, p.invoice_company_id),
       (to_jsonb(p)->'metadata'->'historical_tax_completion'->>'fiscal_year') || '-' || (to_jsonb(p)->'metadata'->'historical_tax_completion'->>'fiscal_period'),
       p.id,
       CASE WHEN left(to_jsonb(p)->'metadata'->'historical_tax_completion'->>'completed_at_wita', 10)
                 ~ '^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$'
            THEN left(to_jsonb(p)->'metadata'->'historical_tax_completion'->>'completed_at_wita', 10)::date END,
       NULLIF(ARRAY(
           SELECT t.m[1]
           FROM regexp_matches(to_jsonb(p)->'metadata'->'historical_tax_completion'->>'source', '(LK[0-9]+)', 'g') WITH ORDINALITY AS t(m, n)
           ORDER BY t.n
       ), ARRAY[]::text[])
FROM practices p
JOIN practice_types pt ON pt.id = p.practice_type_id
JOIN duty_claimers dc ON dc.duty_key = 'investment_report' AND dc.practice_type_id = p.practice_type_id
LEFT JOIN practice_subject_company s ON s.practice_id = p.id
JOIN companies c ON c.id = coalesce(s.company_id, p.invoice_company_id)
WHERE pt.code = 'tax_lkpm_quarterly_historical'
  AND to_jsonb(p)->'metadata'->'historical_tax_completion'->>'fiscal_year' ~ '^[0-9]{4}$'
  AND to_jsonb(p)->'metadata'->'historical_tax_completion'->>'fiscal_period' ~ '^Q[1-4]$'
  AND p.invoice_company_id IS NOT NULL
  AND lower(btrim(p.status)) NOT IN ('cancelled', 'canceled');

DO $$
DECLARE
    d record;
BEGIN
    FOR d IN
        SELECT duty_key, company_id, period_key, array_agg(practice_id ORDER BY practice_id) AS practice_ids
        FROM pp_468_candidates
        GROUP BY duty_key, company_id, period_key
        HAVING count(*) > 1
        ORDER BY duty_key, company_id, period_key
    LOOP
        RAISE NOTICE '468: no claim written for % % of company %: candidate practices %',
            d.duty_key, d.period_key, d.company_id, d.practice_ids;
    END LOOP;
END $$;

INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, discharged_on, discharge_references,
                              discharged_by, recorded_by)
SELECT c.practice_id, c.company_id, c.duty_key, c.period_key, c.discharged_on,
       CASE WHEN c.discharged_on IS NOT NULL THEN c.discharge_references END,
       CASE WHEN c.discharged_on IS NOT NULL THEN 'migration 468_practice_periods' END,
       'migration 468_practice_periods'
FROM pp_468_candidates c
WHERE NOT EXISTS (
    SELECT 1 FROM pp_468_candidates o
    WHERE o.duty_key = c.duty_key AND o.company_id = c.company_id AND o.period_key = c.period_key
      AND o.practice_id <> c.practice_id
)
ON CONFLICT (company_id, duty_key, period_key) WHERE released_at IS NULL DO NOTHING;

DROP TABLE pp_468_candidates;

-- === ROLLBACK ===
-- A later migration that references duty_kinds (B3-3's company_duty_decisions, B3-4's tables) rolls back before this
-- one, as 443's does of 441. The backfilled and written claims go with the table; the source metadata is untouched,
-- so a forward half again re-derives the backfill.
DROP TABLE practice_periods;
DROP TABLE duty_claimers;
DROP TABLE duty_kinds;
