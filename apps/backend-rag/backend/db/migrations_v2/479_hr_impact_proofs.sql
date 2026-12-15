-- depends: 478
-- Append-only private simulation. No pay run, bonus ledger, trigger or outbound job.
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS hr_impact_proofs (
    member_id varchar(36) NOT NULL REFERENCES team_members(id),
    owner_id varchar(36) NOT NULL REFERENCES team_members(id),
    period date NOT NULL CHECK (extract(day FROM period) = 1),
    revision integer NOT NULL CHECK (revision > 0),
    actor_id varchar(36) NOT NULL REFERENCES team_members(id),
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    pilot char(64) NOT NULL,
    plan char(64) NOT NULL,
    action text NOT NULL CHECK (action IN ('submit','verify','reject','dispute','sign')),
    metric text NOT NULL,
    reason text NOT NULL,
    source_ref varchar(32) NOT NULL,
    evidence_hash char(64) NOT NULL,
    benefit_hashes text[] NOT NULL,
    facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'object'),
    estimate bigint NOT NULL CHECK (estimate >= 0),
    PRIMARY KEY(member_id,period,revision),
    CHECK (owner_id <> member_id),
    CHECK (actor_id = CASE WHEN action IN ('submit','dispute') THEN member_id ELSE owner_id END),
    CHECK ((action = 'sign') = (metric = '')),
    CHECK ((action = 'sign') = (source_ref = '')),
    CHECK (CASE WHEN action = 'sign' THEN cardinality(benefit_hashes) = 0
                ELSE cardinality(benefit_hashes) BETWEEN 1 AND 129 END)
);

CREATE UNIQUE INDEX IF NOT EXISTS impact_one_signature
    ON hr_impact_proofs(member_id,period) WHERE action = 'sign';
CREATE UNIQUE INDEX IF NOT EXISTS impact_submit_once
    ON hr_impact_proofs(member_id,period,metric,evidence_hash) WHERE action = 'submit';
CREATE INDEX IF NOT EXISTS impact_latest
    ON hr_impact_proofs(member_id,period,metric,revision DESC);

-- === ROLLBACK ===
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM hr_impact_proofs) THEN
    RAISE EXCEPTION 'Preserve the impact decision history';
  END IF;
  DROP TABLE hr_impact_proofs;
END $$;
