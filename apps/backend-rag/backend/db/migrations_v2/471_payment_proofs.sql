-- depends: 468
-- 471: payment proofs captured from the three WhatsApp groups, kept as they arrived (spec SPEC-restart sections 0 and 4,
-- unit U2a). One row per distinct file (source_sha256 is the Pro ledger identity). The row carries the proof AS IT IS:
-- the file in Drive, the group, the sender, the time and the caption. No amount, currency, company, payer, kind or OCR
-- text is stored here: a proof is not read on this side. "To link" means both link columns are NULL and nothing else;
-- the link columns are written by the attach unit only and are evidence, never a payment state. A deleted bank
-- transaction sends the proof back to "to link" (ON DELETE SET NULL). linked_by / linked_at carry no CHECK tying them to
-- the link columns, so that SET NULL can never block a statement delete. capture_section is the capture's two-valued
-- sort (a proof or a post that is not one); delivery_mode says whether the row came live or from the backfill.

CREATE TABLE payment_proofs (
    id BIGSERIAL PRIMARY KEY,
    source_sha256 TEXT NOT NULL UNIQUE CHECK (source_sha256 ~ '^[a-f0-9]{64}$'),
    source_message_id BIGINT NOT NULL CHECK (source_message_id > 0),
    group_key TEXT NOT NULL CHECK (group_key IN ('tax', 'visa', 'bni')),
    posted_at TIMESTAMPTZ NOT NULL,
    poster_name TEXT,
    poster_phone TEXT,
    poster_email TEXT,
    caption JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(caption) = 'array'),
    file_mime TEXT NOT NULL CHECK (file_mime IN ('image/jpeg', 'image/png', 'image/webp', 'application/pdf')),
    file_size INTEGER NOT NULL CHECK (file_size > 0 AND file_size <= 16777216),
    file_md5 TEXT NOT NULL CHECK (file_md5 ~ '^[a-f0-9]{32}$'),
    drive_file_id TEXT,
    capture_section TEXT NOT NULL DEFAULT 'proof' CHECK (capture_section IN ('proof', 'not_a_proof')),
    delivery_mode TEXT NOT NULL DEFAULT 'live' CHECK (delivery_mode IN ('live', 'backfill')),
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    link_invoice_id BIGINT,
    link_bank_txn_id BIGINT REFERENCES bank_transactions(id) ON DELETE SET NULL,
    linked_by TEXT,
    linked_at TIMESTAMPTZ,
    link_version INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_payment_proofs_to_link ON payment_proofs (posted_at DESC)
    WHERE link_invoice_id IS NULL AND link_bank_txn_id IS NULL;
CREATE INDEX idx_payment_proofs_link_invoice ON payment_proofs (link_invoice_id);
CREATE INDEX idx_payment_proofs_link_bank_txn ON payment_proofs (link_bank_txn_id);

-- Append-only history of attach / unlink, written by the attach unit (no UPDATE or DELETE statement anywhere).
-- bank_txn_id has no FK on purpose: the history survives a statement delete.
CREATE TABLE payment_proof_link_events (
    id BIGSERIAL PRIMARY KEY,
    proof_id BIGINT NOT NULL REFERENCES payment_proofs(id),
    action TEXT NOT NULL CHECK (action IN ('link', 'unlink')),
    invoice_id BIGINT,
    bank_txn_id BIGINT,
    actor TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_payment_proof_link_events_proof ON payment_proof_link_events (proof_id, at);

-- === ROLLBACK ===
-- The proofs and their attach history go; the Drive originals stay (nothing here deletes a file). Rows carry sender data, so no readonly grant is given.
DROP TABLE payment_proof_link_events;
DROP TABLE payment_proofs;
