-- depends: 396, 405, 406, 408, 409, 411, 413, 415
-- 425: service cards, visa round 3, in two parts, resolved by practice_types.code only (a code that
-- is absent from a database changes nothing and does not fail). Data only: no table, column or
-- constraint changes. The list is the one reviewed on 2026-12-01 (sha256 4614e953a9c69379987c844b8f57035179809f621fac29d45285fbe52ac73b4a).
-- Part 1, 8 rows on 4 cards changed in place: 7 reword (the client text of the sponsor's identity
-- card says what a sponsor is and whose card it is; the client text of the sponsor's letter says that we
-- prepare it for the sponsor to sign) and 1 make_conditional (the parents' marriage certificate of the
-- newborn card is asked only when the parents are formally married: a condition sentence, a client text
-- that opens "Only if " and the structured condition parents_married = yes). A row that no longer holds
-- the values this migration expects (someone edited it) is left as it is and gets no condition; rows
-- added through the document-request loop (source = 'request') are never touched.
-- The condition INSERT writes a condition only where the card row still holds the new label, client text
-- and condition text, is active and is not a reviewer's row (service_card_documents.label, client_text,
-- condition_text, active, source), the question exists with situation_questions.active = true and every
-- listed answer is among the values of situation_questions.answers; a condition that already exists
-- for the same document_id and key (service_card_document_conditions) is left as it is. The rollback DELETE
-- removes a condition only where the card row still holds the new label, client text and condition text,
-- is active and is not a reviewer's row, and where service_card_document_conditions.answers equals the listed
-- answers; it never reads the question and keeps no record that this migration wrote the condition; a rollback
-- run after the answers stored on that condition (service_card_document_conditions.answers) were changed
-- leaves the condition and still restores the text of the row.
-- Part 2, 1 new card, active, 1 row: other_driving_license, one row asked of every client
-- (driving_licence_details). A card that already exists for the code is left as it is, with its documents:
-- the list is written only on a card this migration creates. The card seeds a new practice only where
-- SERVICE_CARDS_SEEDING_CODES lists its code or is '*'. The catalogue (practice_types) is not touched.

-- Part 1: rows in place. One guarded UPDATE, then one guarded INSERT of the structured condition.
UPDATE service_card_documents d
SET label = v.new_label, client_text = v.new_client_text,
    condition_text = v.new_condition_text::text, active = v.new_active
FROM (VALUES
    ('kitas_born', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'The marriage certificate of the child''s parents in the original language, and a translation into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', NULL, true, 'Parents'' marriage certificate or marriage book', 'Only if the child''s parents are formally married: their marriage certificate or marriage book, in the original language and, unless it is in Indonesian or English, with a translation into Indonesian by a sworn translator.', 'only when the parents are formally married', true),
    ('kitas_born', 'sponsor_id', 'Sponsor''s identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor''s identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_born_report', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_under', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_up', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_born_report', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_under', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_up', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true)
) AS v(code, document_type, old_label, old_client_text, old_condition_text, old_active,
       new_label, new_client_text, new_condition_text, new_active)
JOIN practice_types pt ON pt.code = v.code
WHERE d.practice_type_id = pt.id
  AND d.document_type = v.document_type
  AND d.source <> 'request'
  AND d.label = v.old_label
  AND d.client_text = v.old_client_text
  AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text
  AND d.active = v.old_active;

INSERT INTO service_card_document_conditions (document_id, key, answers)
SELECT d.id, v.key, v.answers::text[]
FROM (VALUES
    ('kitas_born', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'Only if the child''s parents are formally married: their marriage certificate or marriage book, in the original language and, unless it is in Indonesian or English, with a translation into Indonesian by a sworn translator.', 'only when the parents are formally married', 'parents_married', '{yes}')
) AS v(code, document_type, new_label, new_client_text, new_condition_text, key, answers)
JOIN practice_types pt ON pt.code = v.code
JOIN service_card_documents d ON d.practice_type_id = pt.id AND d.document_type = v.document_type
JOIN situation_questions sq ON sq.key = v.key
WHERE d.source <> 'request'
  AND d.label = v.new_label AND d.client_text = v.new_client_text
  AND d.condition_text = v.new_condition_text AND d.active
  AND sq.active
  AND v.answers::text[] <@ ARRAY(SELECT a.value ->> 'value' FROM jsonb_array_elements(sq.answers) AS a)
ON CONFLICT (document_id, key) DO NOTHING;

-- Part 2: cards, one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_425'
FROM (VALUES
    ('other_driving_license', 'visa', NULL, 'new')
) AS v(code, block, visa_type_code, stage)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (practice_type_id) DO NOTHING;

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_425'
FROM (VALUES
    ('other_driving_license', 'driving_licence_details', 'Your details for the driving licence form', 'For your Indonesian driving licence application: the names of your parents, your blood type, height, weight and marital status. A short note with these details is enough.', 'client', NULL, 'fresh', 'house', 1)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_425'
ON CONFLICT (practice_type_id, document_type) DO NOTHING;

-- === ROLLBACK ===
-- Part 1 first: the conditions go, each only where its card row still holds the new values and the
-- condition still holds the listed answers; then the same UPDATE with old and new exchanged: a row is
-- restored only where it still holds the new values.
DELETE FROM service_card_document_conditions c
USING (VALUES
    ('kitas_born', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'Only if the child''s parents are formally married: their marriage certificate or marriage book, in the original language and, unless it is in Indonesian or English, with a translation into Indonesian by a sworn translator.', 'only when the parents are formally married', 'parents_married', '{yes}')
) AS v(code, document_type, new_label, new_client_text, new_condition_text, key, answers)
JOIN practice_types pt ON pt.code = v.code
JOIN service_card_documents d ON d.practice_type_id = pt.id AND d.document_type = v.document_type
WHERE c.document_id = d.id AND c.key = v.key AND c.answers = v.answers::text[]
  AND d.source <> 'request'
  AND d.label = v.new_label AND d.client_text = v.new_client_text
  AND d.condition_text = v.new_condition_text AND d.active;

UPDATE service_card_documents d
SET label = v.new_label, client_text = v.new_client_text,
    condition_text = v.new_condition_text::text, active = v.new_active
FROM (VALUES
    ('kitas_born', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'Only if the child''s parents are formally married: their marriage certificate or marriage book, in the original language and, unless it is in Indonesian or English, with a translation into Indonesian by a sworn translator.', 'only when the parents are formally married', true, 'Parents'' marriage certificate or marriage book', 'The marriage certificate of the child''s parents in the original language, and a translation into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', NULL, true),
    ('kitas_born', 'sponsor_id', 'Sponsor''s identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor''s identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_born_report', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_under', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_up', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor (the person or company that guarantees their stay permit): a copy of that sponsor''s identity card (KTP, the Indonesian ID card). If the sponsor is a company, it is the card of an Indonesian representative of the company: usually its director or its HR manager; if the company''s owner is a foreigner, an Indonesian staff member. We confirm with you whose.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor identity card (KTP)', 'Only if the baby''s father or mother has a sponsor: a copy of that sponsor''s identity card (KTP, the Indonesian ID card).', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_born_report', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_under', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true),
    ('other_lapor_lahir_up', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor. We prepare it for the sponsor to sign.', 'only when the baby''s father or mother has a sponsor (penjamin)', true, 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'only when the baby''s father or mother has a sponsor (penjamin)', true)
) AS v(code, document_type, old_label, old_client_text, old_condition_text, old_active,
       new_label, new_client_text, new_condition_text, new_active)
JOIN practice_types pt ON pt.code = v.code
WHERE d.practice_type_id = pt.id
  AND d.document_type = v.document_type
  AND d.source <> 'request'
  AND d.label = v.old_label
  AND d.client_text = v.old_client_text
  AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text
  AND d.active = v.old_active;

-- Part 2: a card of this batch is one that holds a row of the list (the document-request loop rewrites
-- updated_by, so the card itself does not say who created it). Such a card goes with its list; where
-- a reviewer added a row through the loop, the card stays, inactive, with that row only. A card that
-- existed before this migration holds no row of the list and is not touched.
UPDATE service_cards sc
SET active = false, updated_at = now()
FROM practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'other_driving_license'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_425'
  );

DELETE FROM service_cards sc
USING practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'other_driving_license'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_425'
  )
  AND NOT EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by IS DISTINCT FROM 'migration_425'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_425'
  AND pt.code IN (
    'other_driving_license'
  );
