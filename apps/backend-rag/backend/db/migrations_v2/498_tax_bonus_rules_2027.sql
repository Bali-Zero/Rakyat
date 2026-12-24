-- depends: 398, 407
-- Migration 498: the amount rule of the Tax Team bonus from the January 2027 bonus month (owner decision 2026-12-24).
--
-- Monthly tax reports (tax_monthly_basic_* and tax_monthly_bundled_*): the transaction table in hr_bonus_rates stays
-- as agreed, and the bonus of one delivery is the lower of that amount and a share of the fee the client pays for
-- the practice (quoted_price less discount_amount): 20% for a client with a monthly report practice opened before
-- 2027-01-01 (Bali time), the practice being priced included; 15% for a client acquired from that day on. A practice
-- with no fee (internal work) keeps the table amount.
--
-- hr_bonus_amount() is the one place that answers "what does this delivery earn on this day", and every reader of a
-- rate calls it: the receipt writer with the day of the bonus month the receipt is booked in, the two screens that
-- announce a rate with the day a proof uploaded now would be booked in. Before 2027-01-01 it applies no ceiling and
-- returns the December 2026 amount of the two rates the same decision changes (tax_npwp_closing 1,500,000,
-- tax_lkpm_yearly 100,000), so December is paid as agreed whatever the table holds.
--
-- This file changes no rate: hr_bonus_rates holds one row per practice type, and a new amount written while the
-- previous application image still serves would price a December delivery. The two new amounts are a later
-- migration, applied once the code that calls this function is live. No receipt and no ledger row is rewritten.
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
         WHERE o.client_id = client AND t.code ~ monthly
           AND o.created_at < (rule_start::timestamp AT TIME ZONE 'Asia/Makassar')
    ) THEN 20 ELSE 15 END;
    RETURN LEAST(p_amount, floor(fee * share / 100)::bigint);
END;
$$;

-- === ROLLBACK ===
-- The application code of this migration calls hr_bonus_amount(): roll the code back first.
DROP FUNCTION hr_bonus_amount(integer, text, bigint, date);
