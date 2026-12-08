-- Wave 4 / Fase 2 (Dux Shadow Meta-Orchestrator Command Deck, 2026-12-09):
-- Persists read-only Dux Decision Cards (`touched_by_general=FALSE`, `shadow_only=TRUE`,
-- `write_calls=0`), 7-day Morning Risk Briefs, and CRM-admin usefulness ratings
-- (`useful` / `noise`) driving the 70% Fase-1 exit gate in `/admin/assistants`.
-- Strictly non-PII operational state only (Builder Contract §4).

CREATE TABLE IF NOT EXISTS public.dux_decision_cards (
    card_id TEXT PRIMARY KEY CHECK (card_id ~ '^[a-z0-9][a-z0-9._:-]{2,95}$'),
    utc_day DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    signal_key TEXT NOT NULL CHECK (length(btrim(signal_key)) BETWEEN 1 AND 80),
    tier TEXT NOT NULL CHECK (tier IN ('critical', 'discretionary', 'advisory')),
    target_boundary TEXT NOT NULL CHECK (
        target_boundary IN (
            'narsil:eng',
            'naga:ops',
            'vulcano:sre',
            'athena:team',
            'hermes:growth',
            'finance:ops',
            'all'
        )
    ),
    title TEXT NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 160),
    recommended_action TEXT NOT NULL CHECK (length(btrim(recommended_action)) BETWEEN 1 AND 240),
    reason TEXT NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 280),
    evidence_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
    tainted BOOLEAN NOT NULL DEFAULT FALSE,
    payload_hash TEXT NOT NULL CHECK (payload_hash ~ '^[a-f0-9]{64}$'),
    brain_family TEXT NOT NULL CHECK (length(btrim(brain_family)) BETWEEN 1 AND 64),
    shadow_only BOOLEAN NOT NULL DEFAULT TRUE CHECK (shadow_only = TRUE),
    touched_by_general BOOLEAN NOT NULL DEFAULT FALSE CHECK (touched_by_general = FALSE),
    write_calls INTEGER NOT NULL DEFAULT 0 CHECK (write_calls = 0),
    owner_feedback TEXT NULL CHECK (owner_feedback IS NULL OR owner_feedback IN ('useful', 'noise')),
    owner_feedback_note TEXT NULL CHECK (owner_feedback_note IS NULL OR length(owner_feedback_note) <= 240),
    rated_by TEXT NULL,
    rated_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dux_decision_cards_day_created
    ON public.dux_decision_cards (utc_day DESC, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_dux_decision_cards_feedback_created
    ON public.dux_decision_cards (owner_feedback, created_at DESC);

CREATE TABLE IF NOT EXISTS public.dux_daily_briefs (
    wita_day DATE PRIMARY KEY,
    generated_at TIMESTAMPTZ NOT NULL,
    brain_family TEXT NOT NULL CHECK (length(btrim(brain_family)) BETWEEN 1 AND 64),
    status TEXT NOT NULL CHECK (
        status IN ('healthy', 'idle', 'acted', 'degraded', 'blocked', 'offline')
    ),
    pro_ok BOOLEAN NULL,
    pro_disk_free_gib DOUBLE PRECISION NULL,
    pro_load_1m DOUBLE PRECISION NULL,
    summary_markdown TEXT NOT NULL CHECK (length(summary_markdown) <= 6000),
    write_calls INTEGER NOT NULL DEFAULT 0 CHECK (write_calls = 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE public.dux_decision_cards, public.dux_daily_briefs TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS public.dux_daily_briefs;
DROP TABLE IF EXISTS public.dux_decision_cards;
