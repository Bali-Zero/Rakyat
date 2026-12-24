-- depends: 398, 407
-- Migration 498: Tax Team bonus rules from the January 2027 bonus month (owner decision 2026-12-24).
--
-- 1. Monthly tax reports (tax_monthly_basic_* and tax_monthly_bundled_*): the transaction table in hr_bonus_rates
--    stays as agreed, and the bonus of one delivery is the lower of that amount and a share of the fee the client
--    pays for the practice (quoted_price less discount_amount): 20% for a client that already had a monthly report
--    practice before 2027-01-01 (Bali time), 15% for a client acquired from that day on. A practice with no fee
--    (internal work) keeps the table amount.
-- 2. tax_npwp_closing: 1,500,000 -> 1,000,000.
-- 3. tax_lkpm_yearly: 100,000 -> 400,000 (100,000 for each of the four quarterly filings of the yearly service).
--
-- hr_bonus_rates holds one row per practice type, so a new amount written here would also price a December 2026
-- delivery. hr_bonus_amount() is therefore the one place that answers "what does this delivery earn on this day":
-- before 2027-01-01 it returns the two December amounts and no fee ceiling, from 2027-01-01 the table and the
-- ceiling. Every reader of a rate (the receipt writer and the two screens that announce a rate) calls it.
-- No receipt and no ledger row is rewritten: December 2026 is paid as agreed.
-- Numbered 498: 497 is the last migration on main when this was written, and no open PR claims 498.

CREATE FUNCTION hr_bonus_amount(p_practice_id integer, p_code text, p_amount bigint, p_on date)
RETURNS bigint LANGUAGE plpgsql STABLE AS $$
DECLARE
    rule_start CONSTANT date := DATE '2027-01-01';
    monthly CONSTANT text := '^tax_monthly_(basic|bundled)_';
    fee numeric;
    client integer;
    share integer;
BEGIN
    IF p_amount IS NULL OR p_amount = 0 THEN
        RETURN p_amount;
    END IF;
    IF p_on < rule_start THEN
        RETURN CASE p_code WHEN 'tax_npwp_closing' THEN 1500000
                           WHEN 'tax_lkpm_yearly' THEN 100000
                           ELSE p_amount END;
    END IF;
    IF p_code !~ monthly THEN
        RETURN p_amount;
    END IF;
    SELECT quoted_price - COALESCE(discount_amount, 0), client_id INTO fee, client
      FROM practices WHERE id = p_practice_id;
    IF fee IS NULL OR fee <= 0 THEN
        RETURN p_amount;
    END IF;
    share := CASE WHEN EXISTS (
        SELECT 1 FROM practices o JOIN practice_types t ON t.id = o.practice_type_id
         WHERE o.client_id = client AND o.id <> p_practice_id AND t.code ~ monthly
           AND o.created_at < (rule_start::timestamp AT TIME ZONE 'Asia/Makassar')
    ) THEN 20 ELSE 15 END;
    RETURN LEAST(p_amount, floor(fee * share / 100)::bigint);
END;
$$;

UPDATE hr_bonus_rates SET amount_idr = 1000000, updated_at = now(),
       notes = 'Owner decision 2026-12-24: 1,000,000 from January 2027 (1,500,000 until December 2026)'
 WHERE practice_type_code = 'tax_npwp_closing';
UPDATE hr_bonus_rates SET amount_idr = 400000, updated_at = now(),
       notes = 'Owner decision 2026-12-24: 100,000 per quarterly filing from January 2027 (100,000 a year until December 2026)'
 WHERE practice_type_code = 'tax_lkpm_yearly';

-- A schema that does not hold one of the two rows (a test schema built from a few migrations) has nothing to check.
DO $$
DECLARE
    expected record;
    got bigint;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES ('tax_npwp_closing', 1000000), ('tax_lkpm_yearly', 400000)) AS v(code, amount)
    LOOP
        SELECT amount_idr INTO got FROM hr_bonus_rates
         WHERE practice_type_code = expected.code AND amount_idr <> expected.amount;
        IF FOUND THEN
            RAISE EXCEPTION 'migration 498: rate of % is not as ruled (amount %)', expected.code, got;
        END IF;
    END LOOP;
END $$;

-- === ROLLBACK ===
-- The application code of this migration calls hr_bonus_amount(): roll the code back first.
UPDATE hr_bonus_rates SET amount_idr = 1500000, updated_at = now(), notes = 'NPWP closing, owner 2026-11-30'
 WHERE practice_type_code = 'tax_npwp_closing';
UPDATE hr_bonus_rates SET amount_idr = 100000, updated_at = now(), notes = 'Bonus reform 2026-11-27: tax catalogue'
 WHERE practice_type_code = 'tax_lkpm_yearly';
DROP FUNCTION hr_bonus_amount(integer, text, bigint, date);
