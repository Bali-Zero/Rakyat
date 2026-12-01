-- depends: 414
-- 416: company cards, the two conditions of the final gate of batch 4 (migration 414). 6 changes on
-- 4 live cards: 4 rows are added, two on each accommodation-certificate card (the health office asks
-- two extra papers by group of business-classification code, and each card carried one group only, so a
-- business of the other group was never offered its papers), and 2 rows are reworded (the resolution
-- of the two revision cards also names a change of directors or commissioners). All four added rows are
-- conditional. The list is the one reviewed on 2026-12-01 (sha256 9dc94ba28899b2343c2a841a1ca39d9071959604e9ef16dedd8039896fe61412),
-- resolved by practice_types.code only: a code or a card that is absent from a database changes nothing
-- and does not fail. Data only; the cards themselves are not written. An added row never replaces a row
-- of the same key already on the card, whoever wrote it. A reworded row that no longer holds the values
-- this migration expects (someone edited it) is left as it is. Rows a reviewer added through the
-- document-request loop (source = 'request') are never touched. Practices that already exist keep the
-- slots they have.

INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, v.active, 'migration_416'
FROM (VALUES
    ('company_sls_hotel', 'food_handler_health_briefing_letter', 'Attendance letter, food-handler capacity session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your food handlers attended a food-handling capacity-building session.', 'client', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191', 'client_file', 'official', 9, true),
    ('company_sls_hotel', 'accommodation_cleanliness_briefing_letter', 'Attendance letter, accommodation-cleanliness session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your staff attended an accommodation-cleanliness briefing session.', 'client', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191', 'client_file', 'official', 10, true),
    ('company_sls_villa', 'food_safety_training_certificate_handlers', 'Food-safety training certificates, at least 50% of food handlers', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: food-safety training certificates for at least 50% of your food handlers.', 'client', 'only when the KBLI is 55110, 55194, 55120 or 55193', 'client_file', 'official', 9, true),
    ('company_sls_villa', 'accommodation_cleaning_staff_training_certificate', 'Training certificate of your cleaning staff', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: a training certificate for your cleaning (housekeeping) staff.', 'client', 'only when the KBLI is 55110, 55194, 55120 or 55193', 'client_file', 'official', 10, true)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order,
       active)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id
ON CONFLICT (practice_type_id, document_type) DO NOTHING;

UPDATE service_card_documents d
SET label = v.new_label, client_text = v.new_client_text,
    condition_text = v.new_condition_text::text, active = v.new_active
FROM (VALUES
    ('company_revision', 'shareholders_resolution', 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', true, 'Shareholders'' resolution (decision of the general meeting)', 'Only if your revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST)', true),
    ('company_revision_akta', 'shareholders_resolution', 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', true, 'Shareholders'' resolution (decision of the general meeting)', 'Only if your revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST)', true)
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

-- === ROLLBACK ===
-- The same UPDATE with old and new exchanged: a row is restored only where it still holds the new values.
-- Then the four added rows go, each only where it was written by this migration and still holds the
-- inserted words.
UPDATE service_card_documents d
SET label = v.new_label, client_text = v.new_client_text,
    condition_text = v.new_condition_text::text, active = v.new_active
FROM (VALUES
    ('company_revision', 'shareholders_resolution', 'Shareholders'' resolution (decision of the general meeting)', 'Only if your revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST)', true, 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', true),
    ('company_revision_akta', 'shareholders_resolution', 'Shareholders'' resolution (decision of the general meeting)', 'Only if your revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST)', true, 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', true)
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

DELETE FROM service_card_documents d
USING (VALUES
    ('company_sls_hotel', 'food_handler_health_briefing_letter', 'Attendance letter, food-handler capacity session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your food handlers attended a food-handling capacity-building session.', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191'),
    ('company_sls_hotel', 'accommodation_cleanliness_briefing_letter', 'Attendance letter, accommodation-cleanliness session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your staff attended an accommodation-cleanliness briefing session.', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191'),
    ('company_sls_villa', 'food_safety_training_certificate_handlers', 'Food-safety training certificates, at least 50% of food handlers', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: food-safety training certificates for at least 50% of your food handlers.', 'only when the KBLI is 55110, 55194, 55120 or 55193'),
    ('company_sls_villa', 'accommodation_cleaning_staff_training_certificate', 'Training certificate of your cleaning staff', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: a training certificate for your cleaning (housekeeping) staff.', 'only when the KBLI is 55110, 55194, 55120 or 55193')
) AS v(code, document_type, label, client_text, condition_text)
JOIN practice_types pt ON pt.code = v.code
WHERE d.practice_type_id = pt.id
  AND d.document_type = v.document_type
  AND d.created_by = 'migration_416'
  AND d.source <> 'request'
  AND d.label = v.label AND d.client_text = v.client_text
  AND d.condition_text = v.condition_text;
