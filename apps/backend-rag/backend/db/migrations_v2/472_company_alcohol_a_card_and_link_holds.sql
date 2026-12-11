-- depends: 414, 426, 441
-- 472: holds and the class A card (spec BLOCK-2-COMPANY section 6.0, slice B2-2). Data only: no table, column or
-- constraint changes. Part 1 switches off the links set-up -> villa certificate and set-up -> hotel certificate
-- (a link is switched off, never deleted: 443). Part 2 gives company_alcohol_a an active card with three rows, each
-- equal to the live row of the same key on company_alcohol_bc (414, 426): no new wording. The card is written only
-- while the code and the B+C card exist, no card exists for the code yet, and all three B+C rows still hold the words
-- below; otherwise nothing is written and nothing fails, and class A keeps seeding its legacy list.
-- Rollback limits: (a) a link switched off by hand before the forward half and still holding the listed reason is
-- switched on again; a link whose reason someone reworded stays off. (b) the card goes only while it holds exactly
-- the three rows as written, created_by 'migration_472', and nothing else; a card someone extended stays. Practices
-- created from the card keep the slots they have.

UPDATE service_links
SET active = false
WHERE active
  AND (from_group, to_group) IN (('company_setup', 'villa_certificate'), ('company_setup', 'hotel_certificate'));

DO $$
DECLARE
    a_id integer;
    bc_id integer;
    written integer;
BEGIN
    SELECT id INTO a_id FROM practice_types WHERE code = 'company_alcohol_a';
    SELECT id INTO bc_id FROM practice_types WHERE code = 'company_alcohol_bc';
    IF a_id IS NULL OR bc_id IS NULL OR EXISTS (SELECT 1 FROM service_cards WHERE practice_type_id = a_id) THEN
        RETURN;
    END IF;
    INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
    VALUES (a_id, 'company', NULL, 'new', true, 'migration_472');
    INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                        condition_text, reuse, source, sort_order, active, created_by)
    SELECT a_id, v.document_type, v.label, v.client_text, v.provider, NULL, v.reuse, v.source, v.sort_order,
           true, 'migration_472'
    FROM (VALUES
        ('alcohol_distributor_appointment_letter', 'Appointment letter from a Distributor or Sub-Distributor', 'A letter from a registered alcohol Distributor or Sub-Distributor, naming your company as its direct seller.', 'client', 'fresh', 'official', 1),
        ('company_nib', 'Company NIB', 'The business identification number certificate (NIB) of your company, issued through the government''s online licensing system (OSS).', 'client', 'client_file', 'house', 2),
        ('sertifikat_standar', 'Standard Certificate (Sertifikat Standar)', 'Your company''s Standard Certificate (Sertifikat Standar) for the business activity covered by this application.', 'client', 'client_file', 'house', 3)
    ) AS v(document_type, label, client_text, provider, reuse, source, sort_order)
    JOIN service_card_documents b ON b.practice_type_id = bc_id AND b.document_type = v.document_type
    WHERE b.active AND b.condition_text IS NULL AND b.label = v.label AND b.client_text = v.client_text
      AND b.provider = v.provider AND b.reuse = v.reuse AND b.source = v.source;
    GET DIAGNOSTICS written = ROW_COUNT;
    IF written <> 3 THEN
        DELETE FROM service_cards WHERE practice_type_id = a_id;
        RAISE NOTICE '472: the live company_alcohol_bc rows differ from the expected words (% of 3 matched): no class A card written', written;
    END IF;
END $$;

-- === ROLLBACK ===
DO $$
DECLARE
    a_id integer;
BEGIN
    SELECT id INTO a_id FROM practice_types WHERE code = 'company_alcohol_a';
    IF a_id IS NOT NULL
       AND EXISTS (SELECT 1 FROM service_cards WHERE practice_type_id = a_id AND active AND updated_by = 'migration_472')
       AND (SELECT count(*) FROM service_card_documents WHERE practice_type_id = a_id) = 3
       AND (SELECT count(*) FROM service_card_documents d JOIN (VALUES
                ('alcohol_distributor_appointment_letter', 'Appointment letter from a Distributor or Sub-Distributor', 'A letter from a registered alcohol Distributor or Sub-Distributor, naming your company as its direct seller.', 'client', 'fresh', 'official', 1),
                ('company_nib', 'Company NIB', 'The business identification number certificate (NIB) of your company, issued through the government''s online licensing system (OSS).', 'client', 'client_file', 'house', 2),
                ('sertifikat_standar', 'Standard Certificate (Sertifikat Standar)', 'Your company''s Standard Certificate (Sertifikat Standar) for the business activity covered by this application.', 'client', 'client_file', 'house', 3)
            ) AS v(document_type, label, client_text, provider, reuse, source, sort_order)
            ON v.document_type = d.document_type
            WHERE d.practice_type_id = a_id AND d.created_by = 'migration_472' AND d.active AND d.condition_text IS NULL
              AND d.label = v.label AND d.client_text = v.client_text AND d.provider = v.provider
              AND d.reuse = v.reuse AND d.source = v.source AND d.sort_order = v.sort_order) = 3
    THEN
        DELETE FROM service_cards WHERE practice_type_id = a_id;
    END IF;
END $$;

UPDATE service_links
SET active = true
WHERE NOT active
  AND (from_group, to_group, reason) IN (
      ('company_setup', 'villa_certificate', 'Consider the accommodation''s health-fitness certificate (SLS). The quoted official requirement covers villas (KBLI 55203); confirm applicability for a guest house.'),
      ('company_setup', 'hotel_certificate', 'Consider the hotel''s health-fitness certificate (SLS). The quoted official requirement covers two-star hotels (KBLI 55104); confirm applicability for other hotel classes.'));
