-- depends: 396
-- 427: service cards, tax round 3, in two parts, resolved by practice_types.code only (a code that is
-- absent from a database changes nothing and does not fail). Data only: no table, column or constraint
-- changes. The list is the one reviewed on 2026-12-01 (sha256 017c1dd8234870b33136b64bea26c4ed523bc3d4be1c0d119e219ad5cdf8ad63).
-- Part 1, 24 new cards of the tax block, all active, 115 rows of which 52 are asked of every
-- client and 63 are one-click offers (free-text condition only, no structured condition): the NPWPD
-- registration, the personal NPWP with a KITAS and without one, the BPJS Ketenagakerjaan employer
-- registration, the yearly LKPM report, the personal annual return, and two lists written once and given to
-- nine tiers each: the monthly tax service "basic" (the same four rows on every tier) and "bundled" (the
-- same six rows on every tier). The four inactive legacy tiers get no card, and the live card of the annual
-- corporate return (migration 417) is not touched. A card that already exists for a code is left as it is,
-- with its documents: the list is written only on a card this migration creates, an active card with no row
-- included. The cards seed a new practice only where SERVICE_CARDS_SEEDING_CODES lists their code or is '*'.
-- Part 2, one service retired from the catalogue (is_active = false): tax_efin_application, replaced by the
-- electronic certificate service. No practice is re-typed and nothing is deleted: an existing practice of the
-- retired service keeps its page, its documents and its card read; the service is no longer offered for a
-- new practice, a new type choice naming it is refused, and a manual bonus naming it is refused. practice_types
-- has no 'updated by' stamp, so the rollback re-activates the retired service only while it is inactive and a
-- row of the list of part 1 (created_by = 'migration_427') still exists, and before part 1 is rolled back. Two
-- limits, stated plainly: a service that was already inactive before the forward half is re-activated by the
-- rollback too (nothing records the difference); a service that someone re-activated by hand between the two
-- halves is left as it is. Where part 1 wrote no row (every card existed before, or the rollback already ran)
-- the rollback re-activates nothing.

-- Part 1: cards, one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_427'
FROM (VALUES
    ('tax_npwpd_registration', 'tax', NULL, 'new'),
    ('tax_npwp_personal_coretax', 'tax', NULL, 'new'),
    ('tax_npwp_personal_no_kitas', 'tax', NULL, 'new'),
    ('tax_bpjs_employee', 'tax', NULL, 'new'),
    ('tax_lkpm_yearly', 'tax', NULL, 'new'),
    ('tax_annual_personal', 'tax', NULL, 'new'),
    ('tax_monthly_basic_0_50', 'tax', NULL, 'new'),
    ('tax_monthly_basic_50_100', 'tax', NULL, 'new'),
    ('tax_monthly_basic_100_150', 'tax', NULL, 'new'),
    ('tax_monthly_basic_150_200', 'tax', NULL, 'new'),
    ('tax_monthly_basic_200_250', 'tax', NULL, 'new'),
    ('tax_monthly_basic_250_300', 'tax', NULL, 'new'),
    ('tax_monthly_basic_300_350', 'tax', NULL, 'new'),
    ('tax_monthly_basic_350_400', 'tax', NULL, 'new'),
    ('tax_monthly_basic_400_plus', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_0_50', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_50_100', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_100_150', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_150_200', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_200_250', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_250_300', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_300_350', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_350_400', 'tax', NULL, 'new'),
    ('tax_monthly_bundled_400_plus', 'tax', NULL, 'new')
) AS v(code, block, visa_type_code, stage)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (practice_type_id) DO NOTHING;

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_427'
FROM (VALUES
    ('tax_npwpd_registration', 'npwpd_business_details', 'Business and tax-object details for the NPWPD form', 'The business name, type and full address, your email and phone, when the business started operating, how many employees it has and what payment devices it uses. NPWPD is the regional tax number of a business.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_npwpd_registration', 'npwpd_owner_id', 'ID of the business owner or person in charge', 'The ID of the business owner or person in charge: an e-KTP (Indonesian ID card) for an Indonesian, or a KITAS (limited stay permit), KITAP (permanent stay permit) or passport for a foreigner.', 'client', NULL, 'client_file', 'house', 2),
    ('tax_npwpd_registration', 'business_front_photo', 'Photo of the front of the business premises', 'A photo of the front of your business premises (shop, villa or restaurant frontage).', 'client', NULL, 'fresh', 'house', 3),
    ('tax_npwpd_registration', 'company_npwp', 'Company NPWP', 'Only if the business is run through a PT or CV (a company): your company''s NPWP, the tax number card.', 'client', 'only when the business is run through a PT or CV and not by an individual owner', 'client_file', 'house', 4),
    ('tax_npwpd_registration', 'business_permit_proof', 'Licences your business already holds', 'Only if you already hold licences for this business: a copy of each one.', 'client', 'only when the business already holds licences', 'client_file', 'house', 5),
    ('tax_npwpd_registration', 'signed_npwpd_registration_form', 'Signed NPWPD registration form', 'Only if your business is in Gianyar, Badung or Denpasar regency: we prepare the regency''s NPWPD registration form for the owner to sign. Please return a scan or photo of the signed form.', 'us', 'only when the business is in Gianyar, Badung or Denpasar regency', 'fresh', 'official', 6),
    ('tax_npwp_personal_coretax', 'current_stay_permit', 'Active KITAS', 'Your current KITAS (the limited stay permit card). This service is for someone who already holds one.', 'client', NULL, 'client_file', 'house', 1),
    ('tax_npwp_personal_coretax', 'passport', 'Passport', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'house', 2),
    ('tax_npwp_personal_coretax', 'personal_contact_details', 'Active email address and mobile number', 'An email address and a mobile phone number you can use right now, for your tax registration.', 'client', NULL, 'fresh', 'house', 3),
    ('tax_npwp_personal_coretax', 'photo', 'Recent photo', 'A recent colour photo.', 'client', NULL, 'client_file', 'house', 4),
    ('tax_npwp_personal_no_kitas', 'passport', 'Passport', 'Your passport photo page (the current valid passport).', 'client', NULL, 'client_file', 'official', 1),
    ('tax_npwp_personal_no_kitas', 'photo', 'Recent photo', 'A recent colour photo.', 'client', NULL, 'fresh', 'official', 2),
    ('tax_npwp_personal_no_kitas', 'photo_holding_passport', 'Photo of you holding your passport', 'A colour photo of you holding your open passport, so that your face and the photo page can both be seen.', 'client', NULL, 'fresh', 'official', 3),
    ('tax_npwp_personal_no_kitas', 'personal_contact_details', 'Active email address and mobile number', 'An email address and a mobile phone number you can use right now, for your tax registration.', 'client', NULL, 'fresh', 'official', 4),
    ('tax_bpjs_employee', 'company_npwp', 'Company NPWP', 'A copy of your company''s NPWP (tax identification number).', 'client', NULL, 'client_file', 'official', 1),
    ('tax_bpjs_employee', 'business_licence_or_application_proof', 'Business licence, or proof that you applied for it', 'Your company''s business licence and/or temporary evidence from the competent authority that the licence is being processed.', 'client', NULL, 'client_file', 'official', 2),
    ('tax_bpjs_employee', 'worker_wage_data', 'Worker headcount and wage data', 'The number of workers and their wages, for the employment social security agency''s form. These data are submitted after the employer is registered.', 'client', NULL, 'fresh', 'official', 3),
    ('tax_bpjs_employee', 'employee_passport', 'Passport of a foreign worker', 'Only if a worker is a foreign national who works in Indonesia for at least 6 months: a copy of their passport.', 'client', 'only when a worker being registered is a foreign national employed in Indonesia for at least 6 months', 'client_file', 'official', 4),
    ('tax_bpjs_employee', 'worker_e_ktp', 'e-KTP of an Indonesian worker', 'Only if your company has an Indonesian worker to register: a copy of their e-KTP (Indonesian identity card).', 'client', 'only when the company has an Indonesian worker to register', 'client_file', 'official', 5),
    ('tax_bpjs_employee', 'owner_e_ktp', 'e-KTP of the company owner', 'Only if the owner of the company is Indonesian: a copy of the owner''s e-KTP (Indonesian identity card).', 'client', 'only when the owner of the company is Indonesian', 'client_file', 'official', 6),
    ('tax_bpjs_employee', 'family_card', 'Family card (Kartu Keluarga) of the company owner', 'Only if the owner of the company is Indonesian: a copy of the owner''s family card (Kartu Keluarga).', 'client', 'only when the owner of the company is Indonesian', 'client_file', 'official', 7),
    ('tax_bpjs_employee', 'previous_bpjs_tk_member_number', 'Earlier BPJS Ketenagakerjaan membership number', 'Only if an employee was already a member of BPJS Ketenagakerjaan (the employment social security agency) through a previous employer: their earlier membership number.', 'client', 'only when an employee was already a BPJS Ketenagakerjaan member through a previous employer', 'fresh', 'house', 8),
    ('tax_lkpm_yearly', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'The data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_annual_personal', 'assets_and_debts_list', 'List of your assets and debts', 'A list of everything you own and everything you owe, for the tax year. It goes into your personal annual tax return.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_annual_personal', 'employer_income_tax_slip', 'Employer''s income tax withholding slip', 'Only if you were employed in Indonesia during the tax year: the income tax withholding slip your employer gave you (bukti potong PPh Pasal 21).', 'client', 'only when the person was employed in Indonesia during the tax year', 'fresh', 'house', 2),
    ('tax_monthly_basic_0_50', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_0_50', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_0_50', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_0_50', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_50_100', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_50_100', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_50_100', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_50_100', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_100_150', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_100_150', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_100_150', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_100_150', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_150_200', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_150_200', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_150_200', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_150_200', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_200_250', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_200_250', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_200_250', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_200_250', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_250_300', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_250_300', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_250_300', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_250_300', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_300_350', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_300_350', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_300_350', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_300_350', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_350_400', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_350_400', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_350_400', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_350_400', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_basic_400_plus', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_basic_400_plus', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_basic_400_plus', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_basic_400_plus', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_0_50', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_0_50', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_0_50', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_0_50', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_0_50', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_0_50', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_50_100', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_50_100', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_50_100', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_50_100', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_50_100', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_50_100', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_100_150', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_100_150', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_100_150', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_100_150', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_100_150', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_100_150', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_150_200', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_150_200', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_150_200', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_150_200', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_150_200', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_150_200', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_200_250', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_200_250', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_200_250', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_200_250', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_200_250', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_200_250', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_250_300', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_250_300', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_250_300', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_250_300', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_250_300', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_250_300', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_300_350', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_300_350', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_300_350', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_300_350', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_300_350', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_300_350', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_350_400', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_350_400', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_350_400', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_350_400', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_350_400', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_350_400', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6),
    ('tax_monthly_bundled_400_plus', 'company_bank_statement', 'Company bank statements for the month', 'The month''s statements of all your company''s bank accounts.', 'client', NULL, 'fresh', 'house', 1),
    ('tax_monthly_bundled_400_plus', 'sales_purchase_records', 'Sales and purchase records for the month', 'Your company''s sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.', 'client', NULL, 'fresh', 'house', 2),
    ('tax_monthly_bundled_400_plus', 'payroll_records', 'Payroll for the month', 'Only if your company has employees: the month''s payroll list or payslips (who was paid and how much).', 'client', 'only when the company has employees', 'fresh', 'house', 3),
    ('tax_monthly_bundled_400_plus', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.', 'client', 'only when a customer withheld or collected income tax from a payment to the company', 'fresh', 'house', 4),
    ('tax_monthly_bundled_400_plus', 'lkpm_investment_labor_revenue_data', 'Investment, labour and revenue data for the LKPM report', 'Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.', 'client', 'only when an LKPM investment report is due for the company', 'fresh', 'house', 5),
    ('tax_monthly_bundled_400_plus', 'assets_and_debts_list', 'List of your assets and debts', 'Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.', 'client', 'only when the owner''s personal annual tax return is being prepared', 'fresh', 'house', 6)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_427'
ON CONFLICT (practice_type_id, document_type) DO NOTHING;

-- Part 2: one service retired from the catalogue.
UPDATE practice_types
SET is_active = false
WHERE code = 'tax_efin_application'
  AND is_active;

-- === ROLLBACK ===
-- Part 2 first (the rows of part 1 are its record): the retired service is re-activated only while it is
-- inactive and a row created by this migration still exists on one of the cards of part 1.
UPDATE practice_types
SET is_active = true
WHERE code = 'tax_efin_application'
  AND NOT is_active
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      JOIN practice_types c ON c.id = d.practice_type_id
      WHERE d.created_by = 'migration_427'
        AND c.code IN (
          'tax_npwpd_registration',
          'tax_npwp_personal_coretax',
          'tax_npwp_personal_no_kitas',
          'tax_bpjs_employee',
          'tax_lkpm_yearly',
          'tax_annual_personal',
          'tax_monthly_basic_0_50',
          'tax_monthly_basic_50_100',
          'tax_monthly_basic_100_150',
          'tax_monthly_basic_150_200',
          'tax_monthly_basic_200_250',
          'tax_monthly_basic_250_300',
          'tax_monthly_basic_300_350',
          'tax_monthly_basic_350_400',
          'tax_monthly_basic_400_plus',
          'tax_monthly_bundled_0_50',
          'tax_monthly_bundled_50_100',
          'tax_monthly_bundled_100_150',
          'tax_monthly_bundled_150_200',
          'tax_monthly_bundled_200_250',
          'tax_monthly_bundled_250_300',
          'tax_monthly_bundled_300_350',
          'tax_monthly_bundled_350_400',
          'tax_monthly_bundled_400_plus'
        )
  );

-- Part 1: a card of this batch is one that holds a row of the list (the document-request loop rewrites
-- updated_by, so the card itself does not say who created it). Such a card goes with its list; where
-- a reviewer added a row through the loop, the card stays, inactive, with that row only. A card that
-- existed before this migration holds no row of the list and is not touched.
UPDATE service_cards sc
SET active = false, updated_at = now()
FROM practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'tax_npwpd_registration',
    'tax_npwp_personal_coretax',
    'tax_npwp_personal_no_kitas',
    'tax_bpjs_employee',
    'tax_lkpm_yearly',
    'tax_annual_personal',
    'tax_monthly_basic_0_50',
    'tax_monthly_basic_50_100',
    'tax_monthly_basic_100_150',
    'tax_monthly_basic_150_200',
    'tax_monthly_basic_200_250',
    'tax_monthly_basic_250_300',
    'tax_monthly_basic_300_350',
    'tax_monthly_basic_350_400',
    'tax_monthly_basic_400_plus',
    'tax_monthly_bundled_0_50',
    'tax_monthly_bundled_50_100',
    'tax_monthly_bundled_100_150',
    'tax_monthly_bundled_150_200',
    'tax_monthly_bundled_200_250',
    'tax_monthly_bundled_250_300',
    'tax_monthly_bundled_300_350',
    'tax_monthly_bundled_350_400',
    'tax_monthly_bundled_400_plus'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_427'
  );

DELETE FROM service_cards sc
USING practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'tax_npwpd_registration',
    'tax_npwp_personal_coretax',
    'tax_npwp_personal_no_kitas',
    'tax_bpjs_employee',
    'tax_lkpm_yearly',
    'tax_annual_personal',
    'tax_monthly_basic_0_50',
    'tax_monthly_basic_50_100',
    'tax_monthly_basic_100_150',
    'tax_monthly_basic_150_200',
    'tax_monthly_basic_200_250',
    'tax_monthly_basic_250_300',
    'tax_monthly_basic_300_350',
    'tax_monthly_basic_350_400',
    'tax_monthly_basic_400_plus',
    'tax_monthly_bundled_0_50',
    'tax_monthly_bundled_50_100',
    'tax_monthly_bundled_100_150',
    'tax_monthly_bundled_150_200',
    'tax_monthly_bundled_200_250',
    'tax_monthly_bundled_250_300',
    'tax_monthly_bundled_300_350',
    'tax_monthly_bundled_350_400',
    'tax_monthly_bundled_400_plus'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_427'
  )
  AND NOT EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by IS DISTINCT FROM 'migration_427'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_427'
  AND pt.code IN (
    'tax_npwpd_registration',
    'tax_npwp_personal_coretax',
    'tax_npwp_personal_no_kitas',
    'tax_bpjs_employee',
    'tax_lkpm_yearly',
    'tax_annual_personal',
    'tax_monthly_basic_0_50',
    'tax_monthly_basic_50_100',
    'tax_monthly_basic_100_150',
    'tax_monthly_basic_150_200',
    'tax_monthly_basic_200_250',
    'tax_monthly_basic_250_300',
    'tax_monthly_basic_300_350',
    'tax_monthly_basic_350_400',
    'tax_monthly_basic_400_plus',
    'tax_monthly_bundled_0_50',
    'tax_monthly_bundled_50_100',
    'tax_monthly_bundled_100_150',
    'tax_monthly_bundled_150_200',
    'tax_monthly_bundled_200_250',
    'tax_monthly_bundled_250_300',
    'tax_monthly_bundled_300_350',
    'tax_monthly_bundled_350_400',
    'tax_monthly_bundled_400_plus'
  );
