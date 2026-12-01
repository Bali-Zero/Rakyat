-- depends: 358
-- 412: client search keys for the NIB / NPWP read from documents (documents.ocr_extracted_data) and
-- for clients.custom_fields.npwp. Two IMMUTABLE functions and two expression indexes; no column is
-- added and no row is changed. The query (services/crm/client_search.py) uses the identical
-- expressions and matches EXACTLY on digits only (a NIB or NPWP typed with or without punctuation).
--
-- The functions run on every write of these rows through the indexes, so they never raise: a value
-- of an unexpected JSON shape gives no key. Only NIB / NPWP fields are read, never the passport,
-- visa or permit numbers the same JSON can hold.
-- IF EITHER FUNCTION CHANGES, A STORED INDEX ENTRY IS STALE: the migration that changes it must end
-- with REINDEX INDEX for the index that uses it.
SET LOCAL lock_timeout = '5s';
SET LOCAL search_path = public, pg_catalog;

-- Digits of the NIB / NPWP fields, under raw_response (the OCR writers) or at the top level.
CREATE OR REPLACE FUNCTION public.bz_document_ident_keys(ocr jsonb) RETURNS text[]
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $fn$
    SELECT COALESCE(array_agg(DISTINCT k.digits) FILTER (WHERE k.digits <> ''), '{}'::text[])
    FROM (
        SELECT regexp_replace(v.val #>> '{}', '[^0-9]', '', 'g') AS digits
        FROM (VALUES
            (ocr #> '{raw_response,nib_number}'), (ocr -> 'nib_number'),
            (ocr #> '{raw_response,nib}'), (ocr -> 'nib'),
            (ocr #> '{raw_response,npwp_number}'), (ocr -> 'npwp_number'),
            (ocr #> '{raw_response,npwp}'), (ocr -> 'npwp'),
            (ocr #> '{raw_response,company_npwp}'), (ocr -> 'company_npwp'),
            (ocr #> '{raw_response,npwp_company}'), (ocr -> 'npwp_company')
        ) AS v(val)
        WHERE jsonb_typeof(v.val) IN ('string', 'number')
    ) AS k
$fn$;

-- Takes custom_fields ->> 'npwp' as text: the column is json in some databases and jsonb in others,
-- and ->> is the same immutable expression on both. An array or an object gives no key.
CREATE OR REPLACE FUNCTION public.bz_custom_npwp_key(npwp text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $fn$
    SELECT CASE WHEN left(btrim(COALESCE(npwp, '')), 1) IN ('[', '{') THEN ''
        ELSE regexp_replace(COALESCE(npwp, ''), '[^0-9]', '', 'g')
    END
$fn$;

DO $migration$
BEGIN
    IF (
        SELECT count(*) FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'documents'
          AND (column_name IN ('client_id', 'status', 'deleted_at')
               OR (column_name = 'ocr_extracted_data' AND data_type = 'jsonb'))
    ) = 4 THEN
        CREATE INDEX IF NOT EXISTS idx_documents_ident_keys ON public.documents
            USING gin (public.bz_document_ident_keys(ocr_extracted_data));
    ELSE
        RAISE NOTICE 'Migration 412: documents (or one of its columns) not present; skipping its index.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'clients'
          AND column_name = 'custom_fields' AND data_type IN ('json', 'jsonb')
    ) THEN
        CREATE INDEX IF NOT EXISTS idx_clients_custom_npwp_key ON public.clients
            (public.bz_custom_npwp_key(custom_fields ->> 'npwp'));
    ELSE
        RAISE NOTICE 'Migration 412: clients.custom_fields (json or jsonb) not present; skipping its index.';
    END IF;
END
$migration$;

-- === ROLLBACK ===
-- The indexes are derived data: dropping them loses nothing. The functions are dropped last.
DROP INDEX IF EXISTS public.idx_clients_custom_npwp_key;
DROP INDEX IF EXISTS public.idx_documents_ident_keys;
DROP FUNCTION IF EXISTS public.bz_custom_npwp_key(text);
DROP FUNCTION IF EXISTS public.bz_document_ident_keys(jsonb);
