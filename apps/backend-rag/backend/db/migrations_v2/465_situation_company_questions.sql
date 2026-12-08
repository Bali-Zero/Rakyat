-- depends: 413, 414, 416, 426
-- 465: company questions on the live company cards (spec BLOCK-2-COMPANY section 6.1, slice B2-1). 11 closed
-- questions about the case and, for 30 conditional rows of 7 company cards, the answers under which each applies:
-- 34 condition records (two on each of the 4 location-inspection rows of company_alcohol_bc, meaning BOTH hold).
-- Data only: no table, column or constraint changes; no card, card row, slot or practice is written. Resolved by
-- practice_types.code, document_type and the row's live sentence (condition_text): a code, card or row absent from a
-- database, or a row whose sentence someone has changed, gets nothing and does not fail. A record is written only
-- where the row is active and not a reviewer's row (source = 'request'), and the question is active and lists every
-- answer; a record already on the same row and question is left as it is. The retired company_revision_akta card
-- gets none. The sentence stays the text staff read.

-- Questions: one row per line, in display order; sort_order continues after 413 (1-13) and 441 (14-19).
INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
SELECT v.key, v.question, v.answers::jsonb, v.fact_of, v.sort_order
FROM (VALUES
    ('alcohol_filing', 'Is this a first filing of the direct-seller permit (SKPL) for this premises, or a renewal of it?', '[{"value": "first_filing", "label": "A first filing"}, {"value": "renewal", "label": "A renewal"}]', 'practice', 20),
    ('nppbkc_status', 'For these premises, does the company need a new NPPBKC, or does it already hold a valid one?', '[{"value": "needs_new_nppbkc", "label": "It needs a new NPPBKC"}, {"value": "has_valid_nppbkc", "label": "It already holds a valid NPPBKC"}]', 'practice', 21),
    ('inspection_report_recent', 'Is a customs location-inspection report issued within the last 3 months available for these premises?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 22),
    ('drinking_water_depot', 'Is the food premises a drinking-water depot?', '[{"value": "yes", "label": "Yes, a drinking-water depot"}, {"value": "no", "label": "No"}]', 'practice', 23),
    ('holds_standard_certificate', 'Does the business hold a Standard Certificate or a licence for the food activity at this premises?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 24),
    ('outlet_tier', 'Which level does the property''s own food outlet fall under?', '[{"value": "slhs_level", "label": "Its own outlet, at the level of the food-hygiene certificate (SLHS)"}, {"value": "label_hsp_level", "label": "Its own outlet, at the level of the food hygiene and sanitation label (Label HSP)"}, {"value": "other_management_own_slhs", "label": "An outlet run by another management that holds its own SLHS"}, {"value": "no_own_outlet", "label": "No food outlet of its own"}]', 'practice', 25),
    ('has_pool_or_bathing', 'Does the property have a pool, a spa or a public bathing facility?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 26),
    ('officers_without_shares', 'Does the company have a director or a commissioner who holds no shares?', '[{"value": "none", "label": "No"}, {"value": "director", "label": "Yes, a director"}, {"value": "commissioner", "label": "Yes, a commissioner"}, {"value": "both", "label": "Yes, both a director and a commissioner"}]', 'company', 27),
    ('revision_needs_resolution', 'Does the revision amend the articles, change directors or commissioners, or record the RUPST?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 28),
    ('revision_concerns_villa_premises', 'Does the revision concern a villa premises of the company?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 29),
    ('director_absent', 'Is a director unable to sign in person?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 30)
) AS v(key, question, answers, fact_of, sort_order)
ON CONFLICT (key) DO NOTHING;

-- Conditions: one row per line (card row, question), keyed by practice_types.code, document_type and the
-- live sentence. Two lines on a row mean BOTH hold. 34 lines on 30 rows.
INSERT INTO service_card_document_conditions (document_id, key, answers)
SELECT d.id, v.key, v.answers::text[]
FROM (VALUES
    ('company_pt_pma', 'director_passport', 'only when the company has at least one director who holds no shares', 'officers_without_shares', '{director,both}'),
    ('company_pt_pma', 'commissioner_passport', 'only when the company has at least one commissioner who holds no shares', 'officers_without_shares', '{commissioner,both}'),
    ('company_revision', 'shareholders_resolution', 'only when the revision amends the articles of association, changes the directors or commissioners, or records the annual general meeting of shareholders (RUPST)', 'revision_needs_resolution', '{yes}'),
    ('company_revision', 'premises_location_map', 'only when the revision concerns a villa premises of the company', 'revision_concerns_villa_premises', '{yes}'),
    ('company_revision', 'premises_lease_agreement', 'only when the revision concerns a villa premises of the company', 'revision_concerns_villa_premises', '{yes}'),
    ('company_revision', 'premises_land_certificate', 'only when the revision concerns a villa premises of the company', 'revision_concerns_villa_premises', '{yes}'),
    ('company_revision', 'director_passport', 'only when the company has at least one director who holds no shares', 'officers_without_shares', '{director,both}'),
    ('company_revision', 'commissioner_passport', 'only when the company has at least one commissioner who holds no shares', 'officers_without_shares', '{commissioner,both}'),
    ('company_dissolving', 'notarial_power_of_attorney', 'only when a director of the company is absent and cannot sign in person (for example, abroad)', 'director_absent', '{yes}'),
    ('company_slhs', 'food_safety_training_certificate_handlers', 'only when the premises is not a drinking-water depot (a depot shows its own hygiene-sanitation training certificate instead)', 'drinking_water_depot', '{no}'),
    ('company_slhs', 'dam_hygiene_training_certificate', 'only when the premises is a drinking-water depot', 'drinking_water_depot', '{yes}'),
    ('company_slhs', 'sertifikat_standar', 'only when the business holds a Standard Certificate or a licence for its food activity', 'holds_standard_certificate', '{yes}'),
    ('company_slhs', 'depot_water_lab_results', 'only when the premises is a drinking-water depot', 'drinking_water_depot', '{yes}'),
    ('company_sls_villa', 'food_handler_health_briefing_letter', 'only when the property''s own food outlet is subject to the food hygiene and sanitation label (Label HSP)', 'outlet_tier', '{label_hsp_level}'),
    ('company_sls_villa', 'food_safety_training_certificate_handlers', 'only when the property runs its own food outlet subject to food-safety training at the level of the food-hygiene certificate (SLHS)', 'outlet_tier', '{slhs_level}'),
    ('company_sls_villa', 'pool_water_lab_results', 'only when the property has a swimming pool, a spa or a public bathing facility', 'has_pool_or_bathing', '{yes}'),
    ('company_sls_hotel', 'food_handler_health_briefing_letter', 'only when the property''s own food outlet is subject to the food hygiene and sanitation label (Label HSP)', 'outlet_tier', '{label_hsp_level}'),
    ('company_sls_hotel', 'food_safety_training_certificate_handlers', 'only when the property runs its own food outlet subject to food-safety training at the level of the food-hygiene certificate (SLHS)', 'outlet_tier', '{slhs_level}'),
    ('company_sls_hotel', 'pool_water_lab_results', 'only when the property has a swimming pool, a spa or a public bathing facility', 'has_pool_or_bathing', '{yes}'),
    ('company_alcohol_bc', 'nppbkc_certificate', 'only when renewing an existing alcohol permit', 'alcohol_filing', '{renewal}'),
    ('company_alcohol_bc', 'slhs_certificate', 'only when renewing an existing alcohol permit', 'alcohol_filing', '{renewal}'),
    ('company_alcohol_bc', 'building_permit_or_slf', 'only when renewing an existing alcohol permit', 'alcohol_filing', '{renewal}'),
    ('company_alcohol_bc', 'nppbkc_application_letter', 'only when the company does not already hold a valid NPPBKC for this premises', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'nppbkc_presentation_readiness_letter', 'only when the company does not already hold a valid NPPBKC for this premises', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'nitku_registration_proof', 'only when the company does not already hold a valid NPPBKC for this premises', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'nppbkc_sworn_statement', 'only when the company does not already hold a valid NPPBKC for this premises', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'nppbkc_location_inspection_request', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'nppbkc_location_inspection_request', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'inspection_report_recent', '{no}'),
    ('company_alcohol_bc', 'premises_site_plan', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'premises_site_plan', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'inspection_report_recent', '{no}'),
    ('company_alcohol_bc', 'premises_floor_plan', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'premises_floor_plan', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'inspection_report_recent', '{no}'),
    ('company_alcohol_bc', 'building_permit', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'nppbkc_status', '{needs_new_nppbkc}'),
    ('company_alcohol_bc', 'building_permit', 'only when applying for a new NPPBKC for these premises and no location-inspection report issued within the preceding 3 months is available', 'inspection_report_recent', '{no}')
) AS v(code, document_type, condition_text, key, answers)
JOIN practice_types pt ON pt.code = v.code
JOIN service_card_documents d ON d.practice_type_id = pt.id AND d.document_type = v.document_type
JOIN situation_questions sq ON sq.key = v.key
WHERE d.source <> 'request'
  AND d.condition_text = v.condition_text AND d.active
  AND sq.active
  AND v.answers::text[] <@ ARRAY(SELECT a.value ->> 'value' FROM jsonb_array_elements(sq.answers) AS a)
ON CONFLICT (document_id, key) DO NOTHING;

-- === ROLLBACK ===
-- By key, as 441 does: the records that use the 11 keys first (they reference the questions), then the answers
-- on those keys, then the 11 questions. No card row, slot or practice is touched.
DELETE FROM service_card_document_conditions WHERE key IN ('alcohol_filing', 'nppbkc_status', 'inspection_report_recent', 'drinking_water_depot', 'holds_standard_certificate', 'outlet_tier', 'has_pool_or_bathing', 'officers_without_shares', 'revision_needs_resolution', 'revision_concerns_villa_premises', 'director_absent');
DELETE FROM practice_situation WHERE key IN ('alcohol_filing', 'nppbkc_status', 'inspection_report_recent', 'drinking_water_depot', 'holds_standard_certificate', 'outlet_tier', 'has_pool_or_bathing', 'officers_without_shares', 'revision_needs_resolution', 'revision_concerns_villa_premises', 'director_absent');
DELETE FROM situation_questions WHERE key IN ('alcohol_filing', 'nppbkc_status', 'inspection_report_recent', 'drinking_water_depot', 'holds_standard_certificate', 'outlet_tier', 'has_pool_or_bathing', 'officers_without_shares', 'revision_needs_resolution', 'revision_concerns_villa_premises', 'director_absent');
