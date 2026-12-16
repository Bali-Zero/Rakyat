-- depends: 450
-- ============================================================
-- 453_hr_editorial_reopen.sql
-- Editorial recap: an HR admin may CHANGE a decision after the fact.
-- Date: 2026-12-03
--
-- Owner request 2026-12-03: a decided entry can be reopened (back to pending) and decided again.
-- Migration 450 made a decided row immutable. This one lets a decided row accept exactly ONE
-- kind of UPDATE: back to pending (decision, approved_idr, decision_note, decided_by, decided_at
-- and ledger_id all NULL, version + 1, every other column unchanged but updated_at), and only
-- when the entry has no ledger row or its ledger row has already been withdrawn ('rejected').
-- Every other UPDATE and every DELETE of a decided row still raises the 450 exception.
--
-- The service withdraws the booked bonus (ledger approved -> rejected, in an open month) in the
-- same transaction, BEFORE it reopens the entry; the trigger enforces that order.
--
-- Safety: CREATE OR REPLACE FUNCTION only. No table rewrite, no lock beyond the catalog row of
-- the function, nothing on the 129 existing rows.
--
-- Must be kept in sync with:
--   - backend/app/services/hr/hr_editorial_service.py (reopen_entry)
-- ============================================================

SET lock_timeout = '5s';
SET statement_timeout = '60s';

CREATE OR REPLACE FUNCTION hr_editorial_entry_lock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.decision IS NOT NULL THEN
        IF TG_OP = 'UPDATE'
           AND NEW.decision IS NULL
           AND NEW.approved_idr IS NULL
           AND NEW.decision_note IS NULL
           AND NEW.decided_by IS NULL
           AND NEW.decided_at IS NULL
           AND NEW.ledger_id IS NULL
           AND NEW.version = OLD.version + 1
           AND NEW.id IS NOT DISTINCT FROM OLD.id
           AND NEW.team_member_id IS NOT DISTINCT FROM OLD.team_member_id
           AND NEW.published_on IS NOT DISTINCT FROM OLD.published_on
           AND NEW.kind IS NOT DISTINCT FROM OLD.kind
           AND NEW.origin IS NOT DISTINCT FROM OLD.origin
           AND NEW.title IS NOT DISTINCT FROM OLD.title
           AND NEW.proof_url IS NOT DISTINCT FROM OLD.proof_url
           AND NEW.canonical_proof_url IS NOT DISTINCT FROM OLD.canonical_proof_url
           AND NEW.created_at IS NOT DISTINCT FROM OLD.created_at
           AND (OLD.ledger_id IS NULL
                OR EXISTS (SELECT 1 FROM hr_bonus_ledger l
                           WHERE l.id = OLD.ledger_id AND l.status = 'rejected'))
        THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Reviewed editorial entry % is immutable', OLD.id;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END $$;

-- === ROLLBACK ===
-- Back to the 450 body. An entry reopened meanwhile is simply pending again, which 450 allows.
CREATE OR REPLACE FUNCTION hr_editorial_entry_lock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.decision IS NOT NULL THEN
        RAISE EXCEPTION 'Reviewed editorial entry % is immutable', OLD.id;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END $$;
