-- depends: 478
-- Private impact pilot. Store summary statistics and decision metadata only.
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS hr_impact_proofs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id varchar(36) NOT NULL REFERENCES team_members(id),
    member_id varchar(36) NOT NULL REFERENCES team_members(id),
    CHECK (owner_id <> member_id),
    period date NOT NULL CHECK (extract(day FROM period) = 1),
    start_day smallint NOT NULL CHECK (start_day BETWEEN 1 AND 31),
    metric text NOT NULL,
    version text NOT NULL,
    pr integer NOT NULL CHECK (pr > 0),
    digest char(64) NOT NULL,
    cohort char(64) NOT NULL,
    sizes integer[] NOT NULL CHECK (cardinality(sizes) = 4 AND 30 <= ALL(sizes)),
    totals bigint[] NOT NULL CHECK (cardinality(totals) = 4),
    amount integer NOT NULL CHECK (amount >= 0),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','verified','returned')),
    submitted_at timestamptz NOT NULL DEFAULT now(),
    reviewed_at timestamptz,
    CHECK ((state = 'pending') = (reviewed_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS impact_period_metric ON hr_impact_proofs
    (member_id, period, metric) WHERE state <> 'returned';
CREATE UNIQUE INDEX IF NOT EXISTS impact_change_once ON hr_impact_proofs
    (member_id, pr) WHERE state <> 'returned';
CREATE UNIQUE INDEX IF NOT EXISTS impact_cohort_once ON hr_impact_proofs
    (member_id, cohort) WHERE state <> 'returned';
-- === ROLLBACK ===
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM hr_impact_proofs) THEN
    RAISE EXCEPTION 'Preserve the impact decision history';
  END IF;
  DROP TABLE hr_impact_proofs;
END $$;
