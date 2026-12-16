-- depends: 474
-- 477: the virtual office is suggested only for a suitable activity and address (spec BLOCK-2-COMPANY section 6.0, slice
-- B2-6, the condition its fact check asked for). Data only: no table, column or constraint changes and no existing row is
-- changed. Four new rows: the questions setup_activity_scope and setup_address_area and one condition each on the link of
-- 474, company set-up -> virtual office. All the conditions of a link must hold, so the link now needs three confirmed
-- answers: no premises of its own, only services, technology, consulting or similar, an address outside Bali.
-- Why these answers: the house sources accept a virtual office for those activities and refuse it for manufacturing; they
-- give no rule for the others. They do not agree on virtual offices for a PT PMA in Bali and no rule was verified, so the
-- suggestion does not appear there. An answer nobody has confirmed suggests nothing. The reason of the link is unchanged.
-- All or nothing: without the link of 474 nothing is written, nothing fails and a notice says so. Where both questions
-- and both conditions are already exactly as below, a run has already written them: nothing to do. Where a question
-- exists in any other shape, someone wrote it by hand: the migration FAILS and writes nothing, so that the rollback never
-- takes rows this file did not write (a hand copy identical in every column, conditions included, cannot be told apart).
-- Rollback limits: it runs before the rollback of 474, and only where both questions and both conditions are still as
-- written below, every column: a row someone changed by hand afterwards is left as it is, and so is the rest. The answers
-- given to the two questions go with them: no other link or card uses them. A later migration that uses one of them is
-- rolled back first: until then this half fails on the foreign key and writes nothing.

DO $$
DECLARE
    office_link bigint;
BEGIN
    SELECT id INTO office_link FROM service_links WHERE from_group = 'company_setup' AND to_group = 'virtual_office';
    IF office_link IS NULL THEN
        RAISE NOTICE '477: no link from company_setup to virtual_office: nothing written';
        RETURN;
    END IF;
    IF EXISTS (SELECT 1 FROM situation_questions WHERE key IN ('setup_activity_scope', 'setup_address_area')) THEN
        IF (SELECT count(*) FROM situation_questions
            WHERE active AND fact_of = 'practice'
              AND ((key = 'setup_activity_scope' AND sort_order = 41 AND question = 'Which activities will the company carry out?'
                    AND answers = '[{"value": "services_only", "label": "Only services, technology, consulting or similar"}, {"value": "other", "label": "Other activities, manufacturing included"}]'::jsonb)
                OR (key = 'setup_address_area' AND sort_order = 42 AND question = 'Where will the company''s registered address be?'
                    AND answers = '[{"value": "bali", "label": "In Bali"}, {"value": "outside_bali", "label": "Outside Bali"}]'::jsonb))) < 2
           OR (SELECT count(*) FROM service_link_conditions c
               JOIN service_links l ON l.id = c.link_id
               WHERE l.from_group = 'company_setup' AND l.to_group = 'virtual_office'
                 AND ((c.key = 'setup_activity_scope' AND c.answers = '{services_only}')
                      OR (c.key = 'setup_address_area' AND c.answers = '{outside_bali}'))) < 2 THEN
            RAISE EXCEPTION '477: the question setup_activity_scope or setup_address_area already exists, written by hand: nothing written';
        END IF;
        RAISE NOTICE '477: already written: nothing to do';
        RETURN;
    END IF;

    INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
    VALUES
        ('setup_activity_scope', 'Which activities will the company carry out?', '[{"value": "services_only", "label": "Only services, technology, consulting or similar"}, {"value": "other", "label": "Other activities, manufacturing included"}]', 'practice', 41),
        ('setup_address_area', 'Where will the company''s registered address be?', '[{"value": "bali", "label": "In Bali"}, {"value": "outside_bali", "label": "Outside Bali"}]', 'practice', 42);

    INSERT INTO service_link_conditions (link_id, key, answers)
    VALUES
        (office_link, 'setup_activity_scope', '{services_only}'),
        (office_link, 'setup_address_area', '{outside_bali}');
END $$;

-- === ROLLBACK ===
DO $$
BEGIN
    IF (SELECT count(*) FROM situation_questions
        WHERE active AND fact_of = 'practice'
          AND ((key = 'setup_activity_scope' AND sort_order = 41 AND question = 'Which activities will the company carry out?'
                AND answers = '[{"value": "services_only", "label": "Only services, technology, consulting or similar"}, {"value": "other", "label": "Other activities, manufacturing included"}]'::jsonb)
            OR (key = 'setup_address_area' AND sort_order = 42 AND question = 'Where will the company''s registered address be?'
                AND answers = '[{"value": "bali", "label": "In Bali"}, {"value": "outside_bali", "label": "Outside Bali"}]'::jsonb))) < 2
       OR (SELECT count(*) FROM service_link_conditions c
           JOIN service_links l ON l.id = c.link_id
           WHERE l.from_group = 'company_setup' AND l.to_group = 'virtual_office'
             AND ((c.key = 'setup_activity_scope' AND c.answers = '{services_only}')
                  OR (c.key = 'setup_address_area' AND c.answers = '{outside_bali}'))) < 2 THEN
        RETURN;
    END IF;
    DELETE FROM service_link_conditions c
    USING service_links l
    WHERE l.id = c.link_id AND l.from_group = 'company_setup' AND l.to_group = 'virtual_office'
      AND c.key IN ('setup_activity_scope', 'setup_address_area');
    DELETE FROM practice_situation WHERE key IN ('setup_activity_scope', 'setup_address_area');
    DELETE FROM situation_questions WHERE key IN ('setup_activity_scope', 'setup_address_area');
END $$;
