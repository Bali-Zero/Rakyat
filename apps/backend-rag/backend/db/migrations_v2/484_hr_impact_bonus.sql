-- depends: 483
-- A signed monthly result uses the normal bonus run. Keep its earned period even
-- if that run is closed and the owner confirms a later open month.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '45s';

ALTER TABLE hr_bonus_ledger ADD COLUMN IF NOT EXISTS impact_period DATE;

-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source;
ALTER TABLE hr_bonus_ledger ADD CONSTRAINT ck_hr_bonus_source
    CHECK (source IN ('practice', 'manual', 'editorial', 'impact')
        AND (source = 'impact') = (practice_type_code = 'my_impact')) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source;

-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source_shape;
ALTER TABLE hr_bonus_ledger ADD CONSTRAINT ck_hr_bonus_source_shape CHECK (
    (source = 'practice' AND practice_id IS NOT NULL AND impact_period IS NULL)
    OR (source IN ('manual','editorial') AND practice_id IS NULL AND impact_period IS NULL
        AND reason IS NOT NULL AND length(btrim(reason)) > 0)
    OR (source = 'impact' AND practice_id IS NULL AND practice_type_code = 'my_impact'
        AND reason IS NOT NULL AND length(btrim(reason)) > 0 AND impact_period IS NOT NULL
        AND EXTRACT(DAY FROM impact_period) = 1
        AND impact_period <= (awarded_at AT TIME ZONE 'Asia/Makassar')::date
        AND amount_idr > 0 AND status IN ('approved','paid','reversed')
        AND approved_by IS NOT NULL AND approved_at IS NOT NULL AND payroll_period_id IS NULL
        AND client_request_id IS NULL)
) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source_shape;

CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_bonus_impact_period
    ON hr_bonus_ledger (employee_id, impact_period) WHERE source = 'impact';

-- === ROLLBACK ===
-- Disable the private grant before rollback. Preserve any posted result.
SET LOCAL lock_timeout = '5s';
LOCK TABLE hr_bonus_ledger IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE source = 'impact') THEN
        RAISE EXCEPTION 'Preserve posted impact rows and their source period';
    END IF;
END $$;
DROP INDEX IF EXISTS uq_hr_bonus_impact_period;
-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source_shape;
-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source;
ALTER TABLE hr_bonus_ledger ADD CONSTRAINT ck_hr_bonus_source
    CHECK (source IN ('practice','manual','editorial'));
ALTER TABLE hr_bonus_ledger ADD CONSTRAINT ck_hr_bonus_source_shape CHECK (
    (source = 'practice' AND practice_id IS NOT NULL)
    OR (source IN ('manual','editorial') AND practice_id IS NULL
        AND reason IS NOT NULL AND length(btrim(reason)) > 0)
);
-- squawk-ignore ban-drop-column
ALTER TABLE hr_bonus_ledger DROP COLUMN IF EXISTS impact_period;
