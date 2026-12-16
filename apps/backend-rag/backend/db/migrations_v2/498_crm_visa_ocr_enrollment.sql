-- Enroll only the currently bound source. This adds no provider or credentials.
SET LOCAL lock_timeout = '5s';

ALTER TABLE crm_visa_ocr_jobs ADD COLUMN classified_source bytea, ADD COLUMN existing_expiry bytea;

-- Names, references and real document contents never enter the jobs table.
CREATE FUNCTION crm_visa_ocr_source(d documents) RETURNS bytea LANGUAGE sql STABLE AS $$
    SELECT sha256(convert_to(jsonb_build_array(
        d.id, d.client_id, d.family_member_id, d.file_id, d.google_drive_file_url,
        d.file_url, d.storage_type, d.content_hash, d.document_type, d.file_name,
        d.document_category, d.intake_proposal_id
    )::text,'UTF8'))
$$;

ALTER FUNCTION crm_visa_ocr_candidate(documents) RENAME TO crm_visa_ocr_typed;

-- Mirror neutral upload aliases and competing filename evidence in permit_label.py.
CREATE FUNCTION crm_visa_ocr_neutral(label text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT btrim(lower(regexp_replace(normalize(coalesce(label,''),NFKC),'[[:space:]_‐‑‒–—−-]+',' ','g')))
        IN ('','other','misc document','document','unknown','misc','uncategorized','profile document','family document')
$$;

CREATE FUNCTION crm_visa_ocr_other_file(label text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT (t LIKE '%work permit%' AND t !~ '(^|[^a-z])(e ?)?(itk|k?itas|k?itap)([^a-z]|$)')
        OR (t ~ '(^|[^a-z])(pendirian|perubahan)([^a-z]|$)' AND t !~ '(^|[^a-z])investor ?visa([^a-z]|$)')
        OR t ~ 'receipt|invoice|payment|application|request|sponsor|letter|pembayaran|tagihan|kuitansi|kwitansi|permohonan|(^|[^a-z])(npwp|nib|akta|oss|berusaha|spt|lkpm|pph|ppn|pajak|bpjs|ktp|id card|imta|rptka|sktt|tax id|bukti (potong|bayar)|company profile|profil(e)? (pt|perseroan|perusahaan)|kemenkumham|menkumham|deed|surat|billing)([^a-z]|$)'
    FROM (SELECT lower(regexp_replace(normalize(coalesce(label,''),NFKC),'[[:space:]_‐‑‒–—−-]+',' ','g')) AS t) names
$$;

-- Apply precisely the original lifecycle, Drive and staff protection checks
-- to a neutral bucket or a named index, before accepting a routing hint.
CREATE FUNCTION crm_visa_ocr_generic(d documents) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT crm_visa_ocr_neutral(d.document_type)
    AND coalesce(d.ocr_status,'pending') NOT IN ('skipped','not_applicable')
    AND lower(normalize(coalesce(d.file_name,''),NFKC)) !~ 'passport|paspor|(^|[^a-z])pport([^a-z]|$|[a-f][0-9])'
    AND NOT crm_visa_ocr_other_file(d.file_name)
    AND crm_visa_ocr_typed(jsonb_populate_record(d, '{"document_type":"visa"}'::jsonb))
$$;

-- A name can route the reader. Only the actual form can supply the fields.
CREATE FUNCTION crm_visa_ocr_signal(label text, filename boolean)
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    WITH patterns AS (
        SELECT btrim(lower(regexp_replace(normalize(coalesce(label,''),NFKC),'[[:space:]_‐‑‒–—−-]+',' ','g'))) AS t,
            '(([a-e][0-9]{1,2}[a-z]?|f[14])(2[a-z][0-9]{0,2})?|b211[a-z]?)' AS idx,
            '((working ?|investor ?)?(e ?)?(k?itas|k?itap|imk|merp|itk)|(electronic ?)?((permanent|visit|limited) ?)?stay ?permit|(multiple ?(exit ?)?)?re ?entry( ?permit)?|(kartu ?)?(i[zj]in|visa) ?tinggal ?(terbatas|tetap)|residence ?permit|i[zj]in ?(tinggal ?kunjungan|masuk ?kembali)|((e|electronic|tourist|telex|family|investor|working|repatriation|visit) ?)?visa|visa ?(kunjungan|on ?arrival)|(e ?)?voa|telex)' AS family
    )
    SELECT (NOT filename AND t='immigration document') OR t ~ ((CASE WHEN filename THEN '(^|[^a-z])' ELSE '^' END) || family || '($|[^a-z]|' || idx || ')')
        OR t ~ ((CASE WHEN filename THEN '(^|[^a-z0-9])' ELSE '^' END) || idx || '($|[^a-z0-9]|' || family || ')')
    FROM patterns
$$;

CREATE FUNCTION crm_visa_ocr_candidate(d documents) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT coalesce(CASE
        WHEN coalesce(d.ocr_status,'pending') IN ('skipped','not_applicable') THEN false
        WHEN crm_visa_ocr_neutral(d.document_type)
        THEN crm_visa_ocr_generic(d) AND (
            d.document_category='immigration' OR crm_visa_ocr_signal(d.file_name,true)
            OR EXISTS (SELECT FROM crm_visa_ocr_jobs j WHERE j.document_id=d.id
                       AND j.classified_source=crm_visa_ocr_source(d))
        )
        ELSE NOT crm_visa_ocr_other_file(d.document_type) AND NOT crm_visa_ocr_other_file(d.file_name)
            AND (crm_visa_ocr_typed(d) OR (
                crm_visa_ocr_signal(d.document_type,false)
                AND crm_visa_ocr_typed(jsonb_populate_record(d, '{"document_type":"visa"}'::jsonb))
            ))
    END, false)
$$;

-- Retain a pre-existing date during recovery only for that same dated file.
CREATE FUNCTION crm_visa_ocr_expiry_binding(d documents) RETURNS bytea LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN d.expiry_date IS NOT NULL THEN sha256(convert_to(jsonb_build_array(
        d.id, d.client_id, d.family_member_id, crm_visa_ocr_file(d), d.content_hash,
        d.intake_proposal_id, d.expiry_date
    )::text,'UTF8')) END
$$;

CREATE FUNCTION crm_visa_ocr_enqueue() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    -- The staff editor always resends the routing columns, even for visibility alone.
    -- Test values before any insert, including on pre-migration rows without a job.
    IF TG_OP='UPDATE' AND
        (OLD.client_id,OLD.family_member_id,OLD.file_id,OLD.content_hash,OLD.document_type,
         OLD.google_drive_file_url,OLD.file_url,OLD.ocr_status,OLD.is_archived,OLD.deleted_at,
         OLD.status,OLD.storage_type,OLD.document_category,OLD.file_name,OLD.intake_proposal_id)
        IS NOT DISTINCT FROM
        (NEW.client_id,NEW.family_member_id,NEW.file_id,NEW.content_hash,NEW.document_type,
         NEW.google_drive_file_url,NEW.file_url,NEW.ocr_status,NEW.is_archived,NEW.deleted_at,
         NEW.status,NEW.storage_type,NEW.document_category,NEW.file_name,NEW.intake_proposal_id)
    THEN RETURN NEW; END IF;

    IF (crm_visa_ocr_candidate(NEW) AND crm_visa_ocr_needed(NEW)) IS NOT TRUE THEN
        RETURN NEW;
    END IF;

    -- Older reminder labels (e.g. Dependent KITAS) predate this routing
    -- vocabulary. Correcting a caption or filename on that same live, dated
    -- attachment must not put its countdown behind a new reading. A neutral
    -- upload without prior permit evidence can still become a new candidate.
    IF TG_OP='UPDATE' AND (
        crm_visa_ocr_candidate(OLD) OR (
            OLD.expiry_date IS NOT NULL
            AND coalesce(OLD.ocr_status,'pending') NOT IN ('skipped','not_applicable')
            AND crm_visa_ocr_typed(jsonb_populate_record(OLD, '{"document_type":"visa"}'::jsonb))
            AND (NOT crm_visa_ocr_neutral(OLD.document_type)
                OR nullif(OLD.ocr_extracted_data #>> '{raw_response,visa_type}', '') IS NOT NULL
                OR nullif(OLD.ocr_extracted_data #>> '{raw_response,permit_kind}', '') IS NOT NULL)
        )
    ) AND
       (OLD.client_id,OLD.family_member_id,crm_visa_ocr_file(OLD),OLD.intake_proposal_id)
       IS NOT DISTINCT FROM
       (NEW.client_id,NEW.family_member_id,crm_visa_ocr_file(NEW),NEW.intake_proposal_id)
       AND (OLD.content_hash IS NULL OR NEW.content_hash IS NULL OR OLD.content_hash=NEW.content_hash)
    THEN
        -- Same recognized attachment. A changed snapshot can invalidate a live
        -- automatic read, never enroll history or restart review or a staff retry.
        IF crm_visa_ocr_snapshot(OLD) IS DISTINCT FROM crm_visa_ocr_snapshot(NEW) THEN
            UPDATE crm_visa_ocr_jobs SET status='pending', lease_token=NULL, attempts=0,
                available_at=now(), existing_expiry=CASE
                    WHEN existing_expiry=crm_visa_ocr_expiry_binding(NEW) THEN existing_expiry END
            WHERE document_id=NEW.id AND status IN ('pending','leased') AND requested_snapshot IS NULL;
        END IF;
        RETURN NEW;
    END IF;

    -- New link, newly recognized upload, release, rebind or file replacement.
    INSERT INTO crm_visa_ocr_jobs(document_id) VALUES(NEW.id)
    ON CONFLICT(document_id) DO UPDATE SET
        status='pending', lease_token=NULL, attempts=0, available_at=now(), requested_snapshot=NULL,
        existing_expiry=NULL, classified_source=CASE
            WHEN crm_visa_ocr_jobs.classified_source=crm_visa_ocr_source(NEW)
            THEN crm_visa_ocr_jobs.classified_source END;
    RETURN NEW;
END $$;

-- A document writer needs no direct write access to jobs or leases.
DO $$
BEGIN
    EXECUTE format(
        'ALTER FUNCTION %I.crm_visa_ocr_enqueue() SECURITY DEFINER SET search_path TO pg_catalog, %I, pg_temp',
        current_schema(), current_schema()
    );
END $$;

CREATE TRIGGER crm_visa_ocr_enqueue_trg
AFTER INSERT OR UPDATE OF client_id,family_member_id,file_id,content_hash,document_type,
    google_drive_file_url,file_url,ocr_status,is_archived,deleted_at,status,storage_type,
    document_category,file_name,intake_proposal_id ON documents
FOR EACH ROW EXECUTE FUNCTION crm_visa_ocr_enqueue();
REVOKE ALL ON FUNCTION crm_visa_ocr_enqueue() FROM PUBLIC;

-- Recover recent interrupted uploads only. Do not replay the historical archive.
INSERT INTO crm_visa_ocr_jobs(document_id,existing_expiry)
SELECT id,crm_visa_ocr_expiry_binding(d) FROM documents d
WHERE created_at >= now() - interval '72 hours' AND ocr_status='pending'
    AND crm_visa_ocr_candidate(d)
ORDER BY created_at DESC, id DESC LIMIT 100
-- Earlier explicit reads may already own a lease or a staff snapshot.
-- Bind a previous date without changing that work, its state or its priority.
ON CONFLICT(document_id) DO UPDATE SET existing_expiry=EXCLUDED.existing_expiry
WHERE crm_visa_ocr_jobs.existing_expiry IS NULL AND EXCLUDED.existing_expiry IS NOT NULL
    AND crm_visa_ocr_jobs.status IN ('pending','leased','review');

-- === ROLLBACK ===
DROP TRIGGER IF EXISTS crm_visa_ocr_enqueue_trg ON documents;
DROP FUNCTION IF EXISTS crm_visa_ocr_enqueue();
DROP FUNCTION IF EXISTS crm_visa_ocr_expiry_binding(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_candidate(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_generic(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_neutral(text);
DROP FUNCTION IF EXISTS crm_visa_ocr_other_file(text);
DROP FUNCTION IF EXISTS crm_visa_ocr_signal(text,boolean);
ALTER FUNCTION crm_visa_ocr_typed(documents) RENAME TO crm_visa_ocr_candidate;
DROP FUNCTION IF EXISTS crm_visa_ocr_source(documents);
ALTER TABLE crm_visa_ocr_jobs DROP COLUMN IF EXISTS classified_source, DROP COLUMN IF EXISTS existing_expiry;
