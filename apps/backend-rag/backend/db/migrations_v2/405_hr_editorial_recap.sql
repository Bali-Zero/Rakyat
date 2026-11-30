-- depends: 399
-- ============================================================
-- 405_hr_editorial_recap.sql
-- Editorial recap: contributors record published articles and carousels,
-- HR admins review them, and an approved piece becomes one
-- hr_bonus_ledger row (source = 'editorial') paid by its monthly bonus run.
-- Date: 2026-11-30
--
-- Owner rules 2026-11-30: one published piece is paid at most once across all
-- contributors (partial unique index on the canonical proof URL over rows
-- that are not rejected); a reviewed entry is immutable; the historical
-- workbook goes to a read-only archive that never touches the ledger.
--
-- practice_type_code editorial_article / editorial_carousel is NOT added to
-- practice_types (the column has no foreign key, like the manual code).
--
-- Same NOT VALID + VALIDATE split as 357: every existing ledger row is
-- 'practice' or 'manual', so VALIDATE cannot fail.
--
-- Must be kept in sync with:
--   - backend/app/services/hr/hr_editorial_service.py
--   - backend/app/services/hr/hr_service.py (_approve_bonus_run_tx)
-- ============================================================

SET lock_timeout = '5s';
SET statement_timeout = '60s';

-- Re-added just below with the third source, so no guarantee is lost.
-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source;
ALTER TABLE hr_bonus_ledger
    ADD CONSTRAINT ck_hr_bonus_source CHECK (source IN ('practice', 'manual', 'editorial')) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source;

-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source_shape;
ALTER TABLE hr_bonus_ledger
    ADD CONSTRAINT ck_hr_bonus_source_shape CHECK (
        (source = 'practice' AND practice_id IS NOT NULL)
        OR (source IN ('manual', 'editorial') AND practice_id IS NULL
            AND reason IS NOT NULL AND length(btrim(reason)) > 0)
    ) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source_shape;

CREATE TABLE IF NOT EXISTS hr_editorial_contributors (
    team_member_id VARCHAR(36) PRIMARY KEY REFERENCES team_members(id) ON DELETE RESTRICT,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hr_editorial_rates (
    kind TEXT NOT NULL CHECK (kind IN ('article', 'carousel')),
    decision TEXT NOT NULL,
    amount_idr BIGINT NOT NULL CHECK (amount_idr BETWEEN 1 AND 100000000),
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (kind, decision),
    CHECK ((kind = 'article' AND decision = 'approved')
        OR (kind = 'carousel' AND decision IN ('good', 'excellent')))
);

INSERT INTO hr_editorial_rates (kind, decision, amount_idr) VALUES
    ('article', 'approved', 5000),
    ('carousel', 'good', 50000),
    ('carousel', 'excellent', 100000)
ON CONFLICT (kind, decision) DO NOTHING;

CREATE TABLE IF NOT EXISTS hr_editorial_entries (
    id UUID PRIMARY KEY,
    team_member_id VARCHAR(36) NOT NULL REFERENCES team_members(id) ON DELETE RESTRICT,
    published_on DATE NOT NULL CHECK (published_on >= DATE '2026-11-01'),
    kind TEXT NOT NULL CHECK (kind IN ('article', 'carousel')),
    origin TEXT NOT NULL DEFAULT 'manual'
        CHECK (origin IN ('manual', 'excel_bulk', 'news_room', 'wr2')),
    title TEXT NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 2000),
    proof_url TEXT NOT NULL CHECK (proof_url ~* '^https?://' AND length(proof_url) <= 8192),
    canonical_proof_url TEXT NOT NULL,
    decision TEXT CHECK (decision IN ('approved', 'good', 'excellent', 'rejected')),
    approved_idr BIGINT CHECK (approved_idr BETWEEN 1 AND 100000000),
    decision_note TEXT CHECK (decision_note IS NULL OR char_length(decision_note) <= 300),
    -- team_members.id of the reviewer; no FK (SET NULL would hit the lock trigger)
    decided_by TEXT,
    decided_at TIMESTAMPTZ,
    ledger_id BIGINT UNIQUE REFERENCES hr_bonus_ledger(id) ON DELETE RESTRICT,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_hr_editorial_decided_at CHECK ((decision IS NULL) = (decided_at IS NULL)),
    CONSTRAINT ck_hr_editorial_decided_by CHECK (
        decision IS NULL OR (decided_by IS NOT NULL AND length(btrim(decided_by)) > 0)),
    CONSTRAINT ck_hr_editorial_paid_shape CHECK (
        COALESCE(decision IN ('approved', 'good', 'excellent'), FALSE)
        = (approved_idr IS NOT NULL AND ledger_id IS NOT NULL)),
    CONSTRAINT ck_hr_editorial_decision_kind CHECK (
        decision IS NULL OR decision = 'rejected'
        OR (kind = 'article' AND decision = 'approved')
        OR (kind = 'carousel' AND decision IN ('good', 'excellent')))
);

-- One live claim per published piece, across all contributors. A rejected row holds nothing.
CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_editorial_entries_canonical_url
    ON hr_editorial_entries (canonical_proof_url) WHERE decision IS DISTINCT FROM 'rejected';
CREATE INDEX IF NOT EXISTS ix_hr_editorial_entries_member
    ON hr_editorial_entries (team_member_id, published_on DESC);
CREATE INDEX IF NOT EXISTS ix_hr_editorial_entries_pending
    ON hr_editorial_entries (published_on) WHERE decision IS NULL;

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
CREATE OR REPLACE TRIGGER trg_hr_editorial_entry_lock BEFORE UPDATE OR DELETE ON hr_editorial_entries
    FOR EACH ROW EXECUTE FUNCTION hr_editorial_entry_lock();

CREATE TABLE IF NOT EXISTS hr_editorial_historical_imports (
    id BIGSERIAL PRIMARY KEY,
    snapshot_sha256 TEXT NOT NULL UNIQUE CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
    source_label TEXT NOT NULL CHECK (length(btrim(source_label)) BETWEEN 1 AND 200),
    row_count INTEGER NOT NULL CHECK (row_count >= 0),
    imported_by TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Read-only archive: no foreign key to the ledger and nothing here is ever paid.
CREATE TABLE IF NOT EXISTS hr_editorial_historical (
    id BIGSERIAL PRIMARY KEY,
    import_id BIGINT NOT NULL REFERENCES hr_editorial_historical_imports(id) ON DELETE RESTRICT,
    team_member_id VARCHAR(36) NOT NULL REFERENCES team_members(id) ON DELETE RESTRICT,
    source_sheet TEXT NOT NULL CHECK (length(btrim(source_sheet)) BETWEEN 1 AND 100),
    source_row INTEGER NOT NULL CHECK (source_row >= 1),
    published_on DATE,
    kind TEXT NOT NULL CHECK (kind IN ('article', 'carousel')),
    title TEXT NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 2000),
    proof_url TEXT CHECK (proof_url IS NULL
        OR (proof_url ~* '^https?://' AND length(proof_url) <= 8192)),
    decision TEXT CHECK (decision IN ('approved', 'good', 'excellent', 'rejected')),
    source_idr BIGINT CHECK (source_idr IS NULL OR source_idr BETWEEN 0 AND 100000000),
    needs_reconciliation BOOLEAN NOT NULL DEFAULT FALSE,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (team_member_id, source_sheet, source_row),
    CHECK (published_on IS NOT NULL OR needs_reconciliation)
);
CREATE INDEX IF NOT EXISTS ix_hr_editorial_historical_published
    ON hr_editorial_historical (published_on DESC);

-- Read-only consumers (prod checks) see the new tables; guarded as in 393.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE hr_editorial_contributors, hr_editorial_rates, hr_editorial_entries,
            hr_editorial_historical_imports, hr_editorial_historical TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
-- Fail-closed: any recorded entry, archive row or editorial ledger row refuses it (roll forward).
-- The tables are locked first so nothing lands between the check and the drop.
LOCK TABLE hr_editorial_entries, hr_editorial_historical, hr_editorial_historical_imports,
    hr_editorial_rates, hr_editorial_contributors, hr_bonus_ledger IN ACCESS EXCLUSIVE MODE NOWAIT;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM hr_editorial_entries) THEN
        RAISE EXCEPTION 'Preserve editorial entries before rolling back migration 405: roll forward';
    END IF;
    IF EXISTS (SELECT 1 FROM hr_editorial_historical) THEN
        RAISE EXCEPTION 'Preserve the editorial archive before rolling back migration 405: roll forward';
    END IF;
    IF EXISTS (SELECT 1 FROM hr_editorial_historical_imports) THEN
        RAISE EXCEPTION 'Preserve editorial import records before rolling back migration 405: roll forward';
    END IF;
    IF EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE source = 'editorial') THEN
        RAISE EXCEPTION 'Preserve editorial ledger rows before rolling back migration 405: roll forward';
    END IF;
END $$;
DROP TABLE hr_editorial_historical;
DROP TABLE hr_editorial_historical_imports;
DROP TABLE hr_editorial_entries;
DROP FUNCTION hr_editorial_entry_lock();
DROP TABLE hr_editorial_rates;
DROP TABLE hr_editorial_contributors;

-- Back to the 357 definitions.
-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source;
ALTER TABLE hr_bonus_ledger
    ADD CONSTRAINT ck_hr_bonus_source CHECK (source IN ('practice', 'manual')) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source;
-- squawk-ignore ban-drop-constraint
ALTER TABLE hr_bonus_ledger DROP CONSTRAINT IF EXISTS ck_hr_bonus_source_shape;
ALTER TABLE hr_bonus_ledger
    ADD CONSTRAINT ck_hr_bonus_source_shape CHECK (
        (source = 'practice' AND practice_id IS NOT NULL)
        OR (source = 'manual' AND practice_id IS NULL
            AND reason IS NOT NULL AND length(btrim(reason)) > 0)
    ) NOT VALID;
ALTER TABLE hr_bonus_ledger VALIDATE CONSTRAINT ck_hr_bonus_source_shape;
