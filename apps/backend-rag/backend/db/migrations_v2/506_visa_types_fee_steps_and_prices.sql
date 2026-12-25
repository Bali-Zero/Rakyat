-- visa_types: seven cards that disagree with the price sheet (lane fix-visa).
--
-- WHAT: 7 rows. (a) C1, C22A, D12, E33E, E33F, E33G: the step that tells the client to pay the government fee (PNBP) now says that
-- Bali Zero pays it and that it is included in the price; on D12 the old step also called our own two prices a government fee. (b) E33E:
-- cost_visa becomes 45.000.000 IDR and duration 5 years. (c) E23: the top of cost_visa becomes 36.500.000 IDR.
--
-- WHY: Bali Zero quotes ONE price that already contains the government fee (owner, 2026-07-17, 2026-09-01, 2026-12-13, 2026-12-25;
-- /terms says it for every visa and stay permit). A client who reads "pay PNBP Rp 7.000.000" beside our price adds the two. For E33E
-- the card showed the price of the E33F of one year, three times lower than ours.
--
-- SOURCE: backend/data/bali_zero_official_prices_2026.json, rows "E33E Second Home Senior (5 Years)" and "Working KITAS
-- (Altus/Onshore)". https://www.imigrasi.go.id/id/detail-visa/e33e-visa-rumah-kedua-lansia-untuk-5-tahun, read on 2026-12-25.
--
-- GUARD: one UPDATE per row, WHERE code (the primary key of production is in the comment) and every changed column IS NOT DISTINCT FROM
-- its stored value, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. No RAISE
-- EXCEPTION: apply-all runs this file on a fresh database in CI and in every deploy.
--
-- NOT HERE: the step of E23 that names the DKP-TKA (who pays it is a question for the owner); no other row, no other column.
--
-- EXPECTED: 7 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C1 (id 178)
    UPDATE visa_types SET
        process_steps = ARRAY['Apply di evisa.imigrasi.go.id', 'Upload paspor (valid 6+ bulan), foto, itinerary', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Visa terbit dalam 3-5 hari kerja']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'C1'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Apply di evisa.imigrasi.go.id', 'Upload paspor (valid 6+ bulan), foto, itinerary', 'Bayar PNBP Rp 1.500.000', 'Visa terbit dalam 3-5 hari kerja']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row C1 (id 178 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C22A (id 195)
    UPDATE visa_types SET
        process_steps = ARRAY['Siapkan surat dari institusi akademik asal', 'Dapatkan surat penerimaan dari universitas Indonesia', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, surat akademik, foto', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (3-5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'C22A'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Siapkan surat dari institusi akademik asal', 'Dapatkan surat penerimaan dari universitas Indonesia', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, surat akademik, foto', 'Bayar biaya PNBP', 'Tunggu verifikasi (3-5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row C22A (id 195 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D12 (id 213)
    UPDATE visa_types SET
        process_steps = ARRAY['Siapkan business plan atau investment intent letter', 'Bukti dana minimal USD 5,000', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, bukti dana, rencana bisnis', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (7-10 hari kerja)', 'Visa multiple entry diterbitkan']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'D12'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Siapkan business plan atau investment intent letter', 'Bukti dana minimal USD 5,000', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, bukti dana, rencana bisnis', 'Bayar biaya PNBP (7.5M untuk 1 tahun, 10M untuk 2 tahun)', 'Tunggu verifikasi (7-10 hari kerja)', 'Visa multiple entry diterbitkan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row D12 (id 213 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23 (id 225)
    UPDATE visa_types SET
        cost_visa = '25.800.000 - 36.500.000 IDR',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND cost_visa IS NOT DISTINCT FROM '25.800.000 - 36.000.000 IDR';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row E23 (id 225 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33E (id 278)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti usia 55+ (paspor/KTP)', 'Siapkan bukti penghasilan US$3k/bulan (pensiun/investasi)', 'Upload surat pernyataan komitmen dana US$50k', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)']::text[],
        cost_visa = '45.000.000 IDR',
        duration = '5 years',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33E'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti usia 55+ (paspor/KTP)', 'Siapkan bukti penghasilan US$3k/bulan (pensiun/investasi)', 'Upload surat pernyataan komitmen dana US$50k', 'Bayar biaya PNBP', 'Tunggu verifikasi (5 hari kerja)']::text[]
      AND cost_visa IS NOT DISTINCT FROM '14.000.000 - 16.000.000 IDR'
      AND duration IS NOT DISTINCT FROM '1-5 years';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row E33E (id 278 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33F (id 279)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Upload bukti usia dan penghasilan', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33F'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Upload bukti usia dan penghasilan', 'Bayar biaya PNBP', 'Tunggu verifikasi (5 hari kerja)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row E33F (id 279 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33G (id 280)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti penghasilan US$60k/tahun', 'Upload kontrak kerja dengan perusahaan luar negeri', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33G'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti penghasilan US$60k/tahun', 'Upload kontrak kerja dengan perusahaan luar negeri', 'Bayar biaya PNBP Rp 7.000.000', 'Tunggu verifikasi (5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 forward: row E33G (id 280 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '506 forward: % of 7 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C1 (id 178)
    UPDATE visa_types SET
        process_steps = ARRAY['Apply di evisa.imigrasi.go.id', 'Upload paspor (valid 6+ bulan), foto, itinerary', 'Bayar PNBP Rp 1.500.000', 'Visa terbit dalam 3-5 hari kerja']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'C1'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Apply di evisa.imigrasi.go.id', 'Upload paspor (valid 6+ bulan), foto, itinerary', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Visa terbit dalam 3-5 hari kerja']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row C1 (id 178 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C22A (id 195)
    UPDATE visa_types SET
        process_steps = ARRAY['Siapkan surat dari institusi akademik asal', 'Dapatkan surat penerimaan dari universitas Indonesia', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, surat akademik, foto', 'Bayar biaya PNBP', 'Tunggu verifikasi (3-5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'C22A'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Siapkan surat dari institusi akademik asal', 'Dapatkan surat penerimaan dari universitas Indonesia', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, surat akademik, foto', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (3-5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row C22A (id 195 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D12 (id 213)
    UPDATE visa_types SET
        process_steps = ARRAY['Siapkan business plan atau investment intent letter', 'Bukti dana minimal USD 5,000', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, bukti dana, rencana bisnis', 'Bayar biaya PNBP (7.5M untuk 1 tahun, 10M untuk 2 tahun)', 'Tunggu verifikasi (7-10 hari kerja)', 'Visa multiple entry diterbitkan']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'D12'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Siapkan business plan atau investment intent letter', 'Bukti dana minimal USD 5,000', 'Buat akun di evisa.imigrasi.go.id', 'Upload dokumen: paspor, bukti dana, rencana bisnis', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (7-10 hari kerja)', 'Visa multiple entry diterbitkan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row D12 (id 213 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23 (id 225)
    UPDATE visa_types SET
        cost_visa = '25.800.000 - 36.000.000 IDR',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E23'
      AND cost_visa IS NOT DISTINCT FROM '25.800.000 - 36.500.000 IDR';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row E23 (id 225 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33E (id 278)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti usia 55+ (paspor/KTP)', 'Siapkan bukti penghasilan US$3k/bulan (pensiun/investasi)', 'Upload surat pernyataan komitmen dana US$50k', 'Bayar biaya PNBP', 'Tunggu verifikasi (5 hari kerja)']::text[],
        cost_visa = '14.000.000 - 16.000.000 IDR',
        duration = '1-5 years',
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33E'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti usia 55+ (paspor/KTP)', 'Siapkan bukti penghasilan US$3k/bulan (pensiun/investasi)', 'Upload surat pernyataan komitmen dana US$50k', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)']::text[]
      AND cost_visa IS NOT DISTINCT FROM '45.000.000 IDR'
      AND duration IS NOT DISTINCT FROM '5 years';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row E33E (id 278 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33F (id 279)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Upload bukti usia dan penghasilan', 'Bayar biaya PNBP', 'Tunggu verifikasi (5 hari kerja)']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33F'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Upload bukti usia dan penghasilan', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row E33F (id 279 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33G (id 280)
    UPDATE visa_types SET
        process_steps = ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti penghasilan US$60k/tahun', 'Upload kontrak kerja dengan perusahaan luar negeri', 'Bayar biaya PNBP Rp 7.000.000', 'Tunggu verifikasi (5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33G'
      AND process_steps IS NOT DISTINCT FROM ARRAY['Buat akun di evisa.imigrasi.go.id', 'Siapkan bukti penghasilan US$60k/tahun', 'Upload kontrak kerja dengan perusahaan luar negeri', 'Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga', 'Tunggu verifikasi (5 hari kerja)', 'Visa diterbitkan - gunakan dalam 90 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '506 rollback: row E33G (id 280 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '506 rollback: % of 7 rows changed', total;
END
$$;
