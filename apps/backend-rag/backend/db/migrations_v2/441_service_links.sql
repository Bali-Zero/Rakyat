-- depends: 413
-- 441: what a practice leads to (spec CROSS-BLOCK-DIMENSIONS section 4, slice D5a). A link says that a
-- practice of one service may lead to another service. It joins two GROUPS of practice types, because
-- the catalogue sells one service as several types (the same permit applied for from abroad or in
-- Indonesia, the dependent permit for one or two years); a single-type service is a group of one, and a
-- type can be in more than one group. A link can carry conditions: a closed question of
-- situation_questions and the answers under which the link applies, several conditions on one link all
-- have to hold. Four new tables: the groups, their members, the links and the conditions of a link.
-- The content is the list compiled from the house knowledge and fact-checked by another model family on
-- 2026-12-02: six new questions about the company or the case, 15 groups, 17 links. Members are resolved
-- by practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- No existing table is altered; a link is shown to a consultant as a one-click suggestion, never as a
-- step of every practice.

CREATE TABLE service_groups (
    key varchar(40) PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]{1,39}$'),
    label text NOT NULL CHECK (btrim(label) <> '')
);

CREATE TABLE service_group_members (
    group_key varchar(40) NOT NULL REFERENCES service_groups(key) ON DELETE CASCADE,
    practice_type_id integer NOT NULL REFERENCES practice_types(id) ON DELETE CASCADE,
    PRIMARY KEY (group_key, practice_type_id)
);

CREATE INDEX service_group_members_type_idx ON service_group_members (practice_type_id);

CREATE TABLE service_links (
    id bigserial PRIMARY KEY,
    from_group varchar(40) NOT NULL REFERENCES service_groups(key),
    to_group varchar(40) NOT NULL REFERENCES service_groups(key),
    one_per text NOT NULL CHECK (one_per IN ('case', 'person', 'period')),
    period text CHECK (period IN ('month', 'quarter', 'year')),
    earliest text,
    needs_document_type varchar(50),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    source text NOT NULL CHECK (source IN ('official', 'house')),
    sort_order integer NOT NULL,
    active boolean NOT NULL DEFAULT true,
    UNIQUE (from_group, to_group),
    CHECK (from_group <> to_group),
    CHECK ((one_per = 'period') = (period IS NOT NULL))
);

CREATE TABLE service_link_conditions (
    link_id bigint NOT NULL REFERENCES service_links(id) ON DELETE CASCADE,
    key varchar(40) NOT NULL REFERENCES situation_questions(key),
    answers text[] NOT NULL CHECK (cardinality(answers) >= 1),
    PRIMARY KEY (link_id, key)
);

-- Read-only consumers see the new tables; guarded as in 396 and 413.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') THEN
        GRANT SELECT ON TABLE service_groups, service_group_members, service_links,
            service_link_conditions TO nuzantara_readonly;
    END IF;
END $$;

-- Questions: the six that the conditions use, after the thirteen of 413; sort_order 14 to 19.
INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
SELECT v.key, v.question, v.answers::jsonb, v.fact_of, v.sort_order
FROM (VALUES
    ('foreign_shareholder_stays', 'Will a foreign shareholder of the company live in Indonesia?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'company', 14),
    ('runs_food_outlet', 'Does the business run a restaurant, a café or a catering service?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'company', 15),
    ('sells_alcohol', 'Will the business sell alcoholic drinks to be drunk on its premises?', '[{"value": "no", "label": "No"}, {"value": "class_a", "label": "Yes, class A only"}, {"value": "class_bc", "label": "Yes, classes B and C"}, {"value": "all", "label": "Yes, classes A, B and C"}]', 'company', 16),
    ('hosts_guests', 'Does the business operate a villa, guest house or hotel that hosts paying guests overnight?', '[{"value": "no", "label": "No"}, {"value": "villa", "label": "Yes, a villa or guest house"}, {"value": "hotel", "label": "Yes, a hotel"}, {"value": "both", "label": "Yes, both a villa or guest house and a hotel"}]', 'company', 17),
    ('has_employees', 'Does the company employ staff?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'company', 18),
    ('brings_family', 'Does the permit holder bring family members to Indonesia?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'person', 19)
) AS v(key, question, answers, fact_of, sort_order)
ON CONFLICT (key) DO NOTHING;

-- Groups: 15, each with the label the consultant reads.
INSERT INTO service_groups (key, label) VALUES
    ('company_setup', 'Company set-up (PT PMA)'),
    ('investor_permit', 'Investor permit (KITAS)'),
    ('work_permit', 'Work permit (KITAS)'),
    ('dependent_permit', 'Dependent permit (KITAS)'),
    ('hygiene_certificate', 'Hygiene certificate (SLHS)'),
    ('villa_certificate', 'Health-fitness certificate of a villa (SLS)'),
    ('hotel_certificate', 'Health-fitness certificate of a hotel (SLS)'),
    ('alcohol_licence_a', 'Alcohol licence, class A'),
    ('alcohol_licence_bc', 'Alcohol licence, classes B and C'),
    ('regional_tax_registration', 'Regional tax registration (NPWPD)'),
    ('social_security_registration', 'Social security registration (BPJS)'),
    ('investment_report', 'Investment activity report (LKPM)'),
    ('annual_company_tax', 'Annual company tax'),
    ('monthly_tax', 'Monthly tax'),
    ('personal_tax_number', 'Personal tax number (NPWP)');

-- Members: by practice_types.code; a code that is absent from a database inserts nothing.
INSERT INTO service_group_members (group_key, practice_type_id)
SELECT v.group_key, pt.id
FROM (VALUES
    ('company_setup', 'company_pt_pma'),
    ('investor_permit', 'kitas_investor_2yr_offshore'),
    ('investor_permit', 'kitas_investor_2yr_onshore'),
    ('work_permit', 'kitas_working_offshore'),
    ('work_permit', 'kitas_working_onshore'),
    ('dependent_permit', 'kitas_dependent_1yr_offshore'),
    ('dependent_permit', 'kitas_dependent_1yr_onshore'),
    ('dependent_permit', 'kitas_dependent_2yr_offshore'),
    ('dependent_permit', 'kitas_dependent_2yr_onshore'),
    ('hygiene_certificate', 'company_slhs'),
    ('villa_certificate', 'company_sls_villa'),
    ('hotel_certificate', 'company_sls_hotel'),
    ('alcohol_licence_a', 'company_alcohol_a'),
    ('alcohol_licence_bc', 'company_alcohol_bc'),
    ('regional_tax_registration', 'tax_npwpd_registration'),
    ('social_security_registration', 'tax_bpjs_employee'),
    ('investment_report', 'tax_lkpm_yearly'),
    ('annual_company_tax', 'tax_annual_company'),
    ('annual_company_tax', 'tax_annual_company_zero'),
    ('annual_company_tax', 'tax_annual_reporting'),
    ('annual_company_tax', 'tax_annual_pkg_a'),
    ('annual_company_tax', 'tax_annual_pkg_b'),
    ('annual_company_tax', 'tax_annual_pkg_c'),
    ('annual_company_tax', 'tax_annual_pkg_d'),
    ('monthly_tax', 'tax_monthly_basic_0_50'),
    ('monthly_tax', 'tax_monthly_basic_50_100'),
    ('monthly_tax', 'tax_monthly_basic_100_150'),
    ('monthly_tax', 'tax_monthly_basic_150_200'),
    ('monthly_tax', 'tax_monthly_basic_200_250'),
    ('monthly_tax', 'tax_monthly_basic_250_300'),
    ('monthly_tax', 'tax_monthly_basic_300_350'),
    ('monthly_tax', 'tax_monthly_basic_350_400'),
    ('monthly_tax', 'tax_monthly_basic_400_plus'),
    ('monthly_tax', 'tax_monthly_bundled_0_50'),
    ('monthly_tax', 'tax_monthly_bundled_50_100'),
    ('monthly_tax', 'tax_monthly_bundled_100_150'),
    ('monthly_tax', 'tax_monthly_bundled_150_200'),
    ('monthly_tax', 'tax_monthly_bundled_200_250'),
    ('monthly_tax', 'tax_monthly_bundled_250_300'),
    ('monthly_tax', 'tax_monthly_bundled_300_350'),
    ('monthly_tax', 'tax_monthly_bundled_350_400'),
    ('monthly_tax', 'tax_monthly_bundled_400_plus'),
    ('personal_tax_number', 'tax_npwp_personal_coretax')
) AS v(group_key, code)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (group_key, practice_type_id) DO NOTHING;

-- Links: 17, sort_order is the number of the row (L1 is 1, L14 is 14).
INSERT INTO service_links (from_group, to_group, one_per, period, earliest, needs_document_type, reason, source, sort_order)
VALUES
    ('company_setup', 'investor_permit', 'person', NULL, 'After the ministry''s decree approving the company', 'establishment_decree', 'For a foreign shareholder who will live in Indonesia and personally holds shares worth at least IDR 10 billion registered with the investment ministry: the stay permit tied to those shares.', 'official', 1),
    ('company_setup', 'hygiene_certificate', 'case', NULL, 'After the business number (NIB)', 'company_nib', 'For a restaurant, a café or a catering service: the hygiene certificate (SLHS) of the premises; a micro café may qualify with the HSP label instead. The kitchen of a villa or hotel that holds the health-fitness certificate (SLS) under the same management and at the same location does not need it.', 'official', 2),
    ('company_setup', 'villa_certificate', 'case', NULL, 'After the business number (NIB)', 'company_nib', 'Consider the accommodation''s health-fitness certificate (SLS). The quoted official requirement covers villas (KBLI 55203); confirm applicability for a guest house.', 'official', 3),
    ('company_setup', 'hotel_certificate', 'case', NULL, 'After the business number (NIB)', 'company_nib', 'Consider the hotel''s health-fitness certificate (SLS). The quoted official requirement covers two-star hotels (KBLI 55104); confirm applicability for other hotel classes.', 'official', 4),
    ('company_setup', 'alcohol_licence_bc', 'case', NULL, 'After the business number (NIB)', 'company_nib', 'For a business that sells class B and C alcoholic drinks to be drunk on its premises.', 'house', 5),
    ('company_setup', 'alcohol_licence_a', 'case', NULL, NULL, NULL, 'For a business that sells class A alcoholic drinks to be drunk on its premises: a practice of its own, separate from classes B and C.', 'house', 6),
    ('company_setup', 'regional_tax_registration', 'case', NULL, 'After the business number (NIB)', NULL, 'For a restaurant, a café or a catering service: the regional tax registration (NPWPD).', 'official', 7),
    ('company_setup', 'social_security_registration', 'case', NULL, 'When the first employee starts', NULL, 'For a company that employs staff: the registration with BPJS.', 'house', 8),
    ('company_setup', 'investment_report', 'period', 'year', NULL, NULL, 'The company''s investment activity report (LKPM), sold here as a yearly report; the regulation sets every six months for a small business and every quarter for a medium or large one (Permen BKPM 5/2025 Pasal 286).', 'official', 9),
    ('company_setup', 'annual_company_tax', 'period', 'year', NULL, NULL, 'The company''s annual tax return.', 'house', 10),
    ('company_setup', 'monthly_tax', 'case', NULL, NULL, NULL, 'The company''s monthly tax reporting.', 'house', 11),
    ('villa_certificate', 'regional_tax_registration', 'case', NULL, NULL, NULL, 'For accommodation rented to guests: the regional tax registration (NPWPD).', 'official', 14),
    ('hotel_certificate', 'regional_tax_registration', 'case', NULL, NULL, NULL, 'For accommodation rented to guests: the regional tax registration (NPWPD).', 'official', 15),
    ('investor_permit', 'dependent_permit', 'person', NULL, 'For an offshore dependent application, once the holder''s limited-stay visa or stay permit is issued; for an onshore application, once the holder''s stay permit is issued.', 'family_member_permit', 'For the family members who join the permit holder.', 'house', 16),
    ('investor_permit', 'personal_tax_number', 'person', NULL, 'Once the permit is issued', 'current_stay_permit', 'A personal tax number (NPWP) for the permit holder.', 'house', 17),
    ('work_permit', 'dependent_permit', 'person', NULL, 'For an offshore dependent application, once the holder''s limited-stay visa or stay permit is issued; for an onshore application, once the holder''s stay permit is issued.', 'family_member_permit', 'For the family members who join the permit holder.', 'house', 18),
    ('work_permit', 'personal_tax_number', 'person', NULL, 'Once the permit is issued', 'current_stay_permit', 'A personal tax number (NPWP) for the permit holder.', 'house', 19);

-- Conditions: by the two group keys of the link and the question; all the conditions of a link must hold.
INSERT INTO service_link_conditions (link_id, key, answers)
SELECT l.id, v.key, v.answers::text[]
FROM (VALUES
    ('company_setup', 'investor_permit', 'foreign_shareholder_stays', '{yes}'),
    ('company_setup', 'hygiene_certificate', 'runs_food_outlet', '{yes}'),
    ('company_setup', 'villa_certificate', 'hosts_guests', '{villa,both}'),
    ('company_setup', 'hotel_certificate', 'hosts_guests', '{hotel,both}'),
    ('company_setup', 'alcohol_licence_bc', 'sells_alcohol', '{class_bc,all}'),
    ('company_setup', 'alcohol_licence_a', 'sells_alcohol', '{class_a,all}'),
    ('company_setup', 'regional_tax_registration', 'runs_food_outlet', '{yes}'),
    ('company_setup', 'social_security_registration', 'has_employees', '{yes}'),
    ('investor_permit', 'dependent_permit', 'brings_family', '{yes}'),
    ('work_permit', 'dependent_permit', 'brings_family', '{yes}')
) AS v(from_group, to_group, key, answers)
JOIN service_links l ON l.from_group = v.from_group AND l.to_group = v.to_group;

-- === ROLLBACK ===
DROP TABLE service_link_conditions;
DROP TABLE service_links;
DROP TABLE service_group_members;
DROP TABLE service_groups;
DELETE FROM practice_situation WHERE key IN ('foreign_shareholder_stays', 'runs_food_outlet', 'sells_alcohol', 'hosts_guests', 'has_employees', 'brings_family');
DELETE FROM situation_questions WHERE key IN ('foreign_shareholder_stays', 'runs_food_outlet', 'sells_alcohol', 'hosts_guests', 'has_employees', 'brings_family');
