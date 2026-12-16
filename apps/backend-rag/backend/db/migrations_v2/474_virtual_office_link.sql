-- depends: 413, 441, 442, 443
-- 474: a company set-up leads to the virtual office (spec BLOCK-2-COMPANY section 6.0, slice B2-6). Data only: no
-- table, column or constraint changes and no existing row is changed. Five new rows: the question
-- has_own_premises, the group virtual_office with its one member, the link set-up -> virtual office and its
-- condition (shown only when the confirmed answer is "no"). House source: the price list entry "Virtual Office"
-- ("Only for clients without their own commercial premises."). The reason carries the limit the fact check asked for:
-- the house sources do not agree on virtual offices for a PT PMA in Bali, so a person checks before proposing one.
-- All or nothing: where the question or the group already exists, someone wrote it by hand: nothing is written,
-- nothing fails and a notice says so. The member is resolved by practice_types.code: a database without the code
-- gets no member, and the read leaves out a link whose target group holds no active type.
-- Rollback limits: a link that a practice has used (a decision of 442 or an opening of 443) is switched off, never
-- deleted, and then the question, the group and the answers stay too. A link whose reason someone reworded is left
-- as it is. Where nothing used it, the answers given to the question go with it. After the rollback of a used link a
-- new forward half writes nothing: the link is switched on again by hand. A later migration that uses the question or
-- the group is rolled back first: until then this half fails on the foreign key and writes nothing.

DO $$
DECLARE
    new_link bigint;
BEGIN
    IF EXISTS (SELECT 1 FROM situation_questions WHERE key = 'has_own_premises')
       OR EXISTS (SELECT 1 FROM service_groups WHERE key = 'virtual_office') THEN
        RAISE NOTICE '474: the question has_own_premises or the group virtual_office already exists: nothing written';
        RETURN;
    END IF;

    INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
    VALUES ('has_own_premises', 'Will the company operate from physical commercial premises, owned or rented, including shared premises, rather than a virtual office?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 40);

    INSERT INTO service_groups (key, label) VALUES ('virtual_office', 'Virtual office');

    INSERT INTO service_group_members (group_key, practice_type_id)
    SELECT 'virtual_office', id FROM practice_types WHERE code = 'company_virtual_office';

    INSERT INTO service_links (from_group, to_group, one_per, period, earliest, needs_document_type, reason, source, sort_order)
    VALUES ('company_setup', 'virtual_office', 'case', NULL, NULL, NULL, 'For a company without dedicated commercial premises: a virtual office address for its registration and correspondence. Propose it only after checking the activity and the address with OSS: the governor of Bali has asked to close PT PMA licensing at virtual offices in Bali (letter of 28 January 2026), and manufacturing needs physical premises with suitable zoning.', 'house', 20)
    RETURNING id INTO new_link;

    INSERT INTO service_link_conditions (link_id, key, answers) VALUES (new_link, 'has_own_premises', '{no}');
END $$;

-- === ROLLBACK ===
DO $$
DECLARE
    old_link bigint;
BEGIN
    SELECT id INTO old_link
    FROM service_links
    WHERE from_group = 'company_setup' AND to_group = 'virtual_office'
      AND reason = 'For a company without dedicated commercial premises: a virtual office address for its registration and correspondence. Propose it only after checking the activity and the address with OSS: the governor of Bali has asked to close PT PMA licensing at virtual offices in Bali (letter of 28 January 2026), and manufacturing needs physical premises with suitable zoning.';
    IF old_link IS NULL THEN
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM practice_link_decisions WHERE link_id = old_link)
       OR EXISTS (SELECT 1 FROM practice_link_openings WHERE link_id = old_link) THEN
        UPDATE service_links SET active = false WHERE id = old_link;
        RETURN;
    END IF;
    DELETE FROM service_links WHERE id = old_link;
    DELETE FROM service_groups WHERE key = 'virtual_office';
    DELETE FROM practice_situation WHERE key = 'has_own_premises';
    DELETE FROM situation_questions WHERE key = 'has_own_premises';
END $$;
