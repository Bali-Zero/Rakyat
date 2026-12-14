-- depends: 480
-- Optional, private, versioned observation windows for sources without native
-- business rows. No employee/owner write API. No pay fields, jobs or triggers.
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS hr_impact_observations (
    series char(64) NOT NULL,
    watermark timestamptz NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expected integer NOT NULL CHECK (expected BETWEEN 0 AND 5000),
    events jsonb NOT NULL CHECK (CASE WHEN jsonb_typeof(events)='array'
        THEN jsonb_array_length(events)<=5000 AND octet_length(events::text)<=2097152
        ELSE false END),
    PRIMARY KEY (series,watermark)
);

-- === ROLLBACK ===
DO $$
BEGIN
    IF EXISTS (SELECT FROM hr_impact_observations) THEN
        RAISE EXCEPTION 'Keep the original observations';
    END IF;
    DROP TABLE hr_impact_observations;
END $$;
