-- depends: 396, 405, 406, 408, 409, 411
-- 413: the situation of a practice (spec CROSS-BLOCK-DIMENSIONS section 3). A conditional row of a
-- service card ("only when ...") becomes a structured fact: 13 closed questions about the case,
-- and for each such row the answers under which it applies. Three new tables: the questions, the
-- condition of a card row (one line per row and question; two lines on a row mean BOTH hold) and the
-- answers of a practice, which ships empty. The list is the one reviewed on 2026-12-01
-- (sha256 23f8c53d2a56d30d005390d2f4571e3f86217d315f283bc280e0351f07c34325), resolved by
-- practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- service_card_documents, practices and practice_required_documents keep their columns. A condition is
-- written only on a card row whose condition_text is still the reviewed sentence and which was not
-- added through the document-request loop (source = 'request'): any other row stays a one-click offer.
-- The sentence stays the text staff read.

CREATE TABLE situation_questions (
    key varchar(40) PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]{1,39}$'),
    question text NOT NULL,
    answers jsonb NOT NULL CHECK (jsonb_typeof(answers) = 'array' AND jsonb_array_length(answers) >= 2),
    fact_of text NOT NULL CHECK (fact_of IN ('person', 'company', 'practice')),
    sort_order integer NOT NULL,
    active boolean NOT NULL DEFAULT true
);

CREATE TABLE service_card_document_conditions (
    document_id bigint NOT NULL REFERENCES service_card_documents(id) ON DELETE CASCADE,
    key varchar(40) NOT NULL REFERENCES situation_questions(key),
    answers text[] NOT NULL CHECK (cardinality(answers) >= 1),
    PRIMARY KEY (document_id, key)
);

CREATE TABLE practice_situation (
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    key varchar(40) NOT NULL REFERENCES situation_questions(key),
    value text NOT NULL,
    source text NOT NULL CHECK (source IN ('proposed', 'confirmed')),
    answered_by text,
    answered_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (practice_id, key)
);

-- Read-only consumers see the new tables; guarded as in 396.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE situation_questions, service_card_document_conditions,
            practice_situation TO nuzantara_readonly;
    END IF;
END $$;

-- Questions: one row per line, in display order; sort_order is the position, from 1.
INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
SELECT v.key, v.question, v.answers::jsonb, v.fact_of, v.sort_order
FROM (VALUES
    ('holder_permit_kind', 'Which stay permit does the applicant hold today?', '[{"value": "limited_work", "label": "Work, on a limited stay permit (ITAS)"}, {"value": "permanent_work", "label": "Work, on a permanent stay permit (ITAP)"}, {"value": "investor", "label": "Investor"}, {"value": "family_spouse", "label": "Family unification, as a spouse"}, {"value": "family_child", "label": "Family unification, as a child"}, {"value": "family_other", "label": "Family unification, as another relative"}, {"value": "remote_worker", "label": "Remote worker"}, {"value": "other", "label": "Another permit"}]', 'practice', 1),
    ('family_tie', 'Who is the applicant to the permit holder they join?', '[{"value": "spouse", "label": "Spouse"}, {"value": "child", "label": "Child"}, {"value": "other_relative", "label": "Another relative"}]', 'practice', 2),
    ('applicant_age', 'Is the applicant 18 or older?', '[{"value": "adult", "label": "Yes, 18 or older"}, {"value": "married_minor", "label": "No, under 18 and married"}, {"value": "unmarried_minor", "label": "No, under 18 and unmarried"}]', 'practice', 3),
    ('host_company_sponsors', 'Is the intern''s host company the sponsor?', '[{"value": "yes", "label": "Yes, the host company"}, {"value": "no", "label": "No, another sponsor"}]', 'practice', 4),
    ('filed_by_company_sponsor', 'Is the application filed by a company sponsor?', '[{"value": "yes", "label": "Yes, a company sponsors"}, {"value": "no", "label": "No company sponsor"}]', 'practice', 5),
    ('parent_has_sponsor', 'Does the baby''s father or mother have a sponsor (penjamin)?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 6),
    ('tie_letter_from', 'Who writes the letter that shows the applicant''s tie to Indonesia?', '[{"value": "institution", "label": "A government body or an institution"}, {"value": "indonesian_family", "label": "An Indonesian spouse or parent"}]', 'practice', 7),
    ('sponsor_id_area', 'Where is the sponsor''s identity card (KTP) from?', '[{"value": "inside_office_area", "label": "The area of the office handling the application"}, {"value": "other_bali_area", "label": "Another part of Bali"}, {"value": "outside_bali", "label": "Outside Bali"}]', 'practice', 8),
    ('worker_position', 'Is the worker a director, a commissioner, the head of a representative office, a foundation patron, board member or supervisor, or on temporary work?', '[{"value": "exempt", "label": "Yes: one of these roles, or temporary work"}, {"value": "not_exempt", "label": "No: another foreign worker"}]', 'practice', 9),
    ('parents_married', 'Are the parents formally married?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 10),
    ('marriage_place', 'Where did the marriage take place?', '[{"value": "indonesia", "label": "In Indonesia"}, {"value": "abroad", "label": "Outside Indonesia"}]', 'person', 11),
    ('performance_kind', 'What does the applicant come to do?', '[{"value": "music", "label": "Music: performer or support crew"}, {"value": "general_arts", "label": "A general arts-and-culture activity"}]', 'practice', 12),
    ('molina_action', 'What does the company''s immigration account need?', '[{"value": "new_account", "label": "A new account"}, {"value": "change_email", "label": "A change of the account''s email"}, {"value": "recover_only", "label": "Recovery of the existing account only"}]', 'practice', 13)
) AS v(key, question, answers, fact_of, sort_order)
ON CONFLICT (key) DO NOTHING;

-- Conditions: one row per line (card row, question), keyed by practice_types.code and document_type.
INSERT INTO service_card_document_conditions (document_id, key, answers)
SELECT d.id, v.key, v.answers::text[]
FROM (VALUES
    ('visa_c7_music_art', 'invitation_letter', 'only when the applicant takes part in a general arts-and-culture activity, not as a music performer or support crew', 'performance_kind', '{general_arts}'),
    ('visa_c7_music_art', 'impresario_letter', 'only when the applicant is a music performer or support crew', 'performance_kind', '{music}'),
    ('visa_c7_music_art', 'performance_contract', 'only when the applicant is a music performer or support crew', 'performance_kind', '{music}'),
    ('visa_c22_internship_60d', 'company_deed', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'establishment_decree', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'company_npwp', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'company_nib', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'company_profile', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'director_passport', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'director_photo', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_60d', 'company_letterhead', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'company_deed', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'establishment_decree', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'company_npwp', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'company_nib', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'company_profile', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'director_passport', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'director_photo', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('visa_c22_internship_180d', 'company_letterhead', 'only when the intern''s host company is the sponsor', 'host_company_sponsors', '{yes}'),
    ('kitas_spouse_1yr_offshore', 'marriage_registration_proof', 'only when the marriage took place outside Indonesia', 'marriage_place', '{abroad}'),
    ('kitas_spouse_1yr_onshore', 'domicile_letter', 'only when the address on the Indonesian spouse''s ID card (KTP) is outside the work area of the immigration office handling the application', 'sponsor_id_area', '{other_bali_area,outside_bali}'),
    ('kitas_spouse_1yr_extend', 'domicile_letter', 'only when the address on the Indonesian spouse''s ID card (KTP) is outside the work area of the immigration office handling the application', 'sponsor_id_area', '{other_bali_area,outside_bali}'),
    ('kitas_spouse_2yr_offshore', 'marriage_registration_proof', 'only when the marriage took place outside Indonesia', 'marriage_place', '{abroad}'),
    ('kitas_spouse_2yr_onshore', 'domicile_letter', 'only when the address on the Indonesian spouse''s ID card (KTP) is outside the work area of the immigration office handling the application', 'sponsor_id_area', '{other_bali_area,outside_bali}'),
    ('kitas_spouse_2yr_extend', 'domicile_letter', 'only when the address on the Indonesian spouse''s ID card (KTP) is outside the work area of the immigration office handling the application', 'sponsor_id_area', '{other_bali_area,outside_bali}'),
    ('kitas_dependent_1yr_offshore', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_dependent_1yr_onshore', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_dependent_1yr_extend', 'integration_statement', 'only when the applicant is 18 or older or married (an unmarried child under 18 is exempt)', 'applicant_age', '{adult,married_minor}'),
    ('kitas_dependent_1yr_extend', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_dependent_2yr_offshore', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_dependent_2yr_onshore', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_dependent_2yr_extend', 'integration_statement', 'only when the applicant is 18 or older or married (an unmarried child under 18 is exempt)', 'applicant_age', '{adult,married_minor}'),
    ('kitas_dependent_2yr_extend', 'birth_certificate', 'only when the applicant is a child joining a parent who holds a stay permit', 'family_tie', '{child}'),
    ('kitas_remote_worker_onshore', 'company_deed', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_onshore', 'company_npwp', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_onshore', 'company_nib', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_onshore', 'establishment_decree', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_extend', 'company_deed', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_extend', 'company_npwp', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_extend', 'company_nib', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitas_remote_worker_extend', 'establishment_decree', 'only when the application is filed by a company sponsor', 'filed_by_company_sponsor', '{yes}'),
    ('kitap_retirement_merp', 'domicile_letter', 'only when the sponsor''s identity card (KTP) is from outside Bali', 'sponsor_id_area', '{outside_bali}'),
    ('kitap_investor_merp', 'domicile_letter', 'only when the sponsor''s identity card (KTP) is from outside Bali', 'sponsor_id_area', '{outside_bali}'),
    ('kitap_dependent_merp', 'integration_statement', 'only when the applicant is 18 or older, or is married (not asked of an unmarried child under 18)', 'applicant_age', '{adult,married_minor}'),
    ('kitap_dependent_merp', 'birth_certificate', 'only when the applicant is a child under 18 of the permanent permit holder', 'family_tie', '{child}'),
    ('kitap_dependent_merp', 'birth_certificate', 'only when the applicant is a child under 18 of the permanent permit holder', 'applicant_age', '{married_minor,unmarried_minor}'),
    ('kitap_dependent_merp', 'domicile_letter', 'only when the sponsor''s identity card (KTP) is from outside Bali', 'sponsor_id_area', '{outside_bali}'),
    ('other_reset_molina', 'company_deed', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'establishment_decree', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'sponsor_id', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'company_npwp', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'company_letterhead', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'director_passport', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'director_photo', 'only when a new account has to be opened: the company has none, or the old one cannot be recovered', 'molina_action', '{new_account}'),
    ('other_reset_molina', 'account_email', 'only when a new account is opened or the email of the account is changed', 'molina_action', '{new_account,change_email}'),
    ('other_epo', 'marriage_certificate', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_epo', 'birth_certificate', 'only when the holder is a child on a family-unification stay permit', 'holder_permit_kind', '{family_child}'),
    ('other_epo', 'family_member_passport', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_epo', 'family_member_permit', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_epo', 'work_permit_rptka', 'only when the holder has a limited stay permit for work', 'holder_permit_kind', '{limited_work}'),
    ('other_epo', 'dkptka_payment_proof', 'only when the holder has a work stay permit', 'holder_permit_kind', '{limited_work,permanent_work}'),
    ('other_epo', 'establishment_decree', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_epo', 'company_nib', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_epo', 'company_npwp', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_epo', 'employment_contract_foreign', 'only when the holder has a remote-worker stay permit', 'holder_permit_kind', '{remote_worker}'),
    ('other_erp', 'marriage_certificate', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_erp', 'birth_certificate', 'only when the holder is a child on a family-unification stay permit', 'holder_permit_kind', '{family_child}'),
    ('other_erp', 'family_member_passport', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_erp', 'family_member_permit', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_erp', 'work_permit_rptka', 'only when the holder has a limited stay permit for work', 'holder_permit_kind', '{limited_work}'),
    ('other_erp', 'dkptka_payment_proof', 'only when the holder has a work stay permit', 'holder_permit_kind', '{limited_work,permanent_work}'),
    ('other_erp', 'establishment_decree', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_erp', 'company_nib', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_erp', 'company_npwp', 'only when the holder has an investor stay permit', 'holder_permit_kind', '{investor}'),
    ('other_erp', 'employment_contract_foreign', 'only when the holder has a remote-worker stay permit', 'holder_permit_kind', '{remote_worker}'),
    ('other_mutation_passport', 'marriage_certificate', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_passport', 'birth_certificate', 'only when the holder is a child on a family-unification stay permit', 'holder_permit_kind', '{family_child}'),
    ('other_mutation_passport', 'family_member_passport', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_passport', 'family_member_permit', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_address', 'marriage_certificate', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_address', 'birth_certificate', 'only when the holder is a child on a family-unification stay permit', 'holder_permit_kind', '{family_child}'),
    ('other_mutation_address', 'family_member_passport', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_address', 'family_member_permit', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_born_report', 'sponsor_letter', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_born_report', 'sponsor_id', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_born_report', 'marriage_certificate', 'only when the parents are formally married', 'parents_married', '{yes}'),
    ('visa_d1_tourism_1yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}'),
    ('visa_d1_tourism_2yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}'),
    ('visa_d1_tourism_5yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}'),
    ('visa_d2_business_1yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}'),
    ('visa_d2_business_2yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}'),
    ('other_lapor_lahir_under', 'sponsor_letter', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_lapor_lahir_under', 'sponsor_id', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_lapor_lahir_under', 'marriage_certificate', 'only when the parents are formally married', 'parents_married', '{yes}'),
    ('other_lapor_lahir_up', 'sponsor_letter', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_lapor_lahir_up', 'sponsor_id', 'only when the baby''s father or mother has a sponsor (penjamin)', 'parent_has_sponsor', '{yes}'),
    ('other_lapor_lahir_up', 'marriage_certificate', 'only when the parents are formally married', 'parents_married', '{yes}'),
    ('other_mutation_address_2_kanim', 'marriage_certificate', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_address_2_kanim', 'birth_certificate', 'only when the holder is a child on a family-unification stay permit', 'holder_permit_kind', '{family_child}'),
    ('other_mutation_address_2_kanim', 'family_member_passport', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_mutation_address_2_kanim', 'family_member_permit', 'only when the holder has a family-unification stay permit', 'holder_permit_kind', '{family_spouse,family_child,family_other}'),
    ('other_imta_rptka_only_12mo', 'companion_appointment_statement', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'worker_position', '{not_exempt}'),
    ('other_imta_rptka_only_12mo', 'training_commitment_statement', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'worker_position', '{not_exempt}'),
    ('other_imta_rptka_only_12mo', 'language_training_statement', 'only when the foreign worker is not a director or commissioner, head of a representative office, or foundation patron, board member or supervisor, and the work is not temporary', 'worker_position', '{not_exempt}'),
    ('visa_d2_business_5yr', 'family_card', 'only when the letter comes from an Indonesian spouse or parent', 'tie_letter_from', '{indonesian_family}')
) AS v(code, document_type, condition_text, key, answers)
JOIN practice_types pt ON pt.code = v.code
JOIN service_card_documents d ON d.practice_type_id = pt.id AND d.document_type = v.document_type
JOIN situation_questions sq ON sq.key = v.key
WHERE d.condition_text = v.condition_text
  AND d.source <> 'request'
ON CONFLICT (document_id, key) DO NOTHING;

-- === ROLLBACK ===
DROP TABLE practice_situation;
DROP TABLE service_card_document_conditions;
DROP TABLE situation_questions;
