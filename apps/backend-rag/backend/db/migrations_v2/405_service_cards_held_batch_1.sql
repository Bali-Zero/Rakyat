-- depends: 396
-- 405: service cards, batch 1 of the held cards (spec BLOCK-1-VISA sections 3 and 4). 18 of the 44
-- cards that migration 396 seeded inactive get their reviewed document list and become active: the
-- spouse, dependent, retirement and freelance permits applied for from abroad, the bridging permit
-- and the companion services (exit permits, changes of passport and of address, the manpower
-- approvals and their cancellation, the birth reports). The list is the one reviewed on 2026-11-30
-- (sha256 e2e74ac621c26b4ef9610b83b6fdace7fe60c5f4a8d531c5114eb5c8fd75873f), resolved by
-- practice_types.code only: a code that is absent from a database changes nothing and does not fail.
-- Data only: no table, column or constraint changes. The cards are updated first, so the row locks
-- are taken in the order of the document-request loop (the card, then its documents). For these
-- cards the 35 rows of the 396 seed are replaced by 191; a row a reviewer added through the
-- document-request loop (source = 'request') is kept, and where it holds a key of the new list the
-- reviewer's row stays. visa_type_code is not touched. A card of this batch seeds a new practice
-- only where SERVICE_CARDS_SEEDING_CODES lists its code or is '*'.

UPDATE service_cards sc
SET active = true, updated_by = 'migration_405', updated_at = now()
FROM practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'kitas_spouse_1yr_offshore',
    'kitas_spouse_2yr_offshore',
    'kitas_dependent_1yr_offshore',
    'kitas_dependent_2yr_offshore',
    'kitas_freelance_offshore',
    'kitas_retirement_offshore',
    'other_epo',
    'other_erp',
    'other_mutation_passport',
    'other_mutation_address',
    'other_cancel_rptka',
    'other_cancel_wajib_lapor',
    'visa_bridging',
    'other_lapor_lahir_under',
    'other_lapor_lahir_up',
    'other_mutation_address_2_kanim',
    'other_imta_rptka_only_12mo',
    'other_imta_rptka_only_6mo_or_less'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.source <> 'request'
  AND pt.code IN (
    'kitas_spouse_1yr_offshore',
    'kitas_spouse_2yr_offshore',
    'kitas_dependent_1yr_offshore',
    'kitas_dependent_2yr_offshore',
    'kitas_freelance_offshore',
    'kitas_retirement_offshore',
    'other_epo',
    'other_erp',
    'other_mutation_passport',
    'other_mutation_address',
    'other_cancel_rptka',
    'other_cancel_wajib_lapor',
    'visa_bridging',
    'other_lapor_lahir_under',
    'other_lapor_lahir_up',
    'other_mutation_address_2_kanim',
    'other_imta_rptka_only_12mo',
    'other_imta_rptka_only_6mo_or_less'
  );

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_405'
FROM (VALUES
    ('kitas_spouse_1yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_spouse_1yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_spouse_1yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_spouse_1yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_spouse_1yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_spouse_1yr_offshore', 'marriage_certificate', 'Marriage certificate or marriage book', 'Your marriage certificate (the Indonesian marriage book if you married in Indonesia).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_spouse_1yr_offshore', 'application_letter', 'Application letter from the Indonesian spouse', 'Only if your spouse is an Indonesian citizen: a letter from your Indonesian spouse asking for your visa. We prepare it for signature.', 'sponsor', 'only when the applicant''s spouse is an Indonesian citizen', 'fresh', 'official', 7),
    ('kitas_spouse_1yr_offshore', 'family_member_permit', 'Valid stay permit (ITAS or ITAP) of the foreign spouse you follow', 'Only if your spouse is a foreigner with a stay permit: a copy of your spouse''s valid stay permit (ITAS is the limited stay permit, ITAP the permanent one). If your spouse has no permit yet, your spouse''s limited stay visa can be given instead.', 'sponsor', 'only when the applicant''s spouse is a foreigner holding a stay permit (ITAS or ITAP) or, where the permit is not issued yet, a limited stay visa', 'client_file', 'official', 8),
    ('kitas_spouse_1yr_offshore', 'marriage_registration_proof', 'Proof the marriage was reported or registered (marriage abroad)', 'Only if you married outside Indonesia: proof that the marriage was reported to an Indonesian embassy or consulate or registered with the civil registry, together with the marriage certificate translated into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', 'client', 'only when the marriage took place outside Indonesia', 'client_file', 'official', 9),
    ('kitas_spouse_2yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_spouse_2yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_spouse_2yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_spouse_2yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_spouse_2yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_spouse_2yr_offshore', 'marriage_certificate', 'Marriage certificate or marriage book', 'Your marriage certificate (the Indonesian marriage book if you married in Indonesia).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_spouse_2yr_offshore', 'application_letter', 'Application letter from the Indonesian spouse', 'Only if your spouse is an Indonesian citizen: a letter from your Indonesian spouse asking for your visa. We prepare it for signature.', 'sponsor', 'only when the applicant''s spouse is an Indonesian citizen', 'fresh', 'official', 7),
    ('kitas_spouse_2yr_offshore', 'family_member_permit', 'Valid stay permit (ITAS or ITAP) of the foreign spouse you follow', 'Only if your spouse is a foreigner with a stay permit: a copy of your spouse''s valid stay permit (ITAS is the limited stay permit, ITAP the permanent one). If your spouse has no permit yet, your spouse''s limited stay visa can be given instead.', 'sponsor', 'only when the applicant''s spouse is a foreigner holding a stay permit (ITAS or ITAP) or, where the permit is not issued yet, a limited stay visa', 'client_file', 'official', 8),
    ('kitas_spouse_2yr_offshore', 'marriage_registration_proof', 'Proof the marriage was reported or registered (marriage abroad)', 'Only if you married outside Indonesia: proof that the marriage was reported to an Indonesian embassy or consulate or registered with the civil registry, together with the marriage certificate translated into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', 'client', 'only when the marriage took place outside Indonesia', 'client_file', 'official', 9),
    ('kitas_dependent_1yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_dependent_1yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_dependent_1yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_dependent_1yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_dependent_1yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_dependent_1yr_offshore', 'sponsor_letter', 'Sponsor''s letter or guarantee', 'A letter from your sponsor (the parent, child or sibling you are joining, or another guarantor) asking for your visa or guaranteeing you. We prepare it for signature.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('kitas_dependent_1yr_offshore', 'birth_certificate', 'Birth certificate showing the family tie', 'Only if a birth certificate shows your family tie: your own if you are the child, your child''s if you are the parent, your own and your sibling''s if you follow a sibling. A translation into Indonesian by a sworn translator is needed unless the certificate is in Indonesian or English. If you are the child of an Indonesian parent and a foreign parent and were born outside Indonesia, the proof that your birth was reported to an Indonesian embassy or consulate or to the civil registry is accepted instead.', 'client', 'only when a birth certificate shows the family tie: a child following a parent (the child''s own), a parent following a child, whether the child is an Indonesian citizen or a stay-permit holder (the child''s), a sibling following a sibling (the applicant''s own and the sibling''s); not when a court decision or a child-status decree shows the tie instead', 'client_file', 'official', 7),
    ('kitas_dependent_1yr_offshore', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'Only if you are the child of a mixed marriage (an Indonesian parent and a foreign parent), a child brought into such a marriage by your foreign parent, or the child of a foreign stay-permit holder: the marriage certificate or marriage book of your parents (translated into Indonesian by a sworn translator unless it is in Indonesian or English).', 'client', 'only when the applicant is a child of a mixed marriage (an Indonesian-citizen parent and a foreign parent), a child brought in by the foreign parent into such a marriage, or a child of a foreign stay-permit holder', 'client_file', 'official', 8),
    ('kitas_dependent_1yr_offshore', 'marriage_registration_proof', 'Proof the parents'' marriage was reported or registered (abroad)', 'Only if you are the child of a mixed marriage (an Indonesian parent and a foreign parent) or were brought into one by your foreign parent, and the marriage took place outside Indonesia: proof that the marriage was reported to an Indonesian embassy or consulate or registered with the civil registry, together with the marriage certificate translated into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', 'client', 'only when the applicant is a child of a mixed marriage or a child brought in by the foreign parent into such a marriage, and the parents married outside Indonesia', 'client_file', 'official', 9),
    ('kitas_dependent_1yr_offshore', 'family_card', 'Family register (Kartu Keluarga) of the Indonesian parent or child', 'Only if your sponsor is your Indonesian parent or your Indonesian child: the family register (Kartu Keluarga) of that relative.', 'sponsor', 'only when the applicant is a child following an Indonesian-citizen parent (mixed-marriage child, child brought in by the foreign parent, or child with a legal relationship to the Indonesian parent), or a parent following an Indonesian-citizen child', 'client_file', 'official', 10),
    ('kitas_dependent_1yr_offshore', 'court_decision', 'Indonesian court decision on the legal relationship', 'Only if you are a child joining an Indonesian parent through a legal relationship: the Indonesian court decision that states the legal relationship between you and your Indonesian parent.', 'client', 'only when the applicant is a child joining an Indonesian-citizen parent on the basis of a legal relationship with that parent (the route that is not a birth in a mixed marriage)', 'client_file', 'official', 11),
    ('kitas_dependent_1yr_offshore', 'family_member_permit', 'Valid stay permit of the parent, child or sibling you follow', 'Only if the relative you follow has a stay permit: a copy of that valid permit (ITAS is the limited stay permit, ITAP the permanent one), or the relative''s limited stay visa if the permit is not issued yet.', 'sponsor', 'only when the applicant follows a parent, child or sibling who holds a stay permit (ITAS or ITAP) or a limited stay visa', 'client_file', 'official', 12),
    ('kitas_dependent_1yr_offshore', 'adoption_decree', 'Adoption or child-status decree (parent of an Indonesian child)', 'Only if you are the parent of an Indonesian child who is not your biological child, or who was born outside marriage: the court decision that establishes the child''s status.', 'client', 'only when the applicant is a parent following an Indonesian-citizen child who is not their biological child or was born outside marriage (asked instead of the child''s birth certificate)', 'client_file', 'official', 13),
    ('kitas_dependent_2yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_dependent_2yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_dependent_2yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_dependent_2yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_dependent_2yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_dependent_2yr_offshore', 'sponsor_letter', 'Sponsor''s letter or guarantee', 'A letter from your sponsor (the parent, child or sibling you are joining, or another guarantor) asking for your visa or guaranteeing you. We prepare it for signature.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('kitas_dependent_2yr_offshore', 'birth_certificate', 'Birth certificate showing the family tie', 'Only if a birth certificate shows your family tie: your own if you are the child, your child''s if you are the parent, your own and your sibling''s if you follow a sibling. A translation into Indonesian by a sworn translator is needed unless the certificate is in Indonesian or English. If you are the child of an Indonesian parent and a foreign parent and were born outside Indonesia, the proof that your birth was reported to an Indonesian embassy or consulate or to the civil registry is accepted instead.', 'client', 'only when a birth certificate shows the family tie: a child following a parent (the child''s own), a parent following a child, whether the child is an Indonesian citizen or a stay-permit holder (the child''s), a sibling following a sibling (the applicant''s own and the sibling''s); not when a court decision or a child-status decree shows the tie instead', 'client_file', 'official', 7),
    ('kitas_dependent_2yr_offshore', 'marriage_certificate', 'Parents'' marriage certificate or marriage book', 'Only if you are the child of a mixed marriage (an Indonesian parent and a foreign parent), a child brought into such a marriage by your foreign parent, or the child of a foreign stay-permit holder: the marriage certificate or marriage book of your parents (translated into Indonesian by a sworn translator unless it is in Indonesian or English).', 'client', 'only when the applicant is a child of a mixed marriage (an Indonesian-citizen parent and a foreign parent), a child brought in by the foreign parent into such a marriage, or a child of a foreign stay-permit holder', 'client_file', 'official', 8),
    ('kitas_dependent_2yr_offshore', 'marriage_registration_proof', 'Proof the parents'' marriage was reported or registered (abroad)', 'Only if you are the child of a mixed marriage (an Indonesian parent and a foreign parent) or were brought into one by your foreign parent, and the marriage took place outside Indonesia: proof that the marriage was reported to an Indonesian embassy or consulate or registered with the civil registry, together with the marriage certificate translated into Indonesian by a sworn translator (not needed if it is in Indonesian or English).', 'client', 'only when the applicant is a child of a mixed marriage or a child brought in by the foreign parent into such a marriage, and the parents married outside Indonesia', 'client_file', 'official', 9),
    ('kitas_dependent_2yr_offshore', 'family_card', 'Family register (Kartu Keluarga) of the Indonesian parent or child', 'Only if your sponsor is your Indonesian parent or your Indonesian child: the family register (Kartu Keluarga) of that relative.', 'sponsor', 'only when the applicant is a child following an Indonesian-citizen parent (mixed-marriage child, child brought in by the foreign parent, or child with a legal relationship to the Indonesian parent), or a parent following an Indonesian-citizen child', 'client_file', 'official', 10),
    ('kitas_dependent_2yr_offshore', 'court_decision', 'Indonesian court decision on the legal relationship', 'Only if you are a child joining an Indonesian parent through a legal relationship: the Indonesian court decision that states the legal relationship between you and your Indonesian parent.', 'client', 'only when the applicant is a child joining an Indonesian-citizen parent on the basis of a legal relationship with that parent (the route that is not a birth in a mixed marriage)', 'client_file', 'official', 11),
    ('kitas_dependent_2yr_offshore', 'family_member_permit', 'Valid stay permit of the parent, child or sibling you follow', 'Only if the relative you follow has a stay permit: a copy of that valid permit (ITAS is the limited stay permit, ITAP the permanent one), or the relative''s limited stay visa if the permit is not issued yet.', 'sponsor', 'only when the applicant follows a parent, child or sibling who holds a stay permit (ITAS or ITAP) or a limited stay visa', 'client_file', 'official', 12),
    ('kitas_dependent_2yr_offshore', 'adoption_decree', 'Adoption or child-status decree (parent of an Indonesian child)', 'Only if you are the parent of an Indonesian child who is not your biological child, or who was born outside marriage: the court decision that establishes the child''s status.', 'client', 'only when the applicant is a parent following an Indonesian-citizen child who is not their biological child or was born outside marriage (asked instead of the child''s birth certificate)', 'client_file', 'official', 13),
    ('kitas_freelance_offshore', 'application_letter', 'Visa application letter', 'The letter that applies for the visa. We prepare it.', 'us', NULL, 'fresh', 'official', 1),
    ('kitas_freelance_offshore', 'sponsor_letter', 'Sponsor''s guarantee letter', 'A letter from the Indonesian company that will employ you, stating that it guarantees you. The company is your sponsor (the person or organisation guaranteeing your application). We prepare it with the company.', 'sponsor', NULL, 'fresh', 'official', 2),
    ('kitas_freelance_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 3),
    ('kitas_freelance_offshore', 'bank_statement', 'Bank statement, last 3 months, USD 2,000+', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application), showing at least USD 2,000 or the equivalent.', 'client', NULL, 'fresh', 'official', 4),
    ('kitas_freelance_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_freelance_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_freelance_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 7),
    ('kitas_freelance_offshore', 'work_permit_rptka', 'Manpower ministry work approval (RPTKA)', 'Approval from the Indonesian manpower ministry for your position. We and your employer arrange it; you do not need to prepare anything.', 'us', NULL, 'fresh', 'official', 8),
    ('kitas_retirement_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_retirement_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_retirement_offshore', 'bank_statement', 'Bank statement, last 3 months, USD 2,000+', 'Your bank statements for the last 3 months, in your name or in the name of your sponsor (the person or organisation guaranteeing your visa application), showing at least USD 2,000 or the equivalent.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_retirement_offshore', 'income_proof', 'Proof of income or allowance, USD 3,000+ a month', 'Proof of a regular income or allowance of at least USD 3,000 a month, for example a pension statement or an allowance letter.', 'client', NULL, 'fresh', 'official', 4),
    ('kitas_retirement_offshore', 'sponsor_letter', 'Sponsor''s guarantee letter', 'A letter from your sponsor (the person or organisation guaranteeing your visa application) stating that they guarantee you. We can act as your sponsor and prepare the letter.', 'sponsor', NULL, 'fresh', 'official', 5),
    ('kitas_retirement_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_retirement_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 7),
    ('other_epo', 'passport', 'Passport bio page', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'official', 1),
    ('other_epo', 'current_stay_permit', 'Last stay-permit page, ITAS/ITAP and e-visa', 'The last page of your passport with your stay permit stamp, your stay permit card or document (ITAS for a limited stay, ITAP for a permanent stay) and your e-visa.', 'client', NULL, 'client_file', 'official', 2),
    ('other_epo', 'return_ticket', 'Departure ticket', 'Your flight ticket out of Indonesia (the departure ticket).', 'client', NULL, 'fresh', 'official', 3),
    ('other_epo', 'ticket_payment_proof', 'Proof of payment of the departure ticket', 'The proof that the departure ticket has been paid (receipt or payment confirmation).', 'client', NULL, 'fresh', 'official', 4),
    ('other_epo', 'sponsor_letter', 'Sponsor request letter', 'Only if your sponsor files for you: a request letter from your sponsor (the person or company that guarantees your stay permit).', 'sponsor', 'only when the sponsor files the application (the usual case)', 'fresh', 'official', 5),
    ('other_epo', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if your sponsor files for you: a copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', 'only when the sponsor files the application (the usual case)', 'client_file', 'official', 6),
    ('other_epo', 'marriage_certificate', 'Marriage certificate or marriage book (family unification)', 'Only if your stay permit is based on family unification: your marriage certificate or marriage book.', 'client', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 7),
    ('other_epo', 'birth_certificate', 'Child''s birth certificate (family unification)', 'Only if you are a child on a family-unification stay permit: your birth certificate.', 'client', 'only when the holder is a child on a family-unification stay permit', 'client_file', 'official', 8),
    ('other_epo', 'family_member_passport', 'Spouse/parent passport bio page (family unification)', 'Only if your stay permit is based on family unification: the passport photo page of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 9),
    ('other_epo', 'family_member_permit', 'Spouse/parent ITAS/ITAP (family unification)', 'Only if your stay permit is based on family unification: the stay permit (ITAS or ITAP) of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 10),
    ('other_epo', 'work_permit_rptka', 'RPTKA notification (work stay permit)', 'Only if your stay permit is for work: the manpower-ministry notification of the position (RPTKA).', 'sponsor', 'only when the holder has a limited stay permit for work', 'client_file', 'official', 11),
    ('other_epo', 'dkptka_payment_proof', 'DPKK / DKPTKA payment proof (work stay permit)', 'Only if your stay permit is for work: the proof that the company paid the foreign-worker levy (DPKK, also written DKPTKA).', 'sponsor', 'only when the holder has a work stay permit', 'client_file', 'official', 12),
    ('other_epo', 'establishment_decree', 'Law-ministry decree of the company (investor stay permit)', 'Only if your stay permit is as an investor: the law-ministry decree approving your company''s establishment (SK Kumham).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 13),
    ('other_epo', 'company_nib', 'Company NIB (investor stay permit)', 'Only if your stay permit is as an investor: your company''s business identification number certificate (NIB).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 14),
    ('other_epo', 'company_npwp', 'Company NPWP (investor stay permit)', 'Only if your stay permit is as an investor: your company''s tax number card (NPWP).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 15),
    ('other_epo', 'employment_contract_foreign', 'Work contract (remote-worker stay permit)', 'Only if your stay permit is as a remote worker: your employment contract.', 'client', 'only when the holder has a remote-worker stay permit', 'client_file', 'official', 16),
    ('other_epo', 'termination_letter', 'Statement that the work contract has ended (self-filing, worker)', 'Only if you apply yourself because your sponsor cannot: a statement that your work contract or work relationship has ended.', 'client', 'only when the foreigner files alone because the sponsor or responsible person cannot, and the stay permit is as a worker or expert', 'fresh', 'official', 17),
    ('other_epo', 'investor_exit_statement', 'Investor''s statement of leaving the company (self-filing)', 'Only if you apply yourself because your sponsor cannot: a statement that you no longer hold office in the company or own shares in it, or that the company is no longer active.', 'client', 'only when the foreigner files alone because the sponsor or responsible person cannot, and the stay permit is a foreign-investment one', 'fresh', 'official', 18),
    ('other_epo', 'divorce_certificate', 'Divorce certificate (self-filing, joined an Indonesian spouse)', 'Only if you apply yourself because your sponsor cannot: your divorce certificate.', 'client', 'only when the foreigner files alone because the sponsor or responsible person cannot, and the stay permit is for joining an Indonesian spouse', 'client_file', 'official', 19),
    ('other_epo', 'guarantee_termination_statement', 'Statement ending the guarantee (self-filing, corporate guarantor)', 'Only if you apply yourself because your sponsor cannot: your signed statement that the guarantee by your sponsoring company is ending. A copy goes to the head of the immigration office of your area; we send it.', 'client', 'only when the foreigner files alone because the sponsor or responsible person cannot, and the guarantor is a travel or tourism corporation or another corporation', 'fresh', 'official', 20),
    ('other_erp', 'passport', 'Passport bio page', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'official', 1),
    ('other_erp', 'current_stay_permit', 'Last stay-permit page, ITAS/ITAP and e-visa', 'The last page of your passport with your stay permit stamp, your stay permit card or document (ITAS for a limited stay, ITAP for a permanent stay) and your e-visa.', 'client', NULL, 'client_file', 'official', 2),
    ('other_erp', 'return_ticket', 'Departure ticket', 'Your flight ticket out of Indonesia (the departure ticket).', 'client', NULL, 'fresh', 'official', 3),
    ('other_erp', 'departure_stamp_proof', 'Departure stamp', 'The proof that you have left Indonesia (the departure stamp in your passport).', 'client', NULL, 'fresh', 'official', 4),
    ('other_erp', 'sponsor_letter', 'Sponsor request letter', 'Only if your sponsor files for you: a request letter from your sponsor (the person or company that guarantees your stay permit).', 'sponsor', 'only when the sponsor files the application (the usual case)', 'fresh', 'official', 5),
    ('other_erp', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if your sponsor files for you: a copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', 'only when the sponsor files the application (the usual case)', 'client_file', 'official', 6),
    ('other_erp', 'marriage_certificate', 'Marriage certificate or marriage book (family unification)', 'Only if your stay permit is based on family unification: your marriage certificate or marriage book.', 'client', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 7),
    ('other_erp', 'birth_certificate', 'Child''s birth certificate (family unification)', 'Only if you are a child on a family-unification stay permit: your birth certificate.', 'client', 'only when the holder is a child on a family-unification stay permit', 'client_file', 'official', 8),
    ('other_erp', 'family_member_passport', 'Spouse/parent passport bio page (family unification)', 'Only if your stay permit is based on family unification: the passport photo page of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 9),
    ('other_erp', 'family_member_permit', 'Spouse/parent ITAS/ITAP (family unification)', 'Only if your stay permit is based on family unification: the stay permit (ITAS or ITAP) of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 10),
    ('other_erp', 'work_permit_rptka', 'RPTKA notification (work stay permit)', 'Only if your stay permit is for work: the manpower-ministry notification of the position (RPTKA).', 'sponsor', 'only when the holder has a limited stay permit for work', 'client_file', 'official', 11),
    ('other_erp', 'dkptka_payment_proof', 'DPKK / DKPTKA payment proof (work stay permit)', 'Only if your stay permit is for work: the proof that the company paid the foreign-worker levy (DPKK, also written DKPTKA).', 'sponsor', 'only when the holder has a work stay permit', 'client_file', 'official', 12),
    ('other_erp', 'establishment_decree', 'Law-ministry decree of the company (investor stay permit)', 'Only if your stay permit is as an investor: the law-ministry decree approving your company''s establishment (SK Kumham).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 13),
    ('other_erp', 'company_nib', 'Company NIB (investor stay permit)', 'Only if your stay permit is as an investor: your company''s business identification number certificate (NIB).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 14),
    ('other_erp', 'company_npwp', 'Company NPWP (investor stay permit)', 'Only if your stay permit is as an investor: your company''s tax number card (NPWP).', 'sponsor', 'only when the holder has an investor stay permit', 'client_file', 'official', 15),
    ('other_erp', 'employment_contract_foreign', 'Work contract (remote-worker stay permit)', 'Only if your stay permit is as a remote worker: your employment contract.', 'client', 'only when the holder has a remote-worker stay permit', 'client_file', 'official', 16),
    ('other_mutation_passport', 'passport', 'Old passport bio page', 'Your old passport photo page (the passport you are replacing).', 'client', NULL, 'client_file', 'official', 1),
    ('other_mutation_passport', 'new_passport', 'New passport bio page', 'Your new passport photo page.', 'client', NULL, 'client_file', 'official', 2),
    ('other_mutation_passport', 'current_stay_permit', 'Last permit page in old passport, ITAS/ITAP and e-visa', 'The last page of your old passport with your stay permit stamp, your stay permit card or document (ITAS for a limited stay, ITAP for a permanent stay) and your e-visa.', 'client', NULL, 'client_file', 'official', 3),
    ('other_mutation_passport', 'sponsor_letter', 'Sponsor request letter', 'A request letter from your sponsor (the person or company that guarantees your stay permit).', 'sponsor', NULL, 'fresh', 'official', 4),
    ('other_mutation_passport', 'sponsor_id', 'Sponsor identity card (KTP)', 'A copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', NULL, 'client_file', 'official', 5),
    ('other_mutation_passport', 'marriage_certificate', 'Marriage certificate or marriage book (family unification)', 'Only if your stay permit is based on family unification: your marriage certificate or marriage book.', 'client', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 6),
    ('other_mutation_passport', 'birth_certificate', 'Child''s birth certificate (family unification)', 'Only if you are a child on a family-unification stay permit: your birth certificate.', 'client', 'only when the holder is a child on a family-unification stay permit', 'client_file', 'official', 7),
    ('other_mutation_passport', 'family_member_passport', 'Spouse/parent passport bio page (family unification)', 'Only if your stay permit is based on family unification: the passport photo page of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 8),
    ('other_mutation_passport', 'family_member_permit', 'Spouse/parent ITAS/ITAP (family unification)', 'Only if your stay permit is based on family unification: the stay permit (ITAS or ITAP) of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 9),
    ('other_mutation_address', 'passport', 'Passport bio page', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'official', 1),
    ('other_mutation_address', 'current_stay_permit', 'Last stay-permit page, ITAS/ITAP and e-visa', 'The last page of your passport with your stay permit stamp, your stay permit card or document (ITAS for a limited stay, ITAP for a permanent stay) and your e-visa.', 'client', NULL, 'client_file', 'official', 2),
    ('other_mutation_address', 'domicile_letter', 'Domicile letter from the Banjar or Kelurahan', 'A letter confirming your new address (domicile letter), at least from your Banjar (neighbourhood association) or Kelurahan (village office).', 'client', NULL, 'fresh', 'official', 3),
    ('other_mutation_address', 'spouse_domicile_letter', 'Indonesian spouse''s domicile letter (Banjar or Kelurahan)', 'Only if your spouse is an Indonesian citizen: a domicile letter for your spouse, at least from the Banjar (neighbourhood association) or Kelurahan (village office).', 'sponsor', 'only when the applicant''s spouse is an Indonesian citizen', 'fresh', 'official', 4),
    ('other_mutation_address', 'sponsor_letter', 'Sponsor request letter', 'A request letter from your sponsor (the person or company that guarantees your stay permit).', 'sponsor', NULL, 'fresh', 'official', 5),
    ('other_mutation_address', 'sponsor_id', 'Sponsor identity card (KTP)', 'A copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', NULL, 'client_file', 'official', 6),
    ('other_mutation_address', 'marriage_certificate', 'Marriage certificate or marriage book (family unification)', 'Only if your stay permit is based on family unification: your marriage certificate or marriage book.', 'client', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 7),
    ('other_mutation_address', 'birth_certificate', 'Child''s birth certificate (family unification)', 'Only if you are a child on a family-unification stay permit: your birth certificate.', 'client', 'only when the holder is a child on a family-unification stay permit', 'client_file', 'official', 8),
    ('other_mutation_address', 'family_member_passport', 'Spouse/parent passport bio page (family unification)', 'Only if your stay permit is based on family unification: the passport photo page of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 9),
    ('other_mutation_address', 'family_member_permit', 'Spouse/parent ITAS/ITAP (family unification)', 'Only if your stay permit is based on family unification: the stay permit (ITAS or ITAP) of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 10),
    ('other_cancel_rptka', 'passport', 'Worker''s passport', 'The foreign worker''s passport photo page.', 'client', NULL, 'client_file', 'official', 1),
    ('other_cancel_rptka', 'current_stay_permit', 'Worker''s ITAS/ITAP', 'The foreign worker''s stay permit (ITAS for a limited stay, ITAP for a permanent stay).', 'client', NULL, 'client_file', 'official', 2),
    ('other_cancel_rptka', 'application_letter', 'Employer''s request letter to revoke the RPTKA', 'The company''s letter asking the manpower ministry to revoke the approval of the foreign-worker plan (RPTKA). We prepare it for the company''s signature.', 'us', NULL, 'fresh', 'official', 3),
    ('other_cancel_rptka', 'power_of_attorney', 'Assignment letter or power of attorney, with both IDs', 'A letter from the company''s head giving the task or power of attorney to the person who files, with copies of the ID of the giver and of the receiver.', 'sponsor', NULL, 'fresh', 'official', 4),
    ('other_cancel_rptka', 'work_permit_rptka', 'The RPTKA approval or notification to revoke', 'The company''s RPTKA approval or notification that is to be revoked.', 'sponsor', NULL, 'client_file', 'official', 5),
    ('other_cancel_rptka', 'dkptka_payment_proof', 'DKPTKA payment proof', 'The proof that the company paid the foreign-worker levy (DKPTKA).', 'sponsor', NULL, 'client_file', 'official', 6),
    ('other_cancel_rptka', 'exit_proof', 'Proof of exit (exit or re-entry permit, or exit stamp)', 'Only if the worker has left Indonesia and uses that as the proof: the exit permit record or the exit stamp or sticker in the passport.', 'client', 'only when the worker has left Indonesia and exit evidence is the proof chosen (one of three proofs)', 'fresh', 'official', 7),
    ('other_cancel_rptka', 'termination_letter', 'Termination or resignation letter', 'Only if the work relationship has ended and this is the proof: the letter ending the employment or the worker''s resignation letter.', 'sponsor', 'only when the work relationship has ended and the termination or resignation letter is the proof chosen (one of three proofs)', 'fresh', 'official', 8),
    ('other_cancel_rptka', 'death_certificate', 'Death certificate of the worker', 'Only if the worker has died: the death certificate.', 'client', 'only when the worker has died (one of three proofs)', 'fresh', 'official', 9),
    ('other_cancel_wajib_lapor', 'company_nib', 'Company NIB', 'The company''s business identification number certificate (NIB).', 'sponsor', NULL, 'client_file', 'official', 1),
    ('other_cancel_wajib_lapor', 'wlkp_last_report', 'Last WLKP report', 'The company''s last mandatory manpower report (WLKP, Wajib Lapor Ketenagakerjaan).', 'sponsor', NULL, 'fresh', 'official', 2),
    ('other_cancel_wajib_lapor', 'worker_entitlements_proof', 'Proof of payment of workers'' entitlements', 'The proof that the company has paid the workers'' entitlements.', 'sponsor', NULL, 'fresh', 'official', 3),
    ('visa_bridging', 'passport', 'Passport bio page (valid)', 'Your current valid passport (photo page).', 'client', NULL, 'client_file', 'official', 1),
    ('visa_bridging', 'current_stay_permit', 'Current stay permit', 'Your current stay permit: the visit stay permit you got on arrival with a Visa on Arrival, or your limited stay permit (ITAS), or your permanent stay permit (ITAP).', 'client', NULL, 'client_file', 'official', 2),
    ('visa_bridging', 'purpose_statement', 'Statement of the purpose of your next stay permit', 'We prepare a statement saying what you intend to do next and why you need the bridging permit, for you to sign.', 'us', NULL, 'fresh', 'official', 3),
    ('visa_bridging', 'sponsor_letter', 'Proof of guarantee from your sponsor', 'Only if you have a sponsor (guarantor): proof that they guarantee you. We prepare it with them.', 'sponsor', 'only when the applicant has a guarantor (penjamin)', 'fresh', 'official', 4),
    ('visa_bridging', 'photo', 'Passport-size photo', 'Only if the immigration office asks for it: a recent colour photo.', 'client', 'only when the immigration office handling the application asks for it (listed by the Jakarta Pusat office page, not by the national regulation)', 'fresh', 'official', 5),
    ('visa_bridging', 'statement_letter_e02', 'Statement letter, Form E02, stamped and signed by the applicant', 'Only if the immigration office asks for it: a statement letter (Form E02) with a duty stamp, signed by you. We prepare it for your signature.', 'us', 'only when the immigration office handling the application asks for it (listed by the Jakarta Pusat office page, not by the national regulation)', 'fresh', 'official', 6),
    ('visa_bridging', 'sponsor_id', 'Sponsor ID card (KTP)', 'Only if you have a sponsor and the immigration office asks for it: the identity card (KTP) of your sponsor.', 'sponsor', 'only when the applicant has a guarantor (penjamin) and the immigration office handling the application asks for it (listed by the Jakarta Pusat office page, not by the national regulation)', 'client_file', 'official', 7),
    ('visa_bridging', 'power_of_attorney', 'Power of attorney from the sponsor, with the recipient''s ID', 'Only if the immigration office asks for it and your sponsor authorises someone else to act for them: a stamped power of attorney and the ID card of the person receiving it.', 'sponsor', 'only when the immigration office handling the application asks for it (listed by the Jakarta Pusat office page, not by the national regulation); and only when the sponsor delegates the application to another person', 'fresh', 'official', 8),
    ('other_lapor_lahir_under', 'photo', 'Baby''s photo', 'A recent colour photo of your baby.', 'client', NULL, 'fresh', 'official', 1),
    ('other_lapor_lahir_under', 'parent_passport', 'Parents'' passport bio pages', 'The passport photo page of the baby''s father and/or mother.', 'client', NULL, 'client_file', 'official', 2),
    ('other_lapor_lahir_under', 'family_member_permit', 'Parents'' stay permit', 'The current Indonesian stay permit of the baby''s father and/or mother.', 'client', NULL, 'client_file', 'official', 3),
    ('other_lapor_lahir_under', 'birth_certificate', 'Baby''s birth certificate (civil registry) or hospital birth letter', 'Your baby''s birth certificate from the civil registry (Catatan Sipil), or the birth letter from the hospital if the certificate is not issued yet. We will confirm which one the immigration office accepts.', 'client', NULL, 'client_file', 'official', 4),
    ('other_lapor_lahir_under', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'sponsor', 'only when the baby''s father or mother has a sponsor (penjamin)', 'fresh', 'official', 5),
    ('other_lapor_lahir_under', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if you have a sponsor: a copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', 'only when the baby''s father or mother has a sponsor (penjamin)', 'client_file', 'official', 6),
    ('other_lapor_lahir_under', 'passport', 'Baby''s passport (cover and bio page), if already issued', 'Only if it has already been issued: the cover and the photo page of your baby''s passport.', 'client', 'only when the child''s travel document has already been issued', 'client_file', 'official', 7),
    ('other_lapor_lahir_under', 'marriage_certificate', 'Parents'' marriage certificate', 'Only if the parents are formally married: their marriage certificate.', 'client', 'only when the parents are formally married', 'client_file', 'official', 8),
    ('other_lapor_lahir_up', 'photo', 'Baby''s photo', 'A recent colour photo of your baby.', 'client', NULL, 'fresh', 'official', 1),
    ('other_lapor_lahir_up', 'parent_passport', 'Parents'' passport bio pages', 'The passport photo page of the baby''s father and/or mother.', 'client', NULL, 'client_file', 'official', 2),
    ('other_lapor_lahir_up', 'family_member_permit', 'Parents'' stay permit', 'The current Indonesian stay permit of the baby''s father and/or mother.', 'client', NULL, 'client_file', 'official', 3),
    ('other_lapor_lahir_up', 'birth_certificate', 'Baby''s birth certificate (civil registry) or hospital birth letter', 'Your baby''s birth certificate from the civil registry (Catatan Sipil), or the birth letter from the hospital if the certificate is not issued yet. We will confirm which one the immigration office accepts.', 'client', NULL, 'client_file', 'official', 4),
    ('other_lapor_lahir_up', 'sponsor_letter', 'Sponsor request letter', 'Only if you have a sponsor (the person or company that guarantees your stay permit): a request letter from your sponsor.', 'sponsor', 'only when the baby''s father or mother has a sponsor (penjamin)', 'fresh', 'official', 5),
    ('other_lapor_lahir_up', 'sponsor_id', 'Sponsor identity card (KTP)', 'Only if you have a sponsor: a copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', 'only when the baby''s father or mother has a sponsor (penjamin)', 'client_file', 'official', 6),
    ('other_lapor_lahir_up', 'passport', 'Baby''s passport (cover and bio page), if already issued', 'Only if it has already been issued: the cover and the photo page of your baby''s passport.', 'client', 'only when the child''s travel document has already been issued', 'client_file', 'official', 7),
    ('other_lapor_lahir_up', 'marriage_certificate', 'Parents'' marriage certificate', 'Only if the parents are formally married: their marriage certificate.', 'client', 'only when the parents are formally married', 'client_file', 'official', 8),
    ('other_mutation_address_2_kanim', 'passport', 'Passport bio page', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'official', 1),
    ('other_mutation_address_2_kanim', 'current_stay_permit', 'Last stay-permit page, ITAS/ITAP and e-visa', 'The last page of your passport with your stay permit stamp, your stay permit card or document (ITAS for a limited stay, ITAP for a permanent stay) and your e-visa.', 'client', NULL, 'client_file', 'official', 2),
    ('other_mutation_address_2_kanim', 'domicile_letter', 'Domicile letter from the Banjar or Kelurahan', 'A letter confirming your new address (domicile letter), at least from your Banjar (neighbourhood association) or Kelurahan (village office).', 'client', NULL, 'fresh', 'official', 3),
    ('other_mutation_address_2_kanim', 'spouse_domicile_letter', 'Indonesian spouse''s domicile letter (Banjar or Kelurahan)', 'Only if your spouse is an Indonesian citizen: a domicile letter for your spouse, at least from the Banjar (neighbourhood association) or Kelurahan (village office).', 'sponsor', 'only when the applicant''s spouse is an Indonesian citizen', 'fresh', 'official', 4),
    ('other_mutation_address_2_kanim', 'sponsor_letter', 'Sponsor request letters (origin and destination offices)', 'Two request letters from your sponsor (the person or company that guarantees your stay permit): one for the immigration office you are leaving and one for the immigration office of your new address.', 'sponsor', NULL, 'fresh', 'official', 5),
    ('other_mutation_address_2_kanim', 'sponsor_id', 'Sponsor identity card (KTP)', 'A copy of your sponsor''s identity card (KTP, the Indonesian ID card).', 'sponsor', NULL, 'client_file', 'official', 6),
    ('other_mutation_address_2_kanim', 'marriage_certificate', 'Marriage certificate or marriage book (family unification)', 'Only if your stay permit is based on family unification: your marriage certificate or marriage book.', 'client', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 7),
    ('other_mutation_address_2_kanim', 'birth_certificate', 'Child''s birth certificate (family unification)', 'Only if you are a child on a family-unification stay permit: your birth certificate.', 'client', 'only when the holder is a child on a family-unification stay permit', 'client_file', 'official', 8),
    ('other_mutation_address_2_kanim', 'family_member_passport', 'Spouse/parent passport bio page (family unification)', 'Only if your stay permit is based on family unification: the passport photo page of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 9),
    ('other_mutation_address_2_kanim', 'family_member_permit', 'Spouse/parent ITAS/ITAP (family unification)', 'Only if your stay permit is based on family unification: the stay permit (ITAS or ITAP) of the spouse or parent you follow.', 'sponsor', 'only when the holder has a family-unification stay permit', 'client_file', 'official', 10),
    ('other_imta_rptka_only_12mo', 'passport', 'Worker''s passport (colour scan)', 'The foreign worker''s passport, as a colour scan of the original.', 'client', NULL, 'client_file', 'official', 1),
    ('other_imta_rptka_only_12mo', 'photo', 'Worker''s photo 4x6 cm, red background', 'A colour photo of the worker, size 4x6 cm, with a red background.', 'client', NULL, 'fresh', 'official', 2),
    ('other_imta_rptka_only_12mo', 'diploma', 'Worker''s diploma', 'The foreign worker''s education diploma.', 'client', NULL, 'client_file', 'official', 3),
    ('other_imta_rptka_only_12mo', 'competence_proof', 'Competence certificate or proof of work experience', 'The worker''s competence certificate or proof of work experience.', 'client', NULL, 'client_file', 'official', 4),
    ('other_imta_rptka_only_12mo', 'application_letter', 'Employer''s letter requesting approval of the RPTKA', 'The company''s letter asking the manpower ministry to approve the foreign-worker plan (RPTKA). We prepare it for the company''s signature.', 'us', NULL, 'fresh', 'official', 5),
    ('other_imta_rptka_only_12mo', 'power_of_attorney', 'Assignment letter or power of attorney, with both ID copies', 'A letter from the company''s head giving the task or power of attorney to the person who files, with a copy of the ID of the person giving it and of the person receiving it.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('other_imta_rptka_only_12mo', 'work_agreement', 'Draft work agreement; signed agreement on issuance', 'The draft employment agreement or other agreement between the company and the worker (the agreement with the employer is asked again when the approval is issued).', 'sponsor', NULL, 'fresh', 'official', 7),
    ('other_imta_rptka_only_12mo', 'sponsor_letter', 'Company''s statement as guarantor of the worker', 'The company''s signed statement that it acts as guarantor of the foreign worker. We prepare it for the company''s signature.', 'sponsor', NULL, 'fresh', 'official', 8),
    ('other_imta_rptka_only_12mo', 'bank_statement', 'Bank statement or savings book (worker''s or company''s)', 'A bank statement or savings book of the worker or of the company.', 'client', NULL, 'fresh', 'official', 9),
    ('other_imta_rptka_only_12mo', 'company_nib', 'Company NIB and/or business licence', 'The company''s business identification number certificate (NIB) and/or its business licence.', 'sponsor', NULL, 'client_file', 'official', 10),
    ('other_imta_rptka_only_12mo', 'company_deed', 'Company deed and approval decision (with amendments)', 'The company''s deed of establishment and the decision approving it, and any amendments, from the competent authority.', 'sponsor', NULL, 'client_file', 'official', 11),
    ('other_imta_rptka_only_12mo', 'wlkp_proof', 'Proof of mandatory manpower report (WLKP)', 'The proof that the company files its mandatory manpower report (WLKP, Wajib Lapor Ketenagakerjaan).', 'sponsor', NULL, 'fresh', 'official', 12),
    ('other_imta_rptka_only_12mo', 'domicile_letter', 'Company domicile', 'The company''s domicile document.', 'sponsor', NULL, 'fresh', 'official', 13),
    ('other_imta_rptka_only_12mo', 'org_chart', 'Company organisation chart', 'The company''s organisation chart.', 'sponsor', NULL, 'client_file', 'official', 14),
    ('other_imta_rptka_only_12mo', 'companion_appointment_statement', 'Companion worker: declaration and appointment letter', 'Only if the worker is not a director, commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary: the company''s declaration that it appoints an Indonesian employee as companion worker to take over skills from the foreign worker, and the letter appointing that employee. We prepare both for the company''s signature.', 'us', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'fresh', 'official', 15),
    ('other_imta_rptka_only_12mo', 'training_commitment_statement', 'Declaration on training for Indonesian workers', 'Only if the worker is not a director, commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary: the company''s declaration that it will provide job training to Indonesian workers matching the foreign worker''s position. We prepare it for the company''s signature.', 'us', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'fresh', 'official', 16),
    ('other_imta_rptka_only_12mo', 'language_training_statement', 'Declaration to provide Indonesian-language training', 'Only if the worker is not a director, commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary: the company''s declaration that it will provide Indonesian-language training to the foreign worker. We prepare it for the company''s signature.', 'us', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'fresh', 'official', 17),
    ('other_imta_rptka_only_6mo_or_less', 'passport', 'Worker''s passport (colour scan)', 'The foreign worker''s passport, as a colour scan of the original.', 'client', NULL, 'client_file', 'official', 1),
    ('other_imta_rptka_only_6mo_or_less', 'photo', 'Worker''s photo 4x6 cm, red background', 'A colour photo of the worker, size 4x6 cm, with a red background.', 'client', NULL, 'fresh', 'official', 2),
    ('other_imta_rptka_only_6mo_or_less', 'diploma', 'Worker''s diploma', 'The foreign worker''s education diploma.', 'client', NULL, 'client_file', 'official', 3),
    ('other_imta_rptka_only_6mo_or_less', 'competence_proof', 'Competence certificate or proof of work experience', 'The worker''s competence certificate or proof of work experience.', 'client', NULL, 'client_file', 'official', 4),
    ('other_imta_rptka_only_6mo_or_less', 'application_letter', 'Employer''s letter requesting approval of the RPTKA', 'The company''s letter asking the manpower ministry to approve the foreign-worker plan (RPTKA). We prepare it for the company''s signature.', 'us', NULL, 'fresh', 'official', 5),
    ('other_imta_rptka_only_6mo_or_less', 'power_of_attorney', 'Assignment letter or power of attorney, with both ID copies', 'A letter from the company''s head giving the task or power of attorney to the person who files, with a copy of the ID of the person giving it and of the person receiving it.', 'sponsor', NULL, 'fresh', 'official', 6),
    ('other_imta_rptka_only_6mo_or_less', 'work_agreement', 'Draft work agreement; signed agreement on issuance', 'The draft employment agreement or other agreement between the company and the worker (the agreement with the employer is asked again when the approval is issued).', 'sponsor', NULL, 'fresh', 'official', 7),
    ('other_imta_rptka_only_6mo_or_less', 'sponsor_letter', 'Company''s statement as guarantor of the worker', 'The company''s signed statement that it acts as guarantor of the foreign worker. We prepare it for the company''s signature.', 'sponsor', NULL, 'fresh', 'official', 8),
    ('other_imta_rptka_only_6mo_or_less', 'bank_statement', 'Bank statement or savings book (worker''s or company''s)', 'A bank statement or savings book of the worker or of the company.', 'client', NULL, 'fresh', 'official', 9),
    ('other_imta_rptka_only_6mo_or_less', 'company_nib', 'Company NIB and/or business licence', 'The company''s business identification number certificate (NIB) and/or its business licence.', 'sponsor', NULL, 'client_file', 'official', 10),
    ('other_imta_rptka_only_6mo_or_less', 'company_deed', 'Company deed and approval decision (with amendments)', 'The company''s deed of establishment and the decision approving it, and any amendments, from the competent authority.', 'sponsor', NULL, 'client_file', 'official', 11),
    ('other_imta_rptka_only_6mo_or_less', 'wlkp_proof', 'Proof of mandatory manpower report (WLKP)', 'The proof that the company files its mandatory manpower report (WLKP, Wajib Lapor Ketenagakerjaan).', 'sponsor', NULL, 'fresh', 'official', 12),
    ('other_imta_rptka_only_6mo_or_less', 'domicile_letter', 'Company domicile', 'The company''s domicile document.', 'sponsor', NULL, 'fresh', 'official', 13),
    ('other_imta_rptka_only_6mo_or_less', 'org_chart', 'Company organisation chart', 'The company''s organisation chart.', 'sponsor', NULL, 'client_file', 'official', 14)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id
ON CONFLICT (practice_type_id, document_type) DO NOTHING;

-- A reviewer's row that was already on one of these cards moves after the list, in its own order,
-- so that no two rows of a card share a sort_order.
UPDATE service_card_documents d
SET sort_order = d.sort_order + listed.last_position
FROM (
    SELECT l.practice_type_id, max(l.sort_order) AS last_position
    FROM service_card_documents l
    WHERE l.created_by = 'migration_405'
    GROUP BY l.practice_type_id
) AS listed, practice_types pt
WHERE listed.practice_type_id = d.practice_type_id
  AND pt.id = d.practice_type_id
  AND d.source = 'request'
  AND pt.code IN (
    'kitas_spouse_1yr_offshore',
    'kitas_spouse_2yr_offshore',
    'kitas_dependent_1yr_offshore',
    'kitas_dependent_2yr_offshore',
    'kitas_freelance_offshore',
    'kitas_retirement_offshore',
    'other_epo',
    'other_erp',
    'other_mutation_passport',
    'other_mutation_address',
    'other_cancel_rptka',
    'other_cancel_wajib_lapor',
    'visa_bridging',
    'other_lapor_lahir_under',
    'other_lapor_lahir_up',
    'other_mutation_address_2_kanim',
    'other_imta_rptka_only_12mo',
    'other_imta_rptka_only_6mo_or_less'
  );

-- === ROLLBACK ===
-- A reviewer's row keeps the position the forward half gave it: it stays after the restored rows.
UPDATE service_cards sc
SET active = false, updated_by = 'migration_396', updated_at = now()
FROM practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'kitas_spouse_1yr_offshore',
    'kitas_spouse_2yr_offshore',
    'kitas_dependent_1yr_offshore',
    'kitas_dependent_2yr_offshore',
    'kitas_freelance_offshore',
    'kitas_retirement_offshore',
    'other_epo',
    'other_erp',
    'other_mutation_passport',
    'other_mutation_address',
    'other_cancel_rptka',
    'other_cancel_wajib_lapor',
    'visa_bridging',
    'other_lapor_lahir_under',
    'other_lapor_lahir_up',
    'other_mutation_address_2_kanim',
    'other_imta_rptka_only_12mo',
    'other_imta_rptka_only_6mo_or_less'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_405'
  AND pt.code IN (
    'kitas_spouse_1yr_offshore',
    'kitas_spouse_2yr_offshore',
    'kitas_dependent_1yr_offshore',
    'kitas_dependent_2yr_offshore',
    'kitas_freelance_offshore',
    'kitas_retirement_offshore',
    'other_epo',
    'other_erp',
    'other_mutation_passport',
    'other_mutation_address',
    'other_cancel_rptka',
    'other_cancel_wajib_lapor',
    'visa_bridging',
    'other_lapor_lahir_under',
    'other_lapor_lahir_up',
    'other_mutation_address_2_kanim',
    'other_imta_rptka_only_12mo',
    'other_imta_rptka_only_6mo_or_less'
  );

INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_396'
FROM (VALUES
    ('kitas_spouse_1yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_spouse_1yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_spouse_1yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_spouse_1yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_spouse_1yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_spouse_1yr_offshore', 'marriage_certificate', 'Marriage certificate or marriage book', 'Your marriage certificate (the Indonesian marriage book if you married in Indonesia).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_spouse_2yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_spouse_2yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_spouse_2yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_spouse_2yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_spouse_2yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_spouse_2yr_offshore', 'marriage_certificate', 'Marriage certificate or marriage book', 'Your marriage certificate (the Indonesian marriage book if you married in Indonesia).', 'client', NULL, 'client_file', 'official', 6),
    ('kitas_dependent_1yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_dependent_1yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_dependent_1yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_dependent_1yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_dependent_1yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_dependent_2yr_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_dependent_2yr_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_dependent_2yr_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_dependent_2yr_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_dependent_2yr_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_freelance_offshore', 'sponsor_letter', 'Application letter and sponsor guarantee', 'A letter from the Indonesian company that will employ you, confirming the job offer and that it guarantees you. We prepare it with the company.', 'sponsor', NULL, 'fresh', 'official', 1),
    ('kitas_freelance_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 2),
    ('kitas_freelance_offshore', 'bank_statement', 'Bank statement, last 3 months, USD 2,000+', 'Your bank statements for the last 3 months, in your name or your sponsor''s name, showing at least USD 2,000 or the equivalent.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_freelance_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 4),
    ('kitas_freelance_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 5),
    ('kitas_freelance_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 6),
    ('kitas_retirement_offshore', 'passport', 'Passport bio page', 'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity needed.', 'client', NULL, 'client_file', 'official', 1),
    ('kitas_retirement_offshore', 'bank_statement', 'Bank statement, last 3 months', 'Your bank statements for the last 3 months, in your name or your sponsor''s name.', 'client', NULL, 'fresh', 'official', 2),
    ('kitas_retirement_offshore', 'photo', 'Colour photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 3),
    ('kitas_retirement_offshore', 'cv', 'CV', 'Your CV (a short summary of your work and education).', 'client', NULL, 'client_file', 'official', 4),
    ('kitas_retirement_offshore', 'itinerary', 'Travel itinerary', 'Your travel plan for the stay: where you will be and when.', 'client', NULL, 'fresh', 'official', 5),
    ('kitas_retirement_offshore', 'income_proof', 'Proof of monthly income', 'Proof of your regular monthly income or allowance.', 'client', NULL, 'fresh', 'official', 6),
    ('visa_bridging', 'passport', 'Passport', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'house', 1)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id
ON CONFLICT (practice_type_id, document_type) DO NOTHING;
