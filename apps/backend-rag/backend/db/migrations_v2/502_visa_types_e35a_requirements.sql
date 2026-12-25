-- visa_types: E35A lists the documents of the official page (lane fix-visa).
--
-- WHAT: requirements alone, on 1 row (E35A). The three generic entries leave and the eight entries of the official page take their
-- place, in the order and the words of the page; the two special requirements carry the heading of the page, "Persyaratan khusus".
-- "Return/onward ticket" and the red background of the photo leave because the page says neither. last_updated is touched.
--
-- WHY: the stored list named three generic documents and none of the sponsor letter, bank statement, CV, itinerary,
-- recommendation letter or education proof that the page asks for.
--
-- SOURCE: https://www.imigrasi.go.id/id/detail-visa/e35-visa-kemudahan-bekerja-saat-berlibur, read on 2026-12-24.
-- The page is titled E35 and its words are above the UPDATE. The public route serves requirements of E35A as stored
-- (knowledge_visa.py: E35A has no sheet list), so the stored change is the served one.
--
-- GUARD: one UPDATE, WHERE code = 'E35A' (the primary key of production is in the comment) and the column IS NOT DISTINCT FROM its
-- stored value, read from the public route on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. The file
-- holds no RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- NOT HERE: the duration, the activities, the benefits, the processing time and the price of E35A; the row E35; no other column.
--
-- EXPECTED: 1 row changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E35A (id 283)
    -- requirements: official page https://www.imigrasi.go.id/id/detail-visa/e35-visa-kemudahan-bekerja-saat-berlibur, read on
    -- 2026-12-24. The page carries the name E35, but says "paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia
    -- dengan Australia": these are the words that the decree M.IP-08.GR.01.01 (pages 79-80) uses for E35A.
    UPDATE visa_types SET
        requirements = ARRAY['Surat penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening)', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama', 'Persyaratan khusus: Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '502 forward: row E35A (id 283 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '502 forward: % of 1 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E35A (id 283)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND requirements IS NOT DISTINCT FROM ARRAY['Surat penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening)', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama', 'Persyaratan khusus: Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '502 rollback: row E35A (id 283 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '502 rollback: % of 1 rows changed', total;
END
$$;
