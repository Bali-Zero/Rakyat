-- depends: 384, 456
-- HR bonus: a practice whose work a manual bonus already paid earns no second bonus (owner decision 2026-12-05).
-- Ids and amounts only, no names.
--
-- Manual bonuses 897 (employee 2, 400000) and 899 (employee 4, 700000) paid, outside the system and with the
-- November 2026 bonuses (456 records them as paid), work that six practices still describe: 897 the two bridging
-- visas, the C1 and the C2 of practices 1918, 1919, 1916 and 1915 (rates 4 x 100000), 899 the two company
-- dissolutions of practices 1917 and 1032 (rates 2 x 350000). Practices 1915-1919 are open and 1032 is completed
-- without a receipt: each would still record a delivery receipt (record_delivery_bonus, or the legacy proof of
-- practice_delivery.earn_legacy_proof) and with it a pending ledger row payable in a later run.
--
-- hr_practice_bonus_settlements names, per practice, the ledger row that already paid its bonus. The receipt writer
-- (delivery_bonus.record_delivery_bonus) still records the delivery receipt, which the visa follow-up anchors on,
-- but at 0, so it never books a ledger row; the receipt reader and the delivery desk report it as 'settled', the
-- practice card says a manual bonus already paid the work, and HR's valuation (resolve_delivery_bonus) refuses it.
--
-- The ledger itself refuses a practice bonus for a settled practice, whoever writes it (trigger
-- trg_hr_bonus_settled_practice, 384's pattern): release_command applies this file in the new image while the old
-- machines still serve, and a failed release or a rollback runs old code after it; the old writer would book the
-- full rate. There an upload for one of the six fails loudly instead of paying twice.
--
-- A settlement row is written only for a practice that has no receipt and no ledger row: a practice that already has
-- one is HR's to decide in the bonus screen. Each row is ASSERTED against the production measurement of 2026-12-05
-- (read-only, scripts/pg.sh): the practice exists with that service, its assignee resolves to the bonus's employee
-- (the writer's own email match), and the bonus is that employee's manual row, paid, of that amount. A fact that
-- differs skips its row with a NOTICE: a failing release_command would block every later deploy.
--
-- THE ROW LOCKS NEVER WAIT. The receipt writer records under the practice row lock, so the six practice rows are
-- locked FOR UPDATE NOWAIT (a receipt being recorded either committed before, and its row is skipped, or the
-- migration raises 55P03), then the two bonus rows FOR SHARE NOWAIT. Creating the trigger takes the ledger's
-- table lock under the runner's short lock_timeout. run_with_lock_retry retries the whole file on 55P03.
-- Do not add an EXCEPTION handler: it could swallow the 55P03.
--
-- Idempotent: a practice that is already settled is left as it is.
--
-- ROLLBACK, exactly: revert the code that reads the table first (it would fail on a missing table), then drop the
-- trigger, its function and the table, refused when the table holds a row this migration did not write.
CREATE TABLE IF NOT EXISTS hr_practice_bonus_settlements (
    practice_id integer PRIMARY KEY REFERENCES practices(id) ON DELETE RESTRICT,
    bonus_id bigint NOT NULL REFERENCES hr_bonus_ledger(id) ON DELETE RESTRICT,
    reason text NOT NULL CHECK (btrim(reason) <> '' AND char_length(reason) <= 300),
    created_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE hr_practice_bonus_settlements IS
    'A practice whose bonus the named ledger row already paid: its receipt records 0 and books no second bonus.';

CREATE OR REPLACE FUNCTION hr_refuse_settled_practice_bonus() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM hr_practice_bonus_settlements WHERE practice_id = NEW.practice_id) THEN
        RAISE EXCEPTION 'A manual bonus already paid the bonus of practice %', NEW.practice_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_hr_bonus_settled_practice'
                   AND tgrelid = 'hr_bonus_ledger'::regclass) THEN
        CREATE TRIGGER trg_hr_bonus_settled_practice
            BEFORE INSERT OR UPDATE OF practice_id ON hr_bonus_ledger
            FOR EACH ROW WHEN (NEW.practice_id IS NOT NULL)
            EXECUTE FUNCTION hr_refuse_settled_practice_bonus();
    END IF;
END $$;

DO $$
DECLARE
    marker CONSTANT text := 'Paid outside the system by manual bonus %s with the November 2026 bonuses; recorded by migration 460 (owner 2026-12-05)';
    ids CONSTANT integer[] := ARRAY[1032, 1915, 1916, 1917, 1918, 1919];
    r record;
    settled integer := 0;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('practice_types') IS NULL
       OR to_regclass('team_members') IS NULL OR to_regclass('hr_employees') IS NULL
       OR to_regclass('hr_bonus_ledger') IS NULL OR to_regclass('hr_delivery_bonus_events') IS NULL THEN
        RAISE NOTICE '460: no practice bonus tables here; table only';
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM practices WHERE id = ANY(ids)) THEN
        RAISE NOTICE '460: practices 1032 and 1915-1919 do not exist here; table only';
        RETURN;
    END IF;
    PERFORM 1 FROM practices WHERE id = ANY(ids) ORDER BY id FOR UPDATE NOWAIT;
    PERFORM 1 FROM hr_bonus_ledger WHERE id IN (897, 899) ORDER BY id FOR SHARE NOWAIT;
    FOR r IN
        SELECT t.practice_id, t.bonus_id, t.employee_id, t.code, t.amount_idr
        FROM (VALUES
            (1032, 899::bigint, 4, 'company_dissolving', 700000::bigint),
            (1915, 897::bigint, 2, 'visa_c2_business', 400000::bigint),
            (1916, 897::bigint, 2, 'visa_c1_tourism', 400000::bigint),
            (1917, 899::bigint, 4, 'company_dissolving', 700000::bigint),
            (1918, 897::bigint, 2, 'visa_bridging', 400000::bigint),
            (1919, 897::bigint, 2, 'visa_bridging', 400000::bigint)
        ) AS t(practice_id, bonus_id, employee_id, code, amount_idr)
        ORDER BY t.practice_id
    LOOP
        IF EXISTS (SELECT 1 FROM hr_practice_bonus_settlements WHERE practice_id = r.practice_id) THEN
            CONTINUE;
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM hr_bonus_ledger b
            WHERE b.id = r.bonus_id AND b.employee_id = r.employee_id AND b.amount_idr = r.amount_idr
              AND b.source = 'manual' AND b.practice_id IS NULL AND b.status = 'paid'
        ) THEN
            RAISE NOTICE '460 skip %: bonus % is not that employee''s paid manual row of %', r.practice_id, r.bonus_id, r.amount_idr;
            CONTINUE;
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM practices p JOIN practice_types pt ON pt.id = p.practice_type_id
            WHERE p.id = r.practice_id AND pt.code = r.code
              AND (SELECT CASE WHEN count(*) = 1 THEN min(e.id) END
                   FROM team_members tm JOIN hr_employees e ON e.team_member_id = tm.id
                   WHERE lower(trim(tm.email)) = NULLIF(lower(trim(p.assigned_to)), '')) = r.employee_id
        ) THEN
            RAISE NOTICE '460 skip %: not a % practice assigned to employee %', r.practice_id, r.code, r.employee_id;
            CONTINUE;
        END IF;
        IF EXISTS (SELECT 1 FROM hr_delivery_bonus_events WHERE practice_id = r.practice_id)
           OR EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE practice_id = r.practice_id) THEN
            RAISE NOTICE '460 skip %: it already has a receipt or a practice bonus; HR decides it', r.practice_id;
            CONTINUE;
        END IF;
        INSERT INTO hr_practice_bonus_settlements (practice_id, bonus_id, reason)
        VALUES (r.practice_id, r.bonus_id, format(marker, r.bonus_id));
        settled := settled + 1;
    END LOOP;
    RAISE NOTICE '460: % practices settled', settled;
END $$;

-- === ROLLBACK ===
-- The code that reads the table is reverted first. Only this migration's rows may go with the table; the trigger and
-- its function go first, or every practice bonus would fail on the missing table.
DO $$
BEGIN
    IF to_regclass('hr_practice_bonus_settlements') IS NOT NULL THEN
        IF EXISTS (SELECT 1 FROM hr_practice_bonus_settlements WHERE reason NOT LIKE '%recorded by migration 460 (owner 2026-12-05)') THEN
            RAISE EXCEPTION 'hr_practice_bonus_settlements holds rows migration 460 did not write: roll forward instead';
        END IF;
    END IF;
    DROP TRIGGER IF EXISTS trg_hr_bonus_settled_practice ON hr_bonus_ledger;
    DROP FUNCTION IF EXISTS hr_refuse_settled_practice_bonus();
    DROP TABLE IF EXISTS hr_practice_bonus_settlements;
END $$;
