-- depends: 477
-- 478: the virtual office is also suggested for an address in Bali, once a person confirms that OSS accepts the
-- activity at that address (spec BLOCK-2-COMPANY section 6.0, slice B2-6, rule B chosen by the owner on 2026-12-13).
-- Data only: no table, column or constraint changes. One new question, setup_address_oss, carries the address and
-- the OSS check together, because all the conditions of a link must hold and only the answers of ONE condition are
-- alternatives: "outside Bali" or "in Bali, confirmed with OSS that it accepts these activities at this address" (the
-- third answer, "in Bali, OSS acceptance not confirmed", covers a check not made and a refusal). It keeps the wording
-- of 477's address question, which it takes over, and its condition replaces the address condition of 477 on the
-- link company set-up -> virtual office. Outside Bali nothing changes; in Bali
-- without that confirmation, or where the address is not known, the suggestion does not appear. The premises and
-- activity conditions, the link and its reason, 477's question setup_address_area (asked by no condition from now
-- on, so inert) and every answer, practice, decision and opening are not touched.
-- All or nothing: without the link of 474 nothing is written, nothing fails and a notice says so. Where the question
-- and the condition below are already there and 477's address condition is gone, a run has already written them:
-- nothing to do. Where the question is exactly as below but its condition is missing (a rollback kept an answered
-- question), only the conditions are swapped. Where the question or its condition exists in any other shape, or
-- 477's address condition is not exactly as 477 wrote it, someone changed the catalogue by hand: the migration
-- FAILS and writes nothing.
-- Rollback limits: it runs before the rollback of 477, whose guard stops while the address condition is gone. It
-- acts only where the question and the condition are still as written below, no other link or card uses the question
-- and 477's address question is still exactly as 477 wrote it: it puts back 477's address condition and removes
-- this condition; the question goes only when no practice answered it, otherwise it stays, inert, with its answers. An answer given to setup_address_area before this migration
-- decides nothing afterwards: the practice answers the new question. A rollback of 474 on an unused link cascades
-- this condition away, as it does 477's.

DO $$
DECLARE
    office_link bigint;
    ours_question boolean;
    ours_condition boolean;
BEGIN
    SELECT id INTO office_link FROM service_links WHERE from_group = 'company_setup' AND to_group = 'virtual_office';
    IF office_link IS NULL THEN
        RAISE NOTICE '478: no link from company_setup to virtual_office: nothing written';
        RETURN;
    END IF;

    ours_question := EXISTS (
        SELECT 1 FROM situation_questions
        WHERE key = 'setup_address_oss' AND active AND fact_of = 'practice' AND sort_order = 43
          AND question = 'Where will the company''s registered address be?'
          AND answers = '[{"value": "outside_bali", "label": "Outside Bali"}, {"value": "bali_oss_accepted", "label": "In Bali, confirmed with OSS that it accepts these activities at this address"}, {"value": "bali", "label": "In Bali, OSS acceptance not confirmed"}]'::jsonb);
    ours_condition := EXISTS (
        SELECT 1 FROM service_link_conditions
        WHERE link_id = office_link AND key = 'setup_address_oss' AND answers = '{outside_bali,bali_oss_accepted}');

    IF ours_question AND ours_condition
       AND NOT EXISTS (SELECT 1 FROM service_link_conditions WHERE link_id = office_link AND key = 'setup_address_area') THEN
        RAISE NOTICE '478: already written: nothing to do';
        RETURN;
    END IF;

    IF (EXISTS (SELECT 1 FROM situation_questions WHERE key = 'setup_address_oss') AND NOT ours_question)
       OR EXISTS (SELECT 1 FROM service_link_conditions WHERE key = 'setup_address_oss')
       OR NOT EXISTS (SELECT 1 FROM service_link_conditions
                      WHERE link_id = office_link AND key = 'setup_address_area' AND answers = '{outside_bali}') THEN
        RAISE EXCEPTION '478: the question setup_address_oss, its condition or the address condition of 477 was changed by hand: nothing written';
    END IF;

    IF NOT ours_question THEN
        INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
        VALUES ('setup_address_oss', 'Where will the company''s registered address be?', '[{"value": "outside_bali", "label": "Outside Bali"}, {"value": "bali_oss_accepted", "label": "In Bali, confirmed with OSS that it accepts these activities at this address"}, {"value": "bali", "label": "In Bali, OSS acceptance not confirmed"}]', 'practice', 43);
    END IF;

    DELETE FROM service_link_conditions WHERE link_id = office_link AND key = 'setup_address_area';
    INSERT INTO service_link_conditions (link_id, key, answers) VALUES (office_link, 'setup_address_oss', '{outside_bali,bali_oss_accepted}');
END $$;

-- === ROLLBACK ===
DO $$
DECLARE
    office_link bigint;
BEGIN
    SELECT id INTO office_link FROM service_links WHERE from_group = 'company_setup' AND to_group = 'virtual_office';
    IF office_link IS NULL
       OR NOT EXISTS (
           SELECT 1 FROM situation_questions
           WHERE key = 'setup_address_oss' AND active AND fact_of = 'practice' AND sort_order = 43
             AND question = 'Where will the company''s registered address be?'
             AND answers = '[{"value": "outside_bali", "label": "Outside Bali"}, {"value": "bali_oss_accepted", "label": "In Bali, confirmed with OSS that it accepts these activities at this address"}, {"value": "bali", "label": "In Bali, OSS acceptance not confirmed"}]'::jsonb)
       OR NOT EXISTS (
           SELECT 1 FROM service_link_conditions
           WHERE link_id = office_link AND key = 'setup_address_oss' AND answers = '{outside_bali,bali_oss_accepted}')
       OR (SELECT count(*) FROM service_link_conditions WHERE key = 'setup_address_oss') <> 1
       OR EXISTS (SELECT 1 FROM service_card_document_conditions WHERE key = 'setup_address_oss')
       OR EXISTS (SELECT 1 FROM service_link_conditions WHERE link_id = office_link AND key = 'setup_address_area')
       OR NOT EXISTS (
           SELECT 1 FROM situation_questions
           WHERE key = 'setup_address_area' AND active AND fact_of = 'practice' AND sort_order = 42
             AND question = 'Where will the company''s registered address be?'
             AND answers = '[{"value": "bali", "label": "In Bali"}, {"value": "outside_bali", "label": "Outside Bali"}]'::jsonb) THEN
        RETURN;
    END IF;
    DELETE FROM service_link_conditions WHERE link_id = office_link AND key = 'setup_address_oss';
    INSERT INTO service_link_conditions (link_id, key, answers) VALUES (office_link, 'setup_address_area', '{outside_bali}');
    IF NOT EXISTS (SELECT 1 FROM practice_situation WHERE key = 'setup_address_oss') THEN
        DELETE FROM situation_questions WHERE key = 'setup_address_oss';
    END IF;
END $$;
