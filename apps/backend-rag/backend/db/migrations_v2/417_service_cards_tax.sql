-- depends: 396
-- 417: service cards, batch 5: the first card of the tax block. 1 service that had no card gets one,
-- with its reviewed document list, active: the annual corporate income tax return (tax_annual_company),
-- asking every client for the financial statements and the withholding slips received. The other
-- cards of the reviewed tax list are held and do not ship here.
-- The list is the one reviewed on 2026-12-01
-- (sha256 3bce68e2e452048a14b9862de939dcfa1499f3c7e76eb8243e5c6efe37e2a1e3), resolved by
-- practice_types.code only: a code that is absent from a database inserts nothing and does not fail.
-- Data only: no table, column or constraint changes. A card that already exists for this code
-- is left as it is, with its documents: the list is written only on the card this migration
-- creates. A tax service has no visa index, so the card carries no visa_type_code. The card of
-- this batch seeds a new practice only where SERVICE_CARDS_SEEDING_CODES lists its code or is '*'.
-- Both rows are asked of every client: the card has no conditional row.

-- Cards: one row per line, keyed by practice_types.code.
INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active, updated_by)
SELECT pt.id, v.block, v.visa_type_code, v.stage, true, 'migration_417'
FROM (VALUES
    ('tax_annual_company', 'tax', NULL, 'new')
) AS v(code, block, visa_type_code, stage)
JOIN practice_types pt ON pt.code = v.code
ON CONFLICT (practice_type_id) DO NOTHING;

-- Documents: one row per line, in the order of the list; sort_order is the position, from 1.
INSERT INTO service_card_documents (practice_type_id, document_type, label, client_text, provider,
                                    condition_text, reuse, source, sort_order, active, created_by)
SELECT pt.id, v.document_type, v.label, v.client_text, v.provider, v.condition_text, v.reuse, v.source,
       v.sort_order, true, 'migration_417'
FROM (VALUES
    ('tax_annual_company', 'financial_statement', 'Income statement and balance sheet for the tax year', 'Your company''s income statement (profit and loss) and balance sheet (financial position statement) for the tax year.', 'client', NULL, 'fresh', 'official', 1),
    ('tax_annual_company', 'withholding_slip_received', 'Income tax withholding or collection slips received', 'The income tax withholding or collection slips (bukti pemotongan atau pemungutan PPh) received from your company''s transaction counterparties.', 'client', NULL, 'fresh', 'official', 2)
) AS v(code, document_type, label, client_text, provider, condition_text, reuse, source, sort_order)
JOIN practice_types pt ON pt.code = v.code
JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_417'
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
    'tax_annual_company'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_417'
  );

DELETE FROM service_cards sc
USING practice_types pt
WHERE pt.id = sc.practice_type_id
  AND pt.code IN (
    'tax_annual_company'
  )
  AND EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by = 'migration_417'
  )
  AND NOT EXISTS (
      SELECT 1 FROM service_card_documents d
      WHERE d.practice_type_id = sc.practice_type_id AND d.created_by IS DISTINCT FROM 'migration_417'
  );

DELETE FROM service_card_documents d
USING practice_types pt
WHERE pt.id = d.practice_type_id
  AND d.created_by = 'migration_417'
  AND pt.code IN (
    'tax_annual_company'
  );
