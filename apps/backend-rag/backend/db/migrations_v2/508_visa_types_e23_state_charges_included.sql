-- visa_types: the card of the working KITAS (E23) no longer asks the client to pay two State charges (lane fix-visa).
--
-- WHAT: process_steps, one step of 1 row (E23). "Pay the PNBP and the DKP-TKA (US$100 a month)" becomes "The government charges (PNBP
-- and DKP-TKA US$100 a month) are paid by Bali Zero and are included in the price". The other four steps stay.
--
-- WHY: Bali Zero quotes ONE price. It contains the immigration fee (owner, 2026-07-17 and 2026-12-25) and, for every working KITAS, the
-- DKP-TKA: 34.5 million offshore, 36.5 onshore, 31.5 extension, freelance E23 at 25.8 and 27.5 (owner, 2026-12-25).
--
-- GUARD: one UPDATE per row, WHERE code (the primary key of production is in the comment) and the changed column IS NOT DISTINCT FROM its
-- stored value, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. The file holds no
-- RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- NOT HERE: the prices of E23 (migration 506); no other row, no other column.
--
-- EXPECTED: 1 row changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new value.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E23 (id 225)
    UPDATE visa_types SET
        process_steps = ARRAY['Perusahaan sponsor mengajukan RPTKA ke Kemenaker', 'Setelah RPTKA disetujui, ajukan IMTA', 'Apply visa E23 di evisa.imigrasi.go.id', 'Biaya pemerintah (PNBP dan DKP-TKA US$100/bulan) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'KITAS terbit setelah masuk Indonesia']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Perusahaan sponsor mengajukan RPTKA ke Kemenaker', 'Setelah RPTKA disetujui, ajukan IMTA', 'Apply visa E23 di evisa.imigrasi.go.id', 'Bayar PNBP dan DKP-TKA (US$100/bulan)', 'KITAS terbit setelah masuk Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '508 forward: row E23 (id 225 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '508 forward: % of 1 rows changed', total;
END
$$;

-- === ROLLBACK ===
DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E23 (id 225)
    UPDATE visa_types SET
        process_steps = ARRAY['Perusahaan sponsor mengajukan RPTKA ke Kemenaker', 'Setelah RPTKA disetujui, ajukan IMTA', 'Apply visa E23 di evisa.imigrasi.go.id', 'Bayar PNBP dan DKP-TKA (US$100/bulan)', 'KITAS terbit setelah masuk Indonesia']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Perusahaan sponsor mengajukan RPTKA ke Kemenaker', 'Setelah RPTKA disetujui, ajukan IMTA', 'Apply visa E23 di evisa.imigrasi.go.id', 'Biaya pemerintah (PNBP dan DKP-TKA US$100/bulan) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'KITAS terbit setelah masuk Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '508 rollback: row E23 (id 225 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '508 rollback: % of 1 rows changed', total;
END
$$;
