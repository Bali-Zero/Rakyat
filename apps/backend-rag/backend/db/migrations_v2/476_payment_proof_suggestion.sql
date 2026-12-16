-- depends: 471
-- 476: one suggested amount per payment proof (unit U4b). The amount is read on the capture side from receipts whose whole
-- layout is known, and reaches this table through its own signed call. It is a suggestion the accountant checks on the
-- image: it never attaches a proof, never confirms a payment and never marks an invoice paid. The three columns are
-- filled together or not at all; NULL means no suggestion, and the page then behaves as it did before. Existing rows
-- get NULL and change in nothing else. (471 says no amount is stored in this table: that stays true of everything the
-- proof arrives with; these three columns are the one exception, and they are not part of the proof.)
-- num_nonnulls, not an OR of comparisons: a NULL inside a comparison would let a half-filled row pass the check.

ALTER TABLE payment_proofs
    ADD COLUMN suggested_amount_idr BIGINT CHECK (suggested_amount_idr > 0),
    ADD COLUMN suggested_reader TEXT,
    ADD COLUMN suggested_at TIMESTAMPTZ,
    ADD CONSTRAINT payment_proofs_suggestion_whole
        CHECK (num_nonnulls(suggested_amount_idr, suggested_reader, suggested_at) IN (0, 3));

-- === ROLLBACK ===
-- Only the suggestions go; the proofs, their files, their attachments and the history stay.
ALTER TABLE payment_proofs
    DROP CONSTRAINT payment_proofs_suggestion_whole,
    DROP COLUMN suggested_at,
    DROP COLUMN suggested_reader,
    DROP COLUMN suggested_amount_idr;
