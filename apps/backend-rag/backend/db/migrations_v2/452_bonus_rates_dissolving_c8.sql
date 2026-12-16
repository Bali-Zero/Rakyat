-- depends: 390
-- Migration 452: delivery-bonus rates for company dissolution and the C8 journalism visa (owner decision 2026-12-03).
--
-- Two rows in hr_bonus_rates, both effective from 2026-11-01, active, with no forfeit rule and no end date:
--   company_dissolving   350,000 IDR
--   visa_c8_journalism   100,000 IDR  (one practice type covers C8A and C8B)
-- Both types already exist (practice_types: 157 inserts visa_c8_journalism, 220 inserts company_dissolving) and both
-- already have a delivery card (delivery_catalog.csv), so the first delivery proof of a practice of either type books
-- the bonus at the rate valid on the upload day (delivery_bonus.py: the earned date in Bali time against
-- effective_from / effective_to). Until now neither type had a rate row, so its receipts were priced by nobody.
-- A November practice proved on 1-5 December still takes its rate through the proof window (_proof_grace_month).
--
-- Upsert on practice_type_code, as 388/398/407 write their rates. Data only: no schema change, no practice is
-- touched, no receipt or ledger row is written (a receipt already booked unpriced is HR's to resolve, not this file's).
-- Numbered 452: 451 is the last migration on main when this was written, and no open PR claims 452.

INSERT INTO hr_bonus_rates (practice_type_code, amount_idr, effective_from, is_active, notes)
VALUES
    ('company_dissolving', 350000, '2026-11-01', TRUE, 'Company dissolution, owner decision 2026-12-03'),
    ('visa_c8_journalism', 100000, '2026-11-01', TRUE, 'C8A and C8B journalism visa, owner decision 2026-12-03')
ON CONFLICT (practice_type_code) DO UPDATE SET
    amount_idr = EXCLUDED.amount_idr, forfeit_below_idr = NULL, effective_from = EXCLUDED.effective_from,
    is_active = TRUE, effective_to = NULL, notes = EXCLUDED.notes, updated_at = now();

DO $$
DECLARE
    expected record;
    got record;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES ('company_dissolving', 350000), ('visa_c8_journalism', 100000)) AS v(code, amount)
    LOOP
        SELECT amount_idr, forfeit_below_idr, effective_from, effective_to INTO got
          FROM hr_bonus_rates WHERE practice_type_code = expected.code AND is_active;
        IF got.amount_idr IS DISTINCT FROM expected.amount
           OR got.forfeit_below_idr IS NOT NULL
           OR got.effective_from IS DISTINCT FROM DATE '2026-11-01'
           OR got.effective_to IS NOT NULL THEN
            RAISE EXCEPTION 'migration 452: rate of % is not as ruled (amount %, forfeit %, from %, to %)',
                expected.code, got.amount_idr, got.forfeit_below_idr, got.effective_from, got.effective_to;
        END IF;
    END LOOP;
END $$;

-- === ROLLBACK ===
-- A rate goes only if no bonus receipt or ledger row exists for its code; otherwise it stays active with a NOTICE
-- (never delete the price a booked bonus was computed from). Both tables are locked against writers before the check
-- and until the delete commits: a receipt committed between the two would have its rate reference blanked by the
-- ON DELETE SET NULL of its foreign key.
DO $$
DECLARE
    code text;
BEGIN
    LOCK TABLE hr_delivery_bonus_events, hr_bonus_ledger IN SHARE ROW EXCLUSIVE MODE;
    FOREACH code IN ARRAY ARRAY['company_dissolving', 'visa_c8_journalism'] LOOP
        IF EXISTS (SELECT 1 FROM hr_delivery_bonus_events WHERE service_code = code)
           OR EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE practice_type_code = code) THEN
            RAISE NOTICE 'migration 452 rollback: a bonus receipt exists for %; its rate stays', code;
        ELSE
            DELETE FROM hr_bonus_rates WHERE practice_type_code = code;
        END IF;
    END LOOP;
END $$;
