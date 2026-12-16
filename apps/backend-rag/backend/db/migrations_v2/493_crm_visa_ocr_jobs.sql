-- A durable, document-bound handoff between CRM reads and the Drive worker.
SET LOCAL lock_timeout = '5s';

CREATE TABLE crm_visa_ocr_jobs (
    document_id bigint PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','leased','completed','review')),
    attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token uuid,
    requested_snapshot bytea,
    CHECK ((status = 'leased') = (lease_token IS NOT NULL))
);
CREATE INDEX crm_visa_ocr_ready ON crm_visa_ocr_jobs (available_at,document_id)
    WHERE status IN ('pending','leased');

-- The same file may appear in more than one column. A populated id must
-- not mask a disagreeing link here or a cross-holder alias on another row.
CREATE FUNCTION crm_visa_ocr_refs(d documents) RETURNS text[] LANGUAGE sql IMMUTABLE AS $$
    SELECT array_remove(ARRAY[
        nullif(btrim(d.file_id,E' \t\n\r\f' || chr(160)),''),
        substring(d.google_drive_file_url from '(?:/d/|[?&]id=)([A-Za-z0-9_-]+)'),
        substring(d.file_url from '(?:/d/|[?&]id=)([A-Za-z0-9_-]+)')
    ], NULL)
$$;

CREATE FUNCTION crm_visa_ocr_file(d documents) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT (crm_visa_ocr_refs(d))[1]
$$;

-- A staff retry is allowed to read a reviewed page only while the exact
-- document and the fields staff saw are unchanged, including across a crash.
CREATE FUNCTION crm_visa_ocr_snapshot(d documents) RETURNS bytea LANGUAGE sql STABLE AS $$
    SELECT sha256(convert_to(jsonb_build_array(d.client_id, d.family_member_id, crm_visa_ocr_file(d),
           d.content_hash, d.document_type, d.document_category, d.file_name, d.subfolder,
           d.status, d.intake_proposal_id, d.ocr_status, d.issue_date,
           d.expiry_date, d.ocr_extracted_data)::text,'UTF8'))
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
                 'permanentstaypermit','immigrationdocument','telexvisa','visakunjungan')
            OR (lower(btrim(d.document_type)) ~ '^((e|electronic)[ _-]?visa|(e[ _-]?)?(k?itas|k?itap|itk|imk|merp)|stay[ _-]permit)($|[ _-]|[0-9])'
                AND d.document_type !~* '(receipt|invoice|payment|application|request|sponsor|letter)')
            OR (d.document_category='immigration' AND
                lower(btrim(d.document_type)) ~ '^([a-e][0-9]{1,2}[a-z]?|f[14])($|[ _-])')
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
    SELECT crm_visa_ocr_file(d) = ALL(crm_visa_ocr_refs(d))
      AND EXISTS (SELECT 1 FROM clients c WHERE c.id=d.client_id AND c.deleted_at IS NULL
        AND lower(coalesce(c.status,'')) NOT IN ('archived','inactive'))
      AND NOT EXISTS (
        SELECT 1 FROM documents x WHERE x.id<>d.id AND x.deleted_at IS NULL
            AND NOT coalesce(x.is_archived,false) AND x.status IS DISTINCT FROM 'deleted'
            AND (x.client_id,x.family_member_id) IS DISTINCT FROM (d.client_id,d.family_member_id)
            AND (crm_visa_ocr_file(d)=ANY(crm_visa_ocr_refs(x))
                 OR lower(btrim(x.content_hash))=nullif(lower(btrim(d.content_hash)),''))
      )
$$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nuzantara_readonly') THEN
        GRANT SELECT ON crm_visa_ocr_jobs TO nuzantara_readonly;
    END IF;
END $$;

-- === ROLLBACK ===
DROP FUNCTION IF EXISTS crm_visa_ocr_bound(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_needed(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_candidate(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_snapshot(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_file(documents);
DROP FUNCTION IF EXISTS crm_visa_ocr_refs(documents);
DROP TABLE IF EXISTS crm_visa_ocr_jobs;
