-- depends: 413, 427, 441, 465
-- 466: tax questions on the live tax cards (spec BLOCK-3-TAX section 7.4, slice B3-1). 9 closed questions about the
-- case and, for 45 conditional rows of 21 tax cards, the answers under which each applies: 45 condition records, one
-- per row. 36 of them sit on the 18 monthly tiers (payroll on has_employees, the question 441 wrote; withholding slips
-- on customer_withheld_tax); 9 on the personal annual return, the BPJS Ketenagakerjaan registration and the NPWPD
-- registration. Data only: no table, column or constraint changes; no card, card row, slot or practice is written.
-- Resolved by practice_types.code, document_type and the row's live sentence (condition_text): a code, card or row
-- absent from a database, or a row whose sentence someone has changed, gets nothing and does not fail. A record is
-- written only where the row is active and not a reviewer's row (source = 'request'), and the question is active and
-- lists every answer; a record already on the same row and question is left as it is. The sentence stays the text
-- staff read. Answers are stored per practice (practice_situation); fact_of only labels a question.

-- Questions: one row per line, in display order; sort_order continues after 413 (1-13), 441 (14-19) and 465 (20-30).
INSERT INTO situation_questions (key, question, answers, fact_of, sort_order)
SELECT v.key, v.question, v.answers::jsonb, v.fact_of, v.sort_order
FROM (VALUES
    ('customer_withheld_tax', 'Did a customer withhold or collect income tax from a payment to the company in this period?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 31),
    ('employed_in_indonesia', 'Was the person employed in Indonesia during the tax year?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 32),
    ('registers_foreign_worker', 'Does this registration include a foreign worker employed in Indonesia for at least 6 months?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 33),
    ('registers_indonesian_worker', 'Does this registration include an Indonesian worker?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 34),
    ('owner_is_indonesian', 'Is the owner of the company Indonesian?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'company', 35),
    ('worker_had_bpjs_tk', 'Was any worker already a BPJS Ketenagakerjaan member through a previous employer?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 36),
    ('business_run_by', 'Is the business run by an individual owner, or through a PT or CV?', '[{"value": "individual", "label": "By an individual owner"}, {"value": "company", "label": "Through a PT or CV"}]', 'practice', 37),
    ('holds_business_licences', 'Does the business already hold licences?', '[{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]', 'practice', 38),
    ('npwpd_regency', 'In which regency is the business?', '[{"value": "gianyar", "label": "Gianyar"}, {"value": "badung", "label": "Badung"}, {"value": "denpasar", "label": "Denpasar"}, {"value": "other", "label": "Another regency"}]', 'practice', 39)
) AS v(key, question, answers, fact_of, sort_order)
ON CONFLICT (key) DO NOTHING;

-- Conditions: one row per line (card row, question), keyed by practice_types.code, document_type and the
-- live sentence. 45 lines on 45 rows.
INSERT INTO service_card_document_conditions (document_id, key, answers)
SELECT d.id, v.key, v.answers::text[]
FROM (VALUES
    ('tax_monthly_basic_0_50', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_0_50', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_50_100', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_50_100', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_100_150', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_100_150', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_150_200', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_150_200', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_200_250', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_200_250', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_250_300', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_250_300', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_300_350', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_300_350', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_350_400', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_350_400', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_basic_400_plus', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_basic_400_plus', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_0_50', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_0_50', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_50_100', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_50_100', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_100_150', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_100_150', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_150_200', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_150_200', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_200_250', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_200_250', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_250_300', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_250_300', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_300_350', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_300_350', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_350_400', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_350_400', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_monthly_bundled_400_plus', 'payroll_records', 'only when the company has employees', 'has_employees', '{yes}'),
    ('tax_monthly_bundled_400_plus', 'withholding_slip_received', 'only when a customer withheld or collected income tax from a payment to the company', 'customer_withheld_tax', '{yes}'),
    ('tax_annual_personal', 'employer_income_tax_slip', 'only when the person was employed in Indonesia during the tax year', 'employed_in_indonesia', '{yes}'),
    ('tax_bpjs_employee', 'employee_passport', 'only when a worker being registered is a foreign national employed in Indonesia for at least 6 months', 'registers_foreign_worker', '{yes}'),
    ('tax_bpjs_employee', 'worker_e_ktp', 'only when the company has an Indonesian worker to register', 'registers_indonesian_worker', '{yes}'),
    ('tax_bpjs_employee', 'owner_e_ktp', 'only when the owner of the company is Indonesian', 'owner_is_indonesian', '{yes}'),
    ('tax_bpjs_employee', 'family_card', 'only when the owner of the company is Indonesian', 'owner_is_indonesian', '{yes}'),
    ('tax_bpjs_employee', 'previous_bpjs_tk_member_number', 'only when an employee was already a BPJS Ketenagakerjaan member through a previous employer', 'worker_had_bpjs_tk', '{yes}'),
    ('tax_npwpd_registration', 'company_npwp', 'only when the business is run through a PT or CV and not by an individual owner', 'business_run_by', '{company}'),
    ('tax_npwpd_registration', 'business_permit_proof', 'only when the business already holds licences', 'holds_business_licences', '{yes}'),
    ('tax_npwpd_registration', 'signed_npwpd_registration_form', 'only when the business is in Gianyar, Badung or Denpasar regency', 'npwpd_regency', '{gianyar,badung,denpasar}')
) AS v(code, document_type, condition_text, key, answers)
JOIN practice_types pt ON pt.code = v.code
JOIN service_card_documents d ON d.practice_type_id = pt.id AND d.document_type = v.document_type
JOIN situation_questions sq ON sq.key = v.key
WHERE d.source <> 'request'
  AND d.condition_text = v.condition_text AND d.active
  AND sq.active
  AND v.answers::text[] <@ ARRAY(SELECT a.value ->> 'value' FROM jsonb_array_elements(sq.answers) AS a)
ON CONFLICT (document_id, key) DO NOTHING;

-- === ROLLBACK ===
-- Two parts, because has_employees is 441's. The 9 new keys go by key, as 465 does: the records that use them first
-- (they reference the questions), then the answers on those keys, then the 9 questions. Then only the 18 records this
-- migration wrote on has_employees, resolved as the forward half resolves them: key has_employees on the
-- payroll_records rows of the 18 monthly tier codes. The has_employees question and every answer on it stay. No card
-- row, slot or practice is touched.
DELETE FROM service_card_document_conditions WHERE key IN ('customer_withheld_tax', 'employed_in_indonesia', 'registers_foreign_worker', 'registers_indonesian_worker', 'owner_is_indonesian', 'worker_had_bpjs_tk', 'business_run_by', 'holds_business_licences', 'npwpd_regency');
DELETE FROM practice_situation WHERE key IN ('customer_withheld_tax', 'employed_in_indonesia', 'registers_foreign_worker', 'registers_indonesian_worker', 'owner_is_indonesian', 'worker_had_bpjs_tk', 'business_run_by', 'holds_business_licences', 'npwpd_regency');
DELETE FROM situation_questions WHERE key IN ('customer_withheld_tax', 'employed_in_indonesia', 'registers_foreign_worker', 'registers_indonesian_worker', 'owner_is_indonesian', 'worker_had_bpjs_tk', 'business_run_by', 'holds_business_licences', 'npwpd_regency');
DELETE FROM service_card_document_conditions c
USING service_card_documents d, practice_types pt
WHERE c.document_id = d.id
  AND d.practice_type_id = pt.id
  AND c.key = 'has_employees'
  AND d.document_type = 'payroll_records'
  AND pt.code IN ('tax_monthly_basic_0_50', 'tax_monthly_basic_50_100', 'tax_monthly_basic_100_150', 'tax_monthly_basic_150_200', 'tax_monthly_basic_200_250', 'tax_monthly_basic_250_300', 'tax_monthly_basic_300_350', 'tax_monthly_basic_350_400', 'tax_monthly_basic_400_plus', 'tax_monthly_bundled_0_50', 'tax_monthly_bundled_50_100', 'tax_monthly_bundled_100_150', 'tax_monthly_bundled_150_200', 'tax_monthly_bundled_200_250', 'tax_monthly_bundled_250_300', 'tax_monthly_bundled_300_350', 'tax_monthly_bundled_350_400', 'tax_monthly_bundled_400_plus');
