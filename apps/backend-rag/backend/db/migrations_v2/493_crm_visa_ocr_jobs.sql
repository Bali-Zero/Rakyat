-- A durable, document-bound handoff between every CRM intake and the Drive worker.
SET LOCAL lock_timeout = '5s';

CREATE TABLE crm_visa_ocr_jobs (
    document_id bigint PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','leased','completed','review')),
    attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token uuid,
    CHECK ((status = 'leased') = (lease_token IS NOT NULL))
);
CREATE INDEX crm_visa_ocr_ready ON crm_visa_ocr_jobs (available_at,document_id)
    WHERE status IN ('pending','leased');

CREATE FUNCTION crm_visa_ocr_file(d documents) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(nullif(btrim(d.file_id),''),
        substring(d.google_drive_file_url from '(?:/d/|[?&]id=)([A-Za-z0-9_-]+)'),
        substring(d.file_url from '(?:/d/|[?&]id=)([A-Za-z0-9_-]+)'))
$$;

CREATE FUNCTION crm_visa_ocr_candidate(d documents) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT d.client_id IS NOT NULL AND d.deleted_at IS NULL AND NOT coalesce(d.is_archived,false)
        AND (d.status IN ('active','google_drive') OR
            (d.status='received' AND d.intake_proposal_id IS NOT NULL))
        AND d.verified_at IS NULL AND d.verified_by IS NULL
        AND d.rejection_reason IS NULL AND coalesce(d.storage_type,'google_drive')='google_drive'
        AND crm_visa_ocr_file(d) ~ '^[A-Za-z0-9_-]{10,200}$'
        AND (
            lower(regexp_replace(d.document_type,'[-_ ]','','g')) IN
                ('evisa','visa','electronicvisa','voa','evoa','itas','itap','kitas','kitap',
                 'itk','imk','merp','staypermit','reentrypermit','visitstaypermit','limitedstaypermit',
                 'permanentstaypermit','immigrationdocument','telexvisa','visakunjungan','eitas')
            OR (lower(btrim(d.document_type)) ~ '^(e[ _-]?visa|k?itas|k?itap|itk|imk|merp|stay[ _-]permit)[ _-]'
                AND d.document_type !~* '(receipt|invoice|payment|application|request|sponsor|letter)')
            OR (d.document_category='immigration' AND
                lower(btrim(d.document_type)) ~ '^[a-e][0-9]{1,2}[a-z]?($|[ _-])')
            OR (coalesce(lower(d.document_type),'') IN ('','other','misc_document','document')
                AND (d.document_category='immigration' OR d.file_name ~* '(^|[^a-z])(e[ _-]?)?(visa|voa|k?itas|k?itap|imk|itk|merp|b211[a-z]?|c31|telex|stay[ _-]permit|re[ _-]?entry[ _-]permit)([^a-z]|$)'))
        )
$$;

-- An approved intake may have completed its own classification already. Do
-- not reset that status or replace a read produced by a previous CRM job.
CREATE FUNCTION crm_visa_ocr_needed(d documents) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(d.ocr_status,'pending')='pending' OR (
        d.ocr_status='completed' AND d.intake_proposal_id IS NOT NULL
        AND NOT coalesce(d.ocr_extracted_data ? 'auto_triggered',false))
$$;

-- Resolve the owner twice, before downloading and before committing. A
-- duplicated file under another holder is never evidence for either profile.
CREATE FUNCTION crm_visa_ocr_bound(d documents) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM clients c WHERE c.id=d.client_id AND c.deleted_at IS NULL
        AND lower(coalesce(c.status,'')) NOT IN ('archived','inactive'))
      AND NOT EXISTS (
        SELECT 1 FROM documents x WHERE x.id<>d.id AND x.deleted_at IS NULL
            AND NOT coalesce(x.is_archived,false) AND x.status IS DISTINCT FROM 'deleted'
            AND (x.client_id,x.family_member_id) IS DISTINCT FROM (d.client_id,d.family_member_id)
            AND (x.file_id=crm_visa_ocr_file(d) OR x.content_hash=nullif(d.content_hash,'')
                 OR (x.file_id IS NULL AND crm_visa_ocr_file(x)=crm_visa_ocr_file(d)))
      )
$$;

CREATE FUNCTION crm_visa_ocr_enqueue() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF crm_visa_ocr_candidate(NEW) AND crm_visa_ocr_needed(NEW) THEN
        INSERT INTO crm_visa_ocr_jobs(document_id) VALUES(NEW.id)
        ON CONFLICT(document_id) DO UPDATE SET
            status='pending', lease_token=NULL, attempts=0, available_at=now()
        WHERE TG_OP='UPDATE' AND
           (OLD.client_id,OLD.family_member_id,OLD.file_id,OLD.content_hash,OLD.document_type,
            OLD.google_drive_file_url,OLD.file_url,OLD.ocr_status,OLD.is_archived,OLD.deleted_at,
            OLD.status,OLD.storage_type,OLD.document_category,OLD.file_name,OLD.intake_proposal_id)
           IS DISTINCT FROM
           (NEW.client_id,NEW.family_member_id,NEW.file_id,NEW.content_hash,NEW.document_type,
            NEW.google_drive_file_url,NEW.file_url,NEW.ocr_status,NEW.is_archived,NEW.deleted_at,
            NEW.status,NEW.storage_type,NEW.document_category,NEW.file_name,NEW.intake_proposal_id);
    END IF;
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
INSERT INTO crm_visa_ocr_jobs(document_id)
SELECT id FROM documents d
WHERE created_at >= now() - interval '72 hours' AND ocr_status='pending'
    AND crm_visa_ocr_candidate(d)
ORDER BY created_at DESC, id DESC LIMIT 100
ON CONFLICT DO NOTHING;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nuzantara_readonly') THEN
        GRANT SELECT ON crm_visa_ocr_jobs TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP TRIGGER IF EXISTS crm_visa_ocr_enqueue_trg ON documents;
DROP FUNCTION IF EXISTS crm_visa_ocr_enqueue();
DROP FUNCTION IF EXISTS crm_visa_ocr_bound(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_needed(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_candidate(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_file(documents);
DROP TABLE IF EXISTS crm_visa_ocr_jobs;
