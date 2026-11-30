-- depends: 396
-- 411: service cards, batch 3 (spec BLOCK-1-VISA sections 3 and 4). 3 services of the visa block that
-- had no card get one, with its reviewed document list, active: the internship visit visa (60 and
-- 180 days) and the music and arts visit visa. The list is the one reviewed on 2026-12-01
-- (sha256 fa839a5408cd3cd86039c8871b309926121b9239d739e4302b9a1afe0890f488), resolved by
-- practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- Data only: no table, column or constraint changes. A card that already exists for one of these
-- codes is left as it is, with its documents: the list is written only on the cards this migration
-- creates. Each of these services spans two visa indexes, so the cards carry no visa_type_code. A
-- card of this batch seeds a new practice only where SERVICE_CARDS_SEEDING_CODES lists its code or
-- is '*'.

-- Cards: one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_411'
FROM (VALUES
    ('visa_c22_internship_60d', 'visa', NULL, 'new'),
    ('visa_c22_internship_180d', 'visa', NULL, 'new'),
    ('visa_c7_music_art', 'visa', NULL, 'new')
) AS v(code, block, visa_type_code, stage)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (practice_type_id) DO NOTHING;

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_411'
FROM (VALUES
    ('visa_c22_internship_60d', 'application_letter', 'Visa application letter', 'The letter that applies for the visa. We prepare it.', 'us', NULL, 'fresh', 'official', 1),
    ('visa_c22_internship_60d', 'sponsor_letter', 'Sponsor''s statement letter', 'A letter from your sponsor (the person or organisation guaranteeing your visa application) in Indonesia, confirming that they support your visit.', 'sponsor', NULL, 'fresh', 'official', 2),
    ('visa_c22_internship_60d', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12 months.', 'client', NULL, 'client_file', 'official', 3),
    ('visa_c22_internship_60d', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 4),
    ('visa_c22_internship_60d', 'photo', 'Colour photo', 'A colour photo taken within the last year.', 'client', NULL, 'client_file', 'official', 5),
    ('visa_c22_internship_60d', 'internship_agreement', 'Internship agreement or statement from the host or organiser', 'The internship agreement, or a statement from the Indonesian government body or private institution that hosts or organises your internship.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('visa_c22_internship_60d', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 7),
    ('visa_c22_internship_60d', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed if you are transport crew stopping over to join your vessel, aircraft or other transport and continuing to another country.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew stopping over to join their vessel, aircraft or other transport and continuing to another country)', 'fresh', 'official', 8),
    ('visa_c22_internship_60d', 'bali_address', 'Address where you will stay in Bali', 'The address where you will stay in Bali.', 'client', NULL, 'fresh', 'house', 9),
    ('visa_c22_internship_60d', 'company_deed', 'Company notarial deed, with amendments', 'Only if a company hosts and sponsors the intern: the notarial deed of the sponsoring company, with any amendments.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 10),
    ('visa_c22_internship_60d', 'establishment_decree', 'Law-ministry decree of the company (SK Kemenkum)', 'Only if a company hosts and sponsors the intern: the law ministry decree (SK Kemenkum) that approved the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 11),
    ('visa_c22_internship_60d', 'company_npwp', 'Company NPWP', 'Only if a company hosts and sponsors the intern: the tax number card (NPWP) of the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 12),
    ('visa_c22_internship_60d', 'company_nib', 'Company NIB', 'Only if a company hosts and sponsors the intern: the business identification number certificate (NIB) of the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 13),
    ('visa_c22_internship_60d', 'company_profile', 'Company profile', 'Only if a company hosts and sponsors the intern: the company''s profile.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 14),
    ('visa_c22_internship_60d', 'director_passport', 'Passport or ID card of the company''s director', 'Only if a company hosts and sponsors the intern: the passport photo page of the company''s director, or the director''s Indonesian identity card (KTP).', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 15),
    ('visa_c22_internship_60d', 'director_photo', 'Photo of the company''s director', 'Only if a company hosts and sponsors the intern: a recent photo of the company''s director.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 16),
    ('visa_c22_internship_60d', 'company_letterhead', 'Company letterhead with stamp and director''s signature', 'Only if a company hosts and sponsors the intern: a sheet of the company''s letterhead, with the company stamp and the director''s signature.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 17),
    ('visa_c22_internship_180d', 'application_letter', 'Visa application letter', 'The letter that applies for the visa. We prepare it.', 'us', NULL, 'fresh', 'official', 1),
    ('visa_c22_internship_180d', 'sponsor_letter', 'Sponsor''s statement letter', 'A letter from your sponsor (the person or organisation guaranteeing your visa application) in Indonesia, confirming that they support your visit.', 'sponsor', NULL, 'fresh', 'official', 2),
    ('visa_c22_internship_180d', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12 months.', 'client', NULL, 'client_file', 'official', 3),
    ('visa_c22_internship_180d', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 4),
    ('visa_c22_internship_180d', 'photo', 'Colour photo', 'A colour photo taken within the last year.', 'client', NULL, 'client_file', 'official', 5),
    ('visa_c22_internship_180d', 'internship_agreement', 'Internship agreement or statement from the host or organiser', 'The internship agreement, or a statement from the Indonesian government body or private institution that hosts or organises your internship.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('visa_c22_internship_180d', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 7),
    ('visa_c22_internship_180d', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed if you are transport crew stopping over to join your vessel, aircraft or other transport and continuing to another country.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew stopping over to join their vessel, aircraft or other transport and continuing to another country)', 'fresh', 'official', 8),
    ('visa_c22_internship_180d', 'bali_address', 'Address where you will stay in Bali', 'The address where you will stay in Bali.', 'client', NULL, 'fresh', 'house', 9),
    ('visa_c22_internship_180d', 'company_deed', 'Company notarial deed, with amendments', 'Only if a company hosts and sponsors the intern: the notarial deed of the sponsoring company, with any amendments.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 10),
    ('visa_c22_internship_180d', 'establishment_decree', 'Law-ministry decree of the company (SK Kemenkum)', 'Only if a company hosts and sponsors the intern: the law ministry decree (SK Kemenkum) that approved the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 11),
    ('visa_c22_internship_180d', 'company_npwp', 'Company NPWP', 'Only if a company hosts and sponsors the intern: the tax number card (NPWP) of the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 12),
    ('visa_c22_internship_180d', 'company_nib', 'Company NIB', 'Only if a company hosts and sponsors the intern: the business identification number certificate (NIB) of the sponsoring company.', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 13),
    ('visa_c22_internship_180d', 'company_profile', 'Company profile', 'Only if a company hosts and sponsors the intern: the company''s profile.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 14),
    ('visa_c22_internship_180d', 'director_passport', 'Passport or ID card of the company''s director', 'Only if a company hosts and sponsors the intern: the passport photo page of the company''s director, or the director''s Indonesian identity card (KTP).', 'sponsor', 'only when the intern''s host company is the sponsor', 'client_file', 'house', 15),
    ('visa_c22_internship_180d', 'director_photo', 'Photo of the company''s director', 'Only if a company hosts and sponsors the intern: a recent photo of the company''s director.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 16),
    ('visa_c22_internship_180d', 'company_letterhead', 'Company letterhead with stamp and director''s signature', 'Only if a company hosts and sponsors the intern: a sheet of the company''s letterhead, with the company stamp and the director''s signature.', 'sponsor', 'only when the intern''s host company is the sponsor', 'fresh', 'house', 17),
    ('visa_c7_music_art', 'sponsor_letter', 'Sponsor''s statement letter', 'A statement from the organiser of the event (the person or organisation guaranteeing your visa application), confirming that they guarantee you.', 'sponsor', NULL, 'fresh', 'official', 1),
    ('visa_c7_music_art', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12 months.', 'client', NULL, 'client_file', 'official', 2),
    ('visa_c7_music_art', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 3),
    ('visa_c7_music_art', 'photo', 'Colour photo', 'A colour photo taken within the last year.', 'client', NULL, 'client_file', 'official', 4),
    ('visa_c7_music_art', 'invitation_letter', 'Invitation letter from the event organiser', 'Only if you take part in an arts-and-culture activity in general (not as a music performer or support crew): an invitation from the organiser of the activity.', 'sponsor', 'only when the applicant takes part in a general arts-and-culture activity, not as a music performer or support crew', 'fresh', 'official', 5),
    ('visa_c7_music_art', 'impresario_letter', 'Impresario''s visa application letter; guarantee letter for a performer', 'Only if you are a music performer or support crew: the visa application letter from the impresario (the agency that organises the performance). If you are a performer, also the impresario''s guarantee letter.', 'sponsor', 'only when the applicant is a music performer or support crew', 'fresh', 'official', 6),
    ('visa_c7_music_art', 'performance_contract', 'Cooperation contract with the event organiser', 'Only if you are a music performer or support crew: the cooperation contract between the performer and the organiser of the event.', 'client', 'only when the applicant is a music performer or support crew', 'fresh', 'official', 7),
    ('visa_c7_music_art', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 8),
    ('visa_c7_music_art', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed if you are transport crew stopping over to join your vessel, aircraft or other transport and continuing to another country.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew stopping over to join their vessel, aircraft or other transport and continuing to another country)', 'fresh', 'official', 9),
    ('visa_c7_music_art', 'bali_address', 'Address where you will stay in Bali', 'The address where you will stay in Bali.', 'client', NULL, 'fresh', 'house', 10)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_411'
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
    'visa_c22_internship_60d',
    'visa_c22_internship_180d',
    'visa_c7_music_art'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_411'
  );

DELETE FROM service_cards sc
USING practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'visa_c22_internship_60d',
    'visa_c22_internship_180d',
    'visa_c7_music_art'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_411'
  )
  AND NOT EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by IS DISTINCT FROM 'migration_411'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_411'
  AND pt.code IN (
    'visa_c22_internship_60d',
    'visa_c22_internship_180d',
    'visa_c7_music_art'
  );
