-- depends: 396
-- 411: service cards, batch 3 (spec BLOCK-1-VISA sections 3 and 4). 7 services of the visa block that
-- had no card get one, with its reviewed document list, active: the internship visit visa (60 and
-- 180 days), the music and arts visit visa, and the four Indonesian passports (ordinary and
-- electronic, 5 and 10 years). The list is the one reviewed on 2026-12-01
-- (sha256 8541cb55db7176dc55c6a525e0c586a997a3722e0d1600374a6c91ffff0f31eb), resolved by
-- practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- Data only: no table, column or constraint changes. A card that already exists for one of these
-- codes is left as it is, with its documents: the list is written only on the cards this migration
-- creates. These services span two visa indexes or none, so the cards carry no visa_type_code. A
-- card of this batch seeds a new practice only where SERVICE_CARDS_SEEDING_CODES lists its code or
-- is '*'; the two 5-year passport cards ask no document of every applicant, so such a practice
-- starts with no slot and takes the rows of its case from the card.

-- Cards: one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_411'
FROM (VALUES
    ('visa_c22_internship_60d', 'visa', NULL, 'new'),
    ('visa_c22_internship_180d', 'visa', NULL, 'new'),
    ('visa_c7_music_art', 'visa', NULL, 'new'),
    ('other_passport_5yr', 'visa', NULL, 'new'),
    ('other_passport_10yr', 'visa', NULL, 'new'),
    ('other_epassport_5yr', 'visa', NULL, 'new'),
    ('other_epassport_10yr', 'visa', NULL, 'new')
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
    ('visa_c22_internship_60d', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12.', 'client', NULL, 'client_file', 'official', 3),
    ('visa_c22_internship_60d', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 4),
    ('visa_c22_internship_60d', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'client_file', 'official', 5),
    ('visa_c22_internship_60d', 'internship_agreement', 'Internship agreement or statement from the host or organiser', 'The internship agreement, or a statement from the Indonesian government body or private institution that hosts or organises your internship.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('visa_c22_internship_60d', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 7),
    ('visa_c22_internship_60d', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed for transport crew.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew)', 'fresh', 'official', 8),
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
    ('visa_c22_internship_180d', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12.', 'client', NULL, 'client_file', 'official', 3),
    ('visa_c22_internship_180d', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 4),
    ('visa_c22_internship_180d', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'client_file', 'official', 5),
    ('visa_c22_internship_180d', 'internship_agreement', 'Internship agreement or statement from the host or organiser', 'The internship agreement, or a statement from the Indonesian government body or private institution that hosts or organises your internship.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('visa_c22_internship_180d', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 7),
    ('visa_c22_internship_180d', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed for transport crew.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew)', 'fresh', 'official', 8),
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
    ('visa_c7_music_art', 'passport', 'Passport bio page, valid 6+ months', 'Your passport photo page. A national passport must be valid for at least 6 more months; a temporary or emergency passport, or another travel document, for at least 12.', 'client', NULL, 'client_file', 'official', 2),
    ('visa_c7_music_art', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application).', 'client', NULL, 'fresh', 'official', 3),
    ('visa_c7_music_art', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'client_file', 'official', 4),
    ('visa_c7_music_art', 'invitation_letter', 'Invitation letter from the event organiser', 'Only if you take part in an arts-and-culture activity in general (not as a music performer or support crew): an invitation from the organiser of the activity.', 'sponsor', 'only when the applicant takes part in a general arts-and-culture activity, not as a music performer or support crew', 'fresh', 'official', 5),
    ('visa_c7_music_art', 'impresario_letter', 'Visa application letter from the impresario', 'Only if you are a music performer or support crew: the visa application letter from the impresario (the agency that organises the performance); for a performer it also carries the guarantee.', 'sponsor', 'only when the applicant is a music performer or support crew', 'fresh', 'official', 6),
    ('visa_c7_music_art', 'performance_contract', 'Cooperation contract with the event organiser', 'Only if you are a music performer or support crew: the cooperation contract between the performer and the organiser of the event.', 'client', 'only when the applicant is a music performer or support crew', 'fresh', 'official', 7),
    ('visa_c7_music_art', 'reentry_permit', 'Re-entry permit (stateless / non-national document)', 'Only if you are stateless or applying with a travel document that is not a national passport (including a temporary or emergency passport): permission to return to the country where you apply.', 'client', 'only when the applicant is stateless or holds a non-national travel document', 'fresh', 'official', 8),
    ('visa_c7_music_art', 'return_ticket', 'Return or onward ticket', 'Only if you are stateless or applying with a travel document that is not a national passport: your ticket out of Indonesia. Not needed for transport crew.', 'client', 'only when the applicant is stateless or holds a non-national travel document (not for transport crew)', 'fresh', 'official', 9),
    ('visa_c7_music_art', 'bali_address', 'Address where you will stay in Bali', 'The address where you will stay in Bali.', 'client', NULL, 'fresh', 'house', 10),
    ('other_passport_5yr', 'id_card', 'Indonesian electronic ID card (e-KTP), still valid', 'Only if the applicant is 17 or older: the applicant''s valid Indonesian electronic ID card (e-KTP), or the proof that it has been recorded.', 'client', 'only when the applicant is 17 or older', 'client_file', 'official', 1),
    ('other_passport_5yr', 'family_card', 'Family register (Kartu Keluarga)', 'Only if this is a new passport, not the replacement of an old one: the applicant''s family register (Kartu Keluarga).', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 2),
    ('other_passport_5yr', 'civil_record', 'Birth certificate, school diploma or marriage certificate', 'Only if this is a new passport and the applicant is 17 or older: one of the applicant''s birth certificate, school diploma (primary, junior or senior high school), marriage certificate or marriage book.', 'client', 'only when the application is for a new passport and the applicant is 17 or older', 'client_file', 'official', 3),
    ('other_passport_5yr', 'naturalisation_decree', 'Indonesian naturalisation decree', 'Only if the applicant became an Indonesian citizen by naturalisation: the naturalisation decree (Surat Pewarganegaraan Indonesia).', 'client', 'only when the applicant became an Indonesian citizen by naturalisation', 'client_file', 'official', 4),
    ('other_passport_5yr', 'name_change_decree', 'Name-change decree', 'Only if the applicant has changed their name: the decree that fixes the name change.', 'client', 'only when the applicant has changed their name', 'client_file', 'official', 5),
    ('other_passport_5yr', 'birth_certificate', 'Child''s birth certificate', 'Only if this is a new passport for a child under 17: the child''s birth certificate.', 'client', 'only when the application is for a new passport of a child under 17', 'client_file', 'official', 6),
    ('other_passport_5yr', 'parent_id_cards', 'Parents'' Indonesian ID cards (e-KTP)', 'Only if this is a new passport for a child under 17: the Indonesian electronic ID cards (e-KTP) of both parents, who must have the same registered address. For a child with dual nationality, the e-KTP of the Indonesian father or mother.', 'client', 'only when the application is for a new passport of a child under 17', 'client_file', 'official', 7),
    ('other_passport_5yr', 'parent_passport', 'Parents'' passports', 'Only if this is a new passport for a child under 17 and a parent holds a passport: that parent''s passport.', 'client', 'only when the application is for a new passport of a child under 17 and a parent holds a passport', 'client_file', 'official', 8),
    ('other_passport_5yr', 'passport', 'Old passport (expired or damaged), with copies', 'Only if the application replaces a passport that has expired or is damaged: the old passport, with a photocopy of its identity page and of its last page. For a damaged passport the copy is on an uncut A4 sheet.', 'client', 'only when the application replaces an expired or damaged passport', 'client_file', 'official', 9),
    ('other_passport_5yr', 'loss_police_report', 'Police loss report', 'Only if the passport is lost: the loss report from the local police.', 'client', 'only when the application replaces a lost passport', 'fresh', 'official', 10),
    ('other_passport_5yr', 'lost_passport_copy', 'Copy of the lost passport''s identity page', 'Only if the passport is lost: a photocopy of the identity page of the lost passport, on an uncut A4 sheet.', 'client', 'only when the application replaces a lost passport', 'client_file', 'official', 11),
    ('other_passport_5yr', 'employment_letter', 'Employer''s letter (lost or damaged passport)', 'Only if the passport is lost or damaged: a letter from the applicant''s employer confirming the employment (surat keterangan kerja).', 'client', 'only when the application replaces a lost or damaged passport', 'fresh', 'official', 12),
    ('other_passport_10yr', 'id_card', 'Indonesian electronic ID card (e-KTP), still valid', 'The applicant''s valid Indonesian electronic ID card (e-KTP), or the proof that it has been recorded. A 10-year passport is issued only to an Indonesian citizen who is 17 or older, or married.', 'client', NULL, 'client_file', 'official', 1),
    ('other_passport_10yr', 'family_card', 'Family register (Kartu Keluarga)', 'Only if this is a new passport, not the replacement of an old one: the applicant''s family register (Kartu Keluarga).', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 2),
    ('other_passport_10yr', 'civil_record', 'Birth certificate, school diploma or marriage certificate', 'Only if this is a new passport, not the replacement of an old one: one of the applicant''s birth certificate, school diploma (primary, junior or senior high school), marriage certificate or marriage book.', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 3),
    ('other_passport_10yr', 'naturalisation_decree', 'Indonesian naturalisation decree', 'Only if the applicant became an Indonesian citizen by naturalisation: the naturalisation decree (Surat Pewarganegaraan Indonesia).', 'client', 'only when the applicant became an Indonesian citizen by naturalisation', 'client_file', 'official', 4),
    ('other_passport_10yr', 'name_change_decree', 'Name-change decree', 'Only if the applicant has changed their name: the decree that fixes the name change.', 'client', 'only when the applicant has changed their name', 'client_file', 'official', 5),
    ('other_passport_10yr', 'passport', 'Old passport (expired or damaged), with copies', 'Only if the application replaces a passport that has expired or is damaged: the old passport, with a photocopy of its identity page and of its last page. For a damaged passport the copy is on an uncut A4 sheet.', 'client', 'only when the application replaces an expired or damaged passport', 'client_file', 'official', 6),
    ('other_passport_10yr', 'loss_police_report', 'Police loss report', 'Only if the passport is lost: the loss report from the local police.', 'client', 'only when the application replaces a lost passport', 'fresh', 'official', 7),
    ('other_passport_10yr', 'lost_passport_copy', 'Copy of the lost passport''s identity page', 'Only if the passport is lost: a photocopy of the identity page of the lost passport, on an uncut A4 sheet.', 'client', 'only when the application replaces a lost passport', 'client_file', 'official', 8),
    ('other_passport_10yr', 'employment_letter', 'Employer''s letter (lost or damaged passport)', 'Only if the passport is lost or damaged: a letter from the applicant''s employer confirming the employment (surat keterangan kerja).', 'client', 'only when the application replaces a lost or damaged passport', 'fresh', 'official', 9),
    ('other_epassport_5yr', 'id_card', 'Indonesian electronic ID card (e-KTP), still valid', 'Only if the applicant is 17 or older: the applicant''s valid Indonesian electronic ID card (e-KTP), or the proof that it has been recorded.', 'client', 'only when the applicant is 17 or older', 'client_file', 'official', 1),
    ('other_epassport_5yr', 'family_card', 'Family register (Kartu Keluarga)', 'Only if this is a new passport, not the replacement of an old one: the applicant''s family register (Kartu Keluarga).', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 2),
    ('other_epassport_5yr', 'civil_record', 'Birth certificate, school diploma or marriage certificate', 'Only if this is a new passport and the applicant is 17 or older: one of the applicant''s birth certificate, school diploma (primary, junior or senior high school), marriage certificate or marriage book.', 'client', 'only when the application is for a new passport and the applicant is 17 or older', 'client_file', 'official', 3),
    ('other_epassport_5yr', 'naturalisation_decree', 'Indonesian naturalisation decree', 'Only if the applicant became an Indonesian citizen by naturalisation: the naturalisation decree (Surat Pewarganegaraan Indonesia).', 'client', 'only when the applicant became an Indonesian citizen by naturalisation', 'client_file', 'official', 4),
    ('other_epassport_5yr', 'name_change_decree', 'Name-change decree', 'Only if the applicant has changed their name: the decree that fixes the name change.', 'client', 'only when the applicant has changed their name', 'client_file', 'official', 5),
    ('other_epassport_5yr', 'birth_certificate', 'Child''s birth certificate', 'Only if this is a new passport for a child under 17: the child''s birth certificate.', 'client', 'only when the application is for a new passport of a child under 17', 'client_file', 'official', 6),
    ('other_epassport_5yr', 'parent_id_cards', 'Parents'' Indonesian ID cards (e-KTP)', 'Only if this is a new passport for a child under 17: the Indonesian electronic ID cards (e-KTP) of both parents, who must have the same registered address. For a child with dual nationality, the e-KTP of the Indonesian father or mother.', 'client', 'only when the application is for a new passport of a child under 17', 'client_file', 'official', 7),
    ('other_epassport_5yr', 'parent_passport', 'Parents'' passports', 'Only if this is a new passport for a child under 17 and a parent holds a passport: that parent''s passport.', 'client', 'only when the application is for a new passport of a child under 17 and a parent holds a passport', 'client_file', 'official', 8),
    ('other_epassport_5yr', 'passport', 'Old passport (expired or damaged), with copies', 'Only if the application replaces a passport that has expired or is damaged: the old passport, with a photocopy of its identity page and of its last page. For a damaged passport the copy is on an uncut A4 sheet.', 'client', 'only when the application replaces an expired or damaged passport', 'client_file', 'official', 9),
    ('other_epassport_5yr', 'loss_police_report', 'Police loss report', 'Only if the passport is lost: the loss report from the local police.', 'client', 'only when the application replaces a lost passport', 'fresh', 'official', 10),
    ('other_epassport_5yr', 'lost_passport_copy', 'Copy of the lost passport''s identity page', 'Only if the passport is lost: a photocopy of the identity page of the lost passport, on an uncut A4 sheet.', 'client', 'only when the application replaces a lost passport', 'client_file', 'official', 11),
    ('other_epassport_5yr', 'employment_letter', 'Employer''s letter (lost or damaged passport)', 'Only if the passport is lost or damaged: a letter from the applicant''s employer confirming the employment (surat keterangan kerja).', 'client', 'only when the application replaces a lost or damaged passport', 'fresh', 'official', 12),
    ('other_epassport_10yr', 'id_card', 'Indonesian electronic ID card (e-KTP), still valid', 'The applicant''s valid Indonesian electronic ID card (e-KTP), or the proof that it has been recorded. A 10-year passport is issued only to an Indonesian citizen who is 17 or older, or married.', 'client', NULL, 'client_file', 'official', 1),
    ('other_epassport_10yr', 'family_card', 'Family register (Kartu Keluarga)', 'Only if this is a new passport, not the replacement of an old one: the applicant''s family register (Kartu Keluarga).', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 2),
    ('other_epassport_10yr', 'civil_record', 'Birth certificate, school diploma or marriage certificate', 'Only if this is a new passport, not the replacement of an old one: one of the applicant''s birth certificate, school diploma (primary, junior or senior high school), marriage certificate or marriage book.', 'client', 'only when the application is for a new passport, not the replacement of an old one', 'client_file', 'official', 3),
    ('other_epassport_10yr', 'naturalisation_decree', 'Indonesian naturalisation decree', 'Only if the applicant became an Indonesian citizen by naturalisation: the naturalisation decree (Surat Pewarganegaraan Indonesia).', 'client', 'only when the applicant became an Indonesian citizen by naturalisation', 'client_file', 'official', 4),
    ('other_epassport_10yr', 'name_change_decree', 'Name-change decree', 'Only if the applicant has changed their name: the decree that fixes the name change.', 'client', 'only when the applicant has changed their name', 'client_file', 'official', 5),
    ('other_epassport_10yr', 'passport', 'Old passport (expired or damaged), with copies', 'Only if the application replaces a passport that has expired or is damaged: the old passport, with a photocopy of its identity page and of its last page. For a damaged passport the copy is on an uncut A4 sheet.', 'client', 'only when the application replaces an expired or damaged passport', 'client_file', 'official', 6),
    ('other_epassport_10yr', 'loss_police_report', 'Police loss report', 'Only if the passport is lost: the loss report from the local police.', 'client', 'only when the application replaces a lost passport', 'fresh', 'official', 7),
    ('other_epassport_10yr', 'lost_passport_copy', 'Copy of the lost passport''s identity page', 'Only if the passport is lost: a photocopy of the identity page of the lost passport, on an uncut A4 sheet.', 'client', 'only when the application replaces a lost passport', 'client_file', 'official', 8),
    ('other_epassport_10yr', 'employment_letter', 'Employer''s letter (lost or damaged passport)', 'Only if the passport is lost or damaged: a letter from the applicant''s employer confirming the employment (surat keterangan kerja).', 'client', 'only when the application replaces a lost or damaged passport', 'fresh', 'official', 9)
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
    'visa_c7_music_art',
    'other_passport_5yr',
    'other_passport_10yr',
    'other_epassport_5yr',
    'other_epassport_10yr'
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
    'visa_c7_music_art',
    'other_passport_5yr',
    'other_passport_10yr',
    'other_epassport_5yr',
    'other_epassport_10yr'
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
    'visa_c7_music_art',
    'other_passport_5yr',
    'other_passport_10yr',
    'other_epassport_5yr',
    'other_epassport_10yr'
  );
