-- depends: 420
-- Tax October 2026, the last two rows of the tax team's list: two client records, one link, five practices, opened in
-- Final delivery (owner order 2026-11-30, repeated 2026-12-01; on 2026-12-01 20:10 WITA the owner authorized creating
-- the client records of the two people who had none: "if they do not exist in Kita you are authorized to create them").
-- Data only: ids, codes, amounts and digests, never a name, an email or a phone.
--
-- What. Row P: a personal tax registration (personal NPWP and Coretax activation) done for a person with no client
-- record. Row W: four corporate services (annual corporate tax return 2024 and 2025, EFIN application, corporate
-- Coretax activation) done for company 2465, which has documents in the CRM but no linked client; its director has no
-- client record either. Migrations 403, 404, 410 and 420 are on production (34 practices); these are the last five.
-- The practices work as in 420: born at status 'on_process', payment_status 'paid', so the only step left is the
-- assignee's first proof upload in Final delivery, which completes the practice and books the delivery bonus through
-- the existing code. No invoice, no cash-out and no reconciliation row is written, and no client message is sent.
--
-- The PII design. The repository may not hold a name, so the two names are not literals. Each is READ from a
-- production row that already holds it (person P: the description of bank_transactions 885, a credit; person W: the
-- file name of company_documents 26480, of company 2465, not deleted) by a fixed derivation, and the derived name must
-- match a SHA-256 digest written below, else the migration RAISEs and writes nothing. A digest is not a name.
--
-- Each person's client record is resolved in this order, under an advisory transaction lock on the source token:
-- (a) the record this migration created earlier (metadata manual_tax_client source), (b) else the one LIVE record with
-- the same name (case and surrounding spaces ignored; two or more RAISE, never a guess), (c) else a new name-only
-- record: status active, type individual, assigned to the practice's team member, created_by 'migration-421', no
-- email, no phone, no nationality. For a record with no email and no phone nothing client-facing is sent: the clients
-- INSERT triggers (check_minor_client needs a birth date, phone normalisation, the memory sync, notify_client_change)
-- only write internal rows and a pg_notify on the client_changed channel, whose bus delivery is {in_app, bridge}; its
-- INSERT consumer (on_client_changed) writes an internal bridge outbox event, creates the client's Drive folder
-- through the service account and logs an internal interaction. No welcome email or WhatsApp is reachable from here.
-- Person W is then linked to company 2465 as director (50.00, active) if no link exists, any status counting as
-- existing, exactly as 404 does it, under the same advisory lock the CRM's own link route takes.
--
-- created_at = inquiry_date = 2026-11-30 18:15 WITA (owner decision for every October row): a first proof on
-- December 1-5 counts for the November bonus month under the proof-grace rule of 2026-11-29. created_by stays NULL.
-- assigned_to is read from team_members by id. source_idempotency_key is 'manual-tax:2026-10:<source token>:<code>:<seq>'
-- and does not depend on the client id, so a second run inserts nothing whatever step (a)-(c) resolved. The keys of 403
-- have four segments, 420's five with numeric ids, 404's 'close:' and 410's 'internal:' prefixes: none can equal these.
--
-- Behaviour per database. A table missing or NEITHER source row present (fresh, CI, fixtures): a NOTICE, nothing
-- written. At least one present (production): everything must resolve, else RAISE EXCEPTION and nothing at all is
-- written (one transaction): both source rows, each name and its digest, the credit and the company of the sources,
-- company 2465, the practice types, the bonus rates, the team members (active, tax, with an email), the name lookups.
-- After the writes the five keys, their client and the link must exist, else RAISE.
--
-- Locks: advisory transaction locks on the client source tokens and on the link; row share locks (FOR SHARE) on the
-- reference rows it validates; plain inserts. No table-level lock, no rewrite, no constraint or index change.
--
-- ROLLBACK (after the marker): the practices only, exactly as 420. The two client records and the link are NEVER
-- deleted: other records may have been attached to them since (the same choice 404 made for its link).
DO $$
DECLARE
    batch CONSTANT jsonb := '[
        ["bank-885",null,"tax_npwp_personal_coretax","4db68732-1f66-420e-93f7-cedcad404779",1000000,"NPWP Personal + Coretax Activation, done in October 2026",1],
        ["company-2465",2465,"tax_annual_company","fa697daf-8d01-4e03-832a-a00626554a76",3750000,"Annual Tax Company (SPT Badan) 2024, done in October 2026",1],
        ["company-2465",2465,"tax_annual_company","fa697daf-8d01-4e03-832a-a00626554a76",3750000,"Annual Tax Company (SPT Badan) 2025, done in October 2026",2],
        ["company-2465",2465,"tax_efin_application","fa697daf-8d01-4e03-832a-a00626554a76",1000000,"EFIN Application, done in October 2026",1],
        ["company-2465",2465,"tax_coretax_activation_company","fa697daf-8d01-4e03-832a-a00626554a76",1000000,"Coretax Activation Company, done in October 2026",1]
    ]'::jsonb;
    expected CONSTANT integer := 5;
    bank_id CONSTANT integer := 885;
    document_id CONSTANT integer := 26480;
    document_company CONSTANT integer := 2465;
    digest_p CONSTANT text := 'c0229b9a0829d4f90061d382d87d2822fa96effd60fcd3ed4d9ef5abbe03a10b';  -- pragma: allowlist secret
    digest_w CONSTANT text := 'c09b02fbaeb57db95bdfda0935586ce7d5dac136b8fbc5ef12fcfbc404baf114';  -- pragma: allowlist secret
    link_note CONSTANT text := 'manual-tax:2026-10 migration 421';
    client_note CONSTANT text := 'Created for the tax practices of October 2026 (owner order 2026-12-01). Name only: contact data to be completed by the team.';
    opened_at CONSTANT timestamptz := TIMESTAMPTZ '2026-11-30 18:15:00+08';
    bank_row record;
    doc_row record;
    name_p text;
    name_w text;
    r record;
    p record;
    resolved jsonb := '{}'::jsonb;
    cid integer;
    hits integer;
    present integer;
    clients_created integer := 0;
    links_created integer := 0;
    inserted integer := 0;
    n integer;
    reason text;
BEGIN
    IF to_regclass('practices') IS NULL OR to_regclass('clients') IS NULL
       OR to_regclass('bank_transactions') IS NULL OR to_regclass('company_documents') IS NULL THEN
        RAISE NOTICE '421: source rows not here; nothing inserted';
        RETURN;
    END IF;
    IF jsonb_array_length(batch) <> expected THEN
        RAISE EXCEPTION '421: the batch holds % rows, expected %; nothing inserted', jsonb_array_length(batch), expected;
    END IF;

    SELECT * INTO bank_row FROM bank_transactions WHERE id = bank_id;
    SELECT * INTO doc_row FROM company_documents WHERE id = document_id;
    IF bank_row.id IS NULL AND doc_row.id IS NULL THEN
        RAISE NOTICE '421: source rows not here; nothing inserted';
        RETURN;
    END IF;
    IF bank_row.id IS NULL THEN
        RAISE EXCEPTION '421: bank transaction % missing while the document row exists; nothing inserted', bank_id;
    END IF;
    IF doc_row.id IS NULL THEN
        RAISE EXCEPTION '421: company document % missing while the bank row exists; nothing inserted', document_id;
    END IF;
    IF bank_row.direction IS DISTINCT FROM 'credit' THEN
        RAISE EXCEPTION '421: bank transaction % is not a credit; nothing inserted', bank_id;
    END IF;
    IF doc_row.company_id IS DISTINCT FROM document_company OR doc_row.deleted_at IS NOT NULL THEN
        RAISE EXCEPTION '421: company document % is not a live document of company %; nothing inserted',
            document_id, document_company;
    END IF;

    name_p := initcap(lower(substring(bank_row.description from 'DARI ([A-Z][A-Z ]*[A-Z]) [0-9]{6,}')));
    name_w := substring(doc_row.file_name from '^Passport - (.+)\.jpg$');
    IF NULLIF(btrim(name_p), '') IS NULL OR encode(sha256(convert_to(name_p, 'UTF8')), 'hex') <> digest_p THEN
        RAISE EXCEPTION '421: the name of source bank-% does not match its digest; nothing inserted', bank_id;
    END IF;
    IF NULLIF(btrim(name_w), '') IS NULL OR encode(sha256(convert_to(name_w, 'UTF8')), 'hex') <> digest_w THEN
        RAISE EXCEPTION '421: the name of source company-% does not match its digest; nothing inserted', document_company;
    END IF;

    FOR r IN
        SELECT e ->> 0 AS token, (e ->> 1)::integer AS company_id, e ->> 2 AS code, e ->> 3 AS member_id,
               (e ->> 4)::numeric AS fee
          FROM jsonb_array_elements(batch) e
    LOOP
        reason := NULL;
        IF r.fee < 0 THEN
            reason := 'negative fee';
        END IF;
        -- FOR SHARE: the reference rows stay as validated until this transaction commits.
        IF reason IS NULL AND r.company_id IS NOT NULL THEN
            PERFORM 1 FROM companies WHERE id = r.company_id FOR SHARE;
            IF NOT FOUND THEN reason := 'company missing'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM practice_types WHERE code = r.code AND is_active FOR SHARE;
            IF NOT FOUND THEN reason := 'practice type missing or inactive'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM hr_bonus_rates WHERE practice_type_code = r.code AND is_active FOR SHARE;
            IF NOT FOUND THEN reason := 'no active bonus rate for the practice type'; END IF;
        END IF;
        IF reason IS NULL THEN
            PERFORM 1 FROM team_members
             WHERE id = r.member_id AND active IS TRUE AND lower(btrim(department)) = 'tax'
               AND NULLIF(btrim(email), '') IS NOT NULL FOR SHARE;
            IF NOT FOUND THEN reason := 'team member missing, inactive, not tax or without an email'; END IF;
        END IF;
        IF reason IS NOT NULL THEN
            RAISE EXCEPTION '421: source % code %: %; nothing inserted', r.token, r.code, reason;
        END IF;
    END LOOP;

    -- Each person's client record: created earlier by this file, else the one live record of that name, else new.
    FOR p IN
        SELECT 'bank-' || bank_id AS token, name_p AS person_name, '4db68732-1f66-420e-93f7-cedcad404779' AS member_id
        UNION ALL
        SELECT 'company-' || document_company, name_w, 'fa697daf-8d01-4e03-832a-a00626554a76'
    LOOP
        PERFORM pg_advisory_xact_lock(hashtext('manual-tax:2026-10:client:' || p.token));
        cid := NULL;
        SELECT count(*) INTO hits FROM clients
         WHERE deleted_at IS NULL AND metadata -> 'manual_tax_client' ->> 'source' = p.token;
        IF hits > 1 THEN
            RAISE EXCEPTION '421: % clients created earlier for source %; nothing inserted', hits, p.token;
        ELSIF hits = 1 THEN
            SELECT id INTO cid FROM clients
             WHERE deleted_at IS NULL AND metadata -> 'manual_tax_client' ->> 'source' = p.token;
        ELSE
            SELECT count(*) INTO hits FROM clients
             WHERE deleted_at IS NULL AND lower(btrim(full_name)) = lower(p.person_name);
            IF hits > 1 THEN
                RAISE EXCEPTION '421: % live clients carry the name of source %; nothing inserted', hits, p.token;
            ELSIF hits = 1 THEN
                SELECT id INTO cid FROM clients
                 WHERE deleted_at IS NULL AND lower(btrim(full_name)) = lower(p.person_name);
            ELSE
                INSERT INTO clients (full_name, status, client_type, assigned_to, created_by, notes, metadata)
                SELECT p.person_name, 'active', 'individual', btrim(tm.email), 'migration-421', client_note,
                       jsonb_build_object('manual_tax_client',
                                          jsonb_build_object('migration', 421, 'source', p.token))
                  FROM team_members tm WHERE tm.id = p.member_id
                RETURNING id INTO cid;
                clients_created := clients_created + 1;
            END IF;
        END IF;
        IF cid IS NULL THEN
            RAISE EXCEPTION '421: no client resolved for source %; nothing inserted', p.token;
        END IF;
        resolved := resolved || jsonb_build_object(p.token, cid);
    END LOOP;

    -- Person W is the director of company 2465 (the key every writer of this link takes: link_lock_key in
    -- services/invoicing/invoice_company.py). A link of any status counts as existing.
    cid := (resolved ->> ('company-' || document_company))::integer;
    PERFORM pg_advisory_xact_lock(hashtext('invoice-company:link:' || cid || ':' || document_company));
    INSERT INTO client_company_links (client_id, company_id, role, ownership_percentage, status, notes)
    VALUES (cid, document_company, 'director', 50.00, 'active', link_note)
    ON CONFLICT (client_id, company_id) DO NOTHING;
    GET DIAGNOSTICS n = ROW_COUNT;
    links_created := n;

    FOR r IN
        SELECT e ->> 0 AS token, (e ->> 1)::integer AS company_id, e ->> 2 AS code, e ->> 3 AS member_id,
               (e ->> 4)::numeric AS fee, e ->> 5 AS notes, e ->> 6 AS seq
          FROM jsonb_array_elements(batch) e
    LOOP
        INSERT INTO practices (
            client_id, practice_type_id, status, priority, quoted_price, assigned_to, notes, start_date,
            created_at, inquiry_date, payment_status, invoice_company_id, source_idempotency_key, metadata
        )
        SELECT (resolved ->> r.token)::integer, pt.id, 'on_process', 'normal', r.fee, btrim(tm.email),
               r.notes, DATE '2026-11-30', opened_at, opened_at, 'paid', r.company_id,
               'manual-tax:2026-10:' || r.token || ':' || r.code || ':' || r.seq,
               jsonb_build_object('manual_tax_process', jsonb_build_object(
                   'fiscal_month', '2026-10', 'migration', 421, 'ordered', 'owner, 2026-11-30',
                   'invoice', 'none: paid outside Kita', 'income', 'to be recorded by accounting'))
          FROM practice_types pt, team_members tm
         WHERE pt.code = r.code AND tm.id = r.member_id
        ON CONFLICT (source_idempotency_key) WHERE source_idempotency_key IS NOT NULL DO NOTHING;
        GET DIAGNOSTICS n = ROW_COUNT;
        inserted := inserted + n;
    END LOOP;

    -- Postconditions: every key exists (a conflict with an earlier run counts as existing) and names the resolved
    -- client, and the link exists.
    SELECT count(DISTINCT p2.id) INTO present FROM practices p2
      JOIN jsonb_array_elements(batch) e
        ON p2.source_idempotency_key = 'manual-tax:2026-10:' || (e ->> 0) || ':' || (e ->> 2) || ':' || (e ->> 6)
       AND p2.client_id = (resolved ->> (e ->> 0))::integer;
    IF present <> expected THEN
        RAISE EXCEPTION '421: only % of % practices exist for their client after the insert; nothing inserted',
            present, expected;
    END IF;
    PERFORM 1 FROM client_company_links
     WHERE client_id = (resolved ->> ('company-' || document_company))::integer AND company_id = document_company;
    IF NOT FOUND THEN
        RAISE EXCEPTION '421: the director of company % is not linked after the insert; nothing inserted',
            document_company;
    END IF;
    RAISE NOTICE '421: % clients created, % link created, % of % practices inserted',
        clients_created, links_created, inserted, expected;
END $$;

-- === ROLLBACK ===
-- Only the untouched practices, as 420: still on_process, no delivery slot, title, fingerprint or completion, no bonus
-- event, no ledger row, no document, invoice, document request, situation answer or required-document row. The two
-- client records and the link are never deleted here. The candidates are locked first (a writer holding a practice
-- finishes before the guards are read); the DELETE is a fresh statement, so its guards see what that writer committed.
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    PERFORM 1 FROM practices
     WHERE source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND metadata -> 'manual_tax_process' ->> 'migration' = '421'
     ORDER BY id FOR UPDATE;
END $$;
DO $$
BEGIN
    IF to_regclass('practices') IS NULL THEN RETURN; END IF;
    DELETE FROM practices p
     WHERE p.source_idempotency_key LIKE 'manual-tax:2026-10:%'
       AND p.metadata -> 'manual_tax_process' ->> 'migration' = '421'
       AND p.status = 'on_process'
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_slots s WHERE s.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_titles t WHERE t.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_fingerprints f WHERE f.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events b WHERE b.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_document_requests q WHERE q.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_situation x WHERE x.practice_id = p.id)
       AND NOT EXISTS (SELECT 1 FROM practice_required_documents rd WHERE rd.practice_id = p.id);
END $$;
