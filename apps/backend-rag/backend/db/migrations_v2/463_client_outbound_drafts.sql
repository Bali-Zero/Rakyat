-- Wave 2 (Persistent Agentic Assistants Blueprint, 2026-12-07):
-- Structured outbound client follow-up drafts queue under strict Legge 5.
-- Autonomous agents / service keys may ONLY create rows in status='pending_review'.
-- Approval and outbound delivery strictly require an authenticated human staff session.

CREATE TABLE public.client_outbound_drafts (
    id BIGSERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES public.clients(id) ON DELETE CASCADE,
    practice_id INTEGER NULL REFERENCES public.practices(id) ON DELETE SET NULL,
    channel TEXT NOT NULL CHECK (channel IN ('whatsapp', 'email', 'note')),
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'it', 'id')),
    subject TEXT NULL,
    body TEXT NOT NULL CHECK (length(btrim(body)) > 0),
    dedup_marker TEXT NULL,
    owner_team TEXT NULL CHECK (
        owner_team IS NULL
        OR owner_team IN ('visa', 'company', 'tax', 'accounting', 'ops', 'client_success')
    ),
    assigned_backup_email TEXT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review' CHECK (
        status IN (
            'pending_review',
            'approved_sending',
            'queued',
            'sent',
            'send_failed',
            'needs_reconciliation',
            'dismissed'
        )
    ),
    attempt_token TEXT NULL,
    created_by TEXT NOT NULL,
    approved_by TEXT NULL,
    approved_at TIMESTAMPTZ NULL,
    sent_at TIMESTAMPTZ NULL,
    send_error TEXT NULL,
    external_message_id TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_client_outbound_drafts_client_dedup
    ON public.client_outbound_drafts (client_id, dedup_marker)
    WHERE dedup_marker IS NOT NULL;

CREATE INDEX idx_client_outbound_drafts_client_status
    ON public.client_outbound_drafts (client_id, status, created_at DESC);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE public.client_outbound_drafts TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TABLE IF EXISTS public.client_outbound_drafts;
