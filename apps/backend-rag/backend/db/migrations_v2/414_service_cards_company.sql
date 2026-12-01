-- depends: 396
-- 414: service cards, batch 4: the company block. 8 services that had no card get one, with
-- its reviewed document list, active: the set-up of a foreign-owned company, the two company
-- revisions, the dissolution, the food-hygiene certificate (SLHS), the accommodation health
-- certificate (SLS) for hotels and for villas, and the alcohol direct-seller permit of class B and C.
-- The list is the one reviewed on 2026-12-01
-- (sha256 b1983c912f80fbde478cde12e0643d093097333f510dff799ea2e4662ae54190), resolved by
-- practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- Data only: no table, column or constraint changes. A card that already exists for one of these
-- codes is left as it is, with its documents: the list is written only on the cards this migration
-- creates. A company service has no visa index, so the cards carry no visa_type_code. A card of
-- this batch seeds a new practice only where SERVICE_CARDS_SEEDING_CODES lists its code or is '*'.
-- The two revision cards ask no document of every client: every row of theirs is conditional.

-- Cards: one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_414'
FROM (VALUES
    ('company_pt_pma', 'company', NULL, 'new'),
    ('company_revision', 'company', NULL, 'new'),
    ('company_revision_akta', 'company', NULL, 'new'),
    ('company_dissolving', 'company', NULL, 'new'),
    ('company_slhs', 'company', NULL, 'new'),
    ('company_sls_hotel', 'company', NULL, 'new'),
    ('company_sls_villa', 'company', NULL, 'new'),
    ('company_alcohol_bc', 'company', NULL, 'new')
) AS v(code, block, visa_type_code, stage)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (practice_type_id) DO NOTHING;

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_414'
FROM (VALUES
    ('company_pt_pma', 'shareholder_passport', 'Passport of each shareholder', 'Your passport photo page, and the same for each other shareholder (a company has 2 or more). Please also tell us each shareholder''s percentage of shares, email address, phone number and address in Bali.', 'client', NULL, 'client_file', 'house', 1),
    ('company_revision', 'shareholders_resolution', 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'us', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', 'fresh', 'official', 1),
    ('company_revision', 'premises_location_map', 'Google Maps location of the premises', 'Only if your revision concerns a villa premises of your company: the Google Maps location of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'fresh', 'house', 2),
    ('company_revision', 'premises_lease_agreement', 'Lease agreement of the premises', 'Only if your revision concerns a villa premises of your company: the lease agreement of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'client_file', 'house', 3),
    ('company_revision', 'premises_land_certificate', 'Land certificate of the premises', 'Only if your revision concerns a villa premises of your company: the land certificate of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'client_file', 'house', 4),
    ('company_revision_akta', 'shareholders_resolution', 'Shareholders'' resolution approving the change', 'Only if your revision amends the articles of association, or records the annual general meeting of shareholders (RUPST): we prepare the shareholders'' resolution for the required signatures.', 'us', 'only when the revision amends the articles of association or records the annual general meeting of shareholders (RUPST)', 'fresh', 'official', 1),
    ('company_revision_akta', 'premises_location_map', 'Google Maps location of the premises', 'Only if your revision concerns a villa premises of your company: the Google Maps location of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'fresh', 'house', 2),
    ('company_revision_akta', 'premises_lease_agreement', 'Lease agreement of the premises', 'Only if your revision concerns a villa premises of your company: the lease agreement of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'client_file', 'house', 3),
    ('company_revision_akta', 'premises_land_certificate', 'Land certificate of the premises', 'Only if your revision concerns a villa premises of your company: the land certificate of that villa.', 'client', 'only when the revision concerns a villa premises of the company', 'client_file', 'house', 4),
    ('company_dissolving', 'shareholders_resolution', 'Shareholders'' resolution deciding dissolution', 'We prepare the shareholders'' resolution (RUPS, the general meeting of shareholders) deciding to dissolve the company, for the required signatures.', 'us', NULL, 'fresh', 'official', 1),
    ('company_slhs', 'food_safety_training_certificate_responsible', 'Food-safety training certificate of the person in charge', 'The food-safety training certificate of the owner or person in charge of the premises.', 'client', NULL, 'client_file', 'official', 1),
    ('company_slhs', 'food_safety_training_certificate_handlers', 'Food-safety training certificates of your food handlers', 'Only if your premises is not a drinking-water depot: the food-safety training certificates of your food handlers.', 'client', 'only when the premises is not a drinking-water depot (a depot shows its own hygiene-sanitation training certificate instead)', 'client_file', 'official', 2),
    ('company_slhs', 'dam_hygiene_training_certificate', 'Hygiene-sanitation training certificates of your depot operators', 'Only if your premises is a drinking-water depot: the hygiene-sanitation training certificates of your depot operators.', 'client', 'only when the premises is a drinking-water depot', 'client_file', 'official', 3),
    ('company_slhs', 'environmental_lab_test_results', 'Laboratory proof of the quality standard', 'Laboratory proof that your premises meets the quality standard, issued by a KAN-accredited laboratory (accredited by Indonesia''s national accreditation committee) or one appointed by the local government, no more than 1 month before you apply.', 'client', NULL, 'fresh', 'official', 4),
    ('company_slhs', 'ikl_inspection_form', 'Environmental health inspection form (IKL)', 'We prepare the environmental health inspection form (IKL) with you before the health office''s on-site inspection.', 'us', NULL, 'fresh', 'official', 5),
    ('company_sls_hotel', 'sls_application_form', 'Application form, Sertifikat Laik Sehat', 'We prepare the application form for the Sertifikat Laik Sehat (the health certificate for accommodation) for your property.', 'us', NULL, 'fresh', 'official', 1),
    ('company_sls_hotel', 'premises_site_plan', 'Site plan of the location of the accommodation', 'A site plan showing the location of your accommodation.', 'client', NULL, 'fresh', 'official', 2),
    ('company_sls_hotel', 'premises_floor_plan', 'Layout of the building', 'A layout (floor plan) of the building your accommodation occupies.', 'client', NULL, 'fresh', 'official', 3),
    ('company_sls_hotel', 'tourism_business_licence', 'Business licence in the tourism sector', 'Your company''s business licence (Perizinan Berusaha) in the tourism sector, issued by the Ministry of Tourism and Creative Economy.', 'client', NULL, 'client_file', 'official', 4),
    ('company_sls_hotel', 'environmental_lab_test_results', 'Lab results: water, food, air and food-handler swabs', 'Laboratory results showing your property meets the environmental health quality standard, for water, food, air, and rectal swabs of your food handlers, and swab tests of equipment.', 'client', NULL, 'fresh', 'official', 5),
    ('company_sls_hotel', 'food_safety_training_certificate_handlers', 'Food-safety training certificates, at least 50% of food handlers', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: food-safety training certificates for at least 50% of your food handlers.', 'client', 'only when the KBLI is 55110, 55194, 55120 or 55193', 'client_file', 'official', 6),
    ('company_sls_hotel', 'accommodation_cleaning_staff_training_certificate', 'Training certificate of your cleaning staff', 'Only if your business classification (KBLI) code is 55110, 55194, 55120 or 55193: a training certificate for your cleaning (housekeeping) staff.', 'client', 'only when the KBLI is 55110, 55194, 55120 or 55193', 'client_file', 'official', 7),
    ('company_sls_hotel', 'ikl_self_assessment_form', 'Environmental health self-assessment form (IKL)', 'We prepare the environmental health inspection (IKL) self-assessment form with you before the health office''s on-site inspection.', 'us', NULL, 'fresh', 'official', 8),
    ('company_sls_villa', 'sls_application_form', 'Application form, Sertifikat Laik Sehat', 'We prepare the application form for the Sertifikat Laik Sehat (the health certificate for accommodation) for your property.', 'us', NULL, 'fresh', 'official', 1),
    ('company_sls_villa', 'premises_site_plan', 'Site plan of the location of the accommodation', 'A site plan showing the location of your accommodation.', 'client', NULL, 'fresh', 'official', 2),
    ('company_sls_villa', 'premises_floor_plan', 'Layout of the building', 'A layout (floor plan) of the building your accommodation occupies.', 'client', NULL, 'fresh', 'official', 3),
    ('company_sls_villa', 'tourism_business_licence', 'Business licence in the tourism sector', 'Your company''s business licence (Perizinan Berusaha) in the tourism sector, issued by the Ministry of Tourism and Creative Economy.', 'client', NULL, 'client_file', 'official', 4),
    ('company_sls_villa', 'environmental_lab_test_results', 'Lab results: water, food, air and food-handler swabs', 'Laboratory results showing your property meets the environmental health quality standard, for water, food, air, and rectal swabs of your food handlers, and swab tests of equipment.', 'client', NULL, 'fresh', 'official', 5),
    ('company_sls_villa', 'food_handler_health_briefing_letter', 'Attendance letter, food-handler capacity session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your food handlers attended a food-handling capacity-building session.', 'client', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191', 'client_file', 'official', 6),
    ('company_sls_villa', 'accommodation_cleanliness_briefing_letter', 'Attendance letter, accommodation-cleanliness session', 'Only if your business classification (KBLI) code is 55130, 55192, 55900, 55199 or 55191: a letter showing your staff attended an accommodation-cleanliness briefing session.', 'client', 'only when the KBLI is 55130, 55192, 55900, 55199 or 55191', 'client_file', 'official', 7),
    ('company_sls_villa', 'ikl_self_assessment_form', 'Environmental health self-assessment form (IKL)', 'We prepare the environmental health inspection (IKL) self-assessment form with you before the health office''s on-site inspection.', 'us', NULL, 'fresh', 'official', 8),
    ('company_alcohol_bc', 'tourism_business_licence', 'Business licence in the tourism sector', 'Your company''s business licence (Perizinan Berusaha) in the tourism sector.', 'client', NULL, 'client_file', 'official', 1),
    ('company_alcohol_bc', 'alcohol_distributor_appointment_letter', 'Appointment letter from a Distributor or Sub-Distributor', 'A letter from a registered alcohol Distributor or Sub-Distributor, naming your company as its direct seller.', 'client', NULL, 'fresh', 'official', 2),
    ('company_alcohol_bc', 'skpl_technical_data_form', 'SKPL-B/C technical data form', 'We prepare the government''s technical-data form for your class (Golongan) B and C direct-seller certificate (SKPL, Surat Keterangan Penjual Langsung).', 'us', NULL, 'fresh', 'official', 3),
    ('company_alcohol_bc', 'nppbkc_certificate', 'Current NPPBKC certificate', 'Only if you are renewing an existing alcohol permit: a copy of your company''s current NPPBKC (the customs excise business registration number) certificate.', 'client', 'only when renewing an existing alcohol permit', 'client_file', 'official', 4),
    ('company_alcohol_bc', 'slhs_certificate', 'Food-hygiene certificate (SLHS) of the premises', 'Only if you are renewing an existing alcohol permit: the food-hygiene certificate (SLHS, Sertifikat Laik Higiene Sanitasi) of your premises.', 'client', 'only when renewing an existing alcohol permit', 'client_file', 'house', 5),
    ('company_alcohol_bc', 'building_permit_or_slf', 'Building permit (PBG or IMB) or proper-function certificate (SLF)', 'Only if you are renewing an existing alcohol permit: the building permit of your premises (PBG, or the older IMB) or its certificate of proper function (SLF, Sertifikat Laik Fungsi), whichever you hold.', 'client', 'only when renewing an existing alcohol permit', 'client_file', 'house', 6),
    ('company_alcohol_bc', 'nppbkc_application_letter', 'NPPBKC application letter', 'Only if your company does not already hold a valid NPPBKC for this premises (the customs excise business registration number): we prepare and file this application letter with the customs office (Bea Cukai) on your behalf.', 'us', 'only when the company does not already hold a valid NPPBKC for this premises', 'fresh', 'official', 7),
    ('company_alcohol_bc', 'nppbkc_presentation_readiness_letter', 'Letter of readiness to present the business process', 'Only if your company does not already hold a valid NPPBKC for this premises: we prepare the letter confirming the date your company is ready to present its business process to customs.', 'us', 'only when the company does not already hold a valid NPPBKC for this premises', 'fresh', 'official', 8),
    ('company_alcohol_bc', 'nppbkc_location_inspection_request', 'Request for the customs inspection of the location', 'Only if your company has no customs location inspection report for this premises issued within the 3 months before the application: we prepare the request asking the customs office to inspect your premises'' location, which gives the inspection report the NPPBKC application needs.', 'us', 'only when the company has no customs location inspection report for this premises issued within the 3 months before the application', 'fresh', 'official', 9),
    ('company_alcohol_bc', 'premises_site_plan', 'Plan of the area around the premises (for NPPBKC)', 'Only if your company has no customs location inspection report for this premises issued within the 3 months before the application: a plan of the area around your premises, which the customs office checks against your building permit (PBG or IMB).', 'client', 'only when the company has no customs location inspection report for this premises issued within the 3 months before the application', 'fresh', 'official', 10),
    ('company_alcohol_bc', 'premises_floor_plan', 'Internal floor plan of the premises (for NPPBKC)', 'Only if your company has no customs location inspection report for this premises issued within the 3 months before the application: the internal floor plan of your premises showing its designated use.', 'client', 'only when the company has no customs location inspection report for this premises issued within the 3 months before the application', 'fresh', 'official', 11),
    ('company_alcohol_bc', 'building_permit', 'Building permit of the premises (PBG or IMB)', 'Only if your company has no customs location inspection report for this premises issued within the 3 months before the application: the building permit of your premises (PBG, or the older IMB), which the customs office checks your plan against.', 'client', 'only when the company has no customs location inspection report for this premises issued within the 3 months before the application', 'client_file', 'official', 12),
    ('company_alcohol_bc', 'nitku_registration_proof', 'NITKU number and address', 'Only if your company does not already hold a valid NPPBKC for this premises: your company''s NITKU (the tax identity number of a business location) and its registered address.', 'client', 'only when the company does not already hold a valid NPPBKC for this premises', 'client_file', 'official', 13),
    ('company_alcohol_bc', 'nppbkc_sworn_statement', 'Stamped statement for the NPPBKC application', 'Only if your company does not already hold a valid NPPBKC for this premises: we prepare a stamped statement for you to sign confirming you do not object to revocation if the premises name duplicates an existing holder''s and that you take full responsibility for all activities at the location.', 'us', 'only when the company does not already hold a valid NPPBKC for this premises', 'fresh', 'official', 14)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_414'
ON CONFLICT (practice_type_id, document_type) DO NOTHING;

-- === ROLLBACK ===
-- A card of this batch is one that holds a row of the list (the document-request loop rewrites
-- updated_by, so the card itself does not say who created it). Such a card goes with its list; where
-- a reviewer added a row through the loop, the card stays, inactive, with that row only. A card that
-- existed before this migration holds no row of the list and is not touched.
UPDATE service_cards sc
SET active = false, updated_at = now()
FROM practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'company_pt_pma',
    'company_revision',
    'company_revision_akta',
    'company_dissolving',
    'company_slhs',
    'company_sls_hotel',
    'company_sls_villa',
    'company_alcohol_bc'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_414'
  );

DELETE FROM service_cards sc
USING practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'company_pt_pma',
    'company_revision',
    'company_revision_akta',
    'company_dissolving',
    'company_slhs',
    'company_sls_hotel',
    'company_sls_villa',
    'company_alcohol_bc'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_414'
  )
  AND NOT EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by IS DISTINCT FROM 'migration_414'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_414'
  AND pt.code IN (
    'company_pt_pma',
    'company_revision',
    'company_revision_akta',
    'company_dissolving',
    'company_slhs',
    'company_sls_hotel',
    'company_sls_villa',
    'company_alcohol_bc'
  );
