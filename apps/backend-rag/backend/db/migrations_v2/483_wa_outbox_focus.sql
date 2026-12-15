-- depends: 482
-- Sender-owned receipt. Historical and older-writer rows remain inert.
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.wa_outbox
    ADD COLUMN IF NOT EXISTS focus_kind text,
    ADD COLUMN IF NOT EXISTS focus_epoch integer;

-- === ROLLBACK ===
-- Previous versions ignore both columns. Preserve populated receipts.
SET LOCAL lock_timeout = '5s';
DO $$
BEGIN
    LOCK TABLE public.wa_outbox IN ACCESS EXCLUSIVE MODE;
    IF EXISTS (SELECT FROM public.wa_outbox WHERE focus_kind IS NOT NULL OR focus_epoch IS NOT NULL) THEN
        RAISE EXCEPTION 'Preserve recorded WhatsApp choices';
    END IF;
    ALTER TABLE public.wa_outbox DROP COLUMN focus_kind, DROP COLUMN focus_epoch;
END $$;
