-- Wave 3A (Persistent Agentic Assistants Multi-Engine Blueprint, 2026-12-08):
-- Unified telemetry ledger for all 6 assistant boundaries across all 4 engines
-- (DOT OpenAI, Remote Antigravity, GrokBot, Kimi Claw, plus local workers).
-- Composite primary key (security_boundary, engine, assistant_id) isolates
-- multi-engine workers inside the same boundary. Strictly non-PII operational
-- state only (Builder Contract §4).

CREATE TABLE public.assistant_heartbeats (
    security_boundary TEXT NOT NULL CHECK (
        security_boundary IN (
            'narsil:eng',
            'naga:ops',
            'vulcano:sre',
            'athena:team',
            'hermes:growth',
            'finance:ops'
        )
    ),
    engine TEXT NOT NULL CHECK (
        engine IN ('dot_openai', 'remote_antigravity', 'grokbot', 'kimi_claw', 'local_worker')
    ),
    assistant_id TEXT NOT NULL CHECK (assistant_id ~ '^[a-z0-9][a-z0-9._:-]{1,63}$'),
    display_name TEXT NOT NULL CHECK (length(btrim(display_name)) > 0),
    host TEXT NOT NULL CHECK (length(btrim(host)) > 0),
    status TEXT NOT NULL CHECK (
        status IN ('healthy', 'idle', 'acted', 'degraded', 'blocked', 'offline')
    ),
    last_run_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_outcome TEXT NULL,
    actions_count INTEGER NOT NULL DEFAULT 0 CHECK (actions_count >= 0),
    queue_depth INTEGER NOT NULL DEFAULT 0 CHECK (queue_depth >= 0),
    meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (security_boundary, engine, assistant_id)
);

CREATE INDEX idx_assistant_heartbeats_boundary_updated
    ON public.assistant_heartbeats (security_boundary, updated_at DESC);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE public.assistant_heartbeats TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS public.assistant_heartbeats;
