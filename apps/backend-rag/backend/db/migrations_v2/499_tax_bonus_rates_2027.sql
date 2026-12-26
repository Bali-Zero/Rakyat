-- depends: 498
-- Migration 499: the two Tax Team bonus amounts of the January 2027 bonus month (owner decision 2026-12-24).
--
--   tax_npwp_closing   1,500,000 -> 1,000,000
--   tax_lkpm_yearly      100,000 ->   400,000  (100,000 for each of the four quarterly filings of the yearly service)
--
-- hr_bonus_rates holds one row per practice type. December 2026 stays paid as agreed because every reader of a rate
-- goes through hr_bonus_amount() (migration 498), which returns the December amount of these two codes before
-- 2027-01-01 whatever this table holds. Apply only where the code that calls that function is live: that is why
-- these rows are not part of 498. Data only: no receipt and no ledger row is rewritten.
-- Numbered 499: 498 is the last migration on main when this was written, and no open PR claims 499.

UPDATE hr_bonus_rates SET amount_idr = 1000000, updated_at = now(),
       notes = 'Owner decision 2026-12-24: 1,000,000 from January 2027 (1,500,000 until December 2026)'
 WHERE practice_type_code = 'tax_npwp_closing';
UPDATE hr_bonus_rates SET amount_idr = 400000, updated_at = now(),
       notes = 'Owner decision 2026-12-24: 100,000 per quarterly filing from January 2027 (100,000 a year until December 2026)'
 WHERE practice_type_code = 'tax_lkpm_yearly';

DO $$
DECLARE
    expected record;
    got bigint;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES ('tax_npwp_closing', 1000000), ('tax_lkpm_yearly', 400000)) AS v(code, amount)
    LOOP
        SELECT amount_idr INTO got FROM hr_bonus_rates WHERE practice_type_code = expected.code AND is_active;
        IF got IS DISTINCT FROM expected.amount THEN
            RAISE EXCEPTION 'migration 499: rate of % is not as ruled (amount %)', expected.code, got;
        END IF;
    END LOOP;
END $$;

-- === ROLLBACK ===
UPDATE hr_bonus_rates SET amount_idr = 1500000, updated_at = now(), notes = 'NPWP closing, owner 2026-11-30'
 WHERE practice_type_code = 'tax_npwp_closing';
UPDATE hr_bonus_rates SET amount_idr = 100000, updated_at = now(), notes = 'Bonus reform 2026-11-27: tax catalogue'
 WHERE practice_type_code = 'tax_lkpm_yearly';
