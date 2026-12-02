-- depends: 443
-- A Drive ID must survive a lost upload acknowledgement before another attempt.
CREATE TABLE issued_visa_receipts (
    emission_key text PRIMARY KEY,
    visa_key text NOT NULL UNIQUE,
    holder_binding text NOT NULL,
    client_id integer NOT NULL REFERENCES clients(id),
    family_member_id integer REFERENCES client_family_members(id),
    practice_id integer REFERENCES practices(id),
    folder_id text NOT NULL,
    file_id text NOT NULL UNIQUE,
    sha256 text NOT NULL,
    document_id integer REFERENCES documents(id),
    silent_completion_at timestamptz
);
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nuzantara_readonly') THEN
        GRANT SELECT ON TABLE issued_visa_receipts TO nuzantara_readonly;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION notify_practice_change()
RETURNS TRIGGER AS $$
DECLARE
    payload      JSONB;
    outbox_id    BIGINT;
BEGIN
    IF (OLD.status IS DISTINCT FROM NEW.status)
       OR (OLD.payment_status IS DISTINCT FROM NEW.payment_status)
    THEN
        payload := jsonb_build_object(
            'practice_id',   NEW.id,
            'client_id',     NEW.client_id,
            'old_status',    OLD.status,
            'new_status',    NEW.status,
            'old_payment',   OLD.payment_status,
            'new_payment',   NEW.payment_status,
            'assigned_to',   NEW.assigned_to,
            'ts',            EXTRACT(EPOCH FROM NOW())
        );

        IF NEW.status = 'completed' AND OLD.payment_status IS NOT DISTINCT FROM NEW.payment_status
           AND current_setting('nuzantara.issued_visa_silent', true) = 'on' THEN
            payload := payload || jsonb_build_object('issued_visa_silent', true);
        END IF;

        INSERT INTO events_outbox (channel, payload)
        VALUES ('practice_changed', payload)
        RETURNING id INTO outbox_id;

        PERFORM pg_notify(
            'practice_changed',
            (payload || jsonb_build_object('_outbox_id', outbox_id))::text
        );
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- === ROLLBACK ===
LOCK TABLE issued_visa_receipts IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM issued_visa_receipts) THEN
        RAISE EXCEPTION 'Preserve issued visa delivery receipts before rollback';
    END IF;
END $$;
DROP TABLE issued_visa_receipts;


CREATE OR REPLACE FUNCTION notify_practice_change()
RETURNS TRIGGER AS $$
DECLARE
    payload      JSONB;
    outbox_id    BIGINT;
BEGIN
    IF (OLD.status IS DISTINCT FROM NEW.status)
       OR (OLD.payment_status IS DISTINCT FROM NEW.payment_status)
    THEN
        payload := jsonb_build_object(
            'practice_id',   NEW.id,
            'client_id',     NEW.client_id,
            'old_status',    OLD.status,
            'new_status',    NEW.status,
            'old_payment',   OLD.payment_status,
            'new_payment',   NEW.payment_status,
            'assigned_to',   NEW.assigned_to,
            'ts',            EXTRACT(EPOCH FROM NOW())
        );

        INSERT INTO events_outbox (channel, payload)
        VALUES ('practice_changed', payload)
        RETURNING id INTO outbox_id;

        PERFORM pg_notify(
            'practice_changed',
            (payload || jsonb_build_object('_outbox_id', outbox_id))::text
        );
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
