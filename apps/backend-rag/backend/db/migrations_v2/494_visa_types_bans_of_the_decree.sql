-- visa_types: the bans that the decree sets for a visa and that our row did not say (lane fix-visa).
--
-- WHAT: restrictions alone, on 58 rows: 95 bans are added after the ones that the row holds, which stay in their order. On E30A,
-- E30B, E31D, E33C and E33G the ban on selling is rewritten where it stands: it carried the exception of the official page ("unless
-- the work requires it"), which the decree does not have; an exception is now possible only after a check with us. last_updated is
-- touched on a changed row.
--
-- WHY: the annex of the decree lists, for each code, what its holder must not do: sell goods or services, take pay from a person or
-- company in Indonesia, do work that does not match the permit, run machinery, bring the family. A client who read our row did not
-- find it there. The bans that the decree repeats for every code (stay longer than allowed, do another activity without asking) are
-- not here: they belong in one common sentence.
--
-- SOURCE: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025 on the classification of visas, annex, row of
-- each code, "dilarang". Its words are above each UPDATE; ours are the same ban, in the language of the row.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and restrictions IS NOT DISTINCT
-- FROM its stored value, read from the production table after migration 492. Not from the public listing, which adds or replaces
-- sentences of the official sheet on some rows. A row that is missing, or with other restrictions since, is SKIPPED with a NOTICE
-- naming its code and the others still change. The file holds no RAISE EXCEPTION, because apply-all runs it on a fresh database in
-- CI and in every deploy.
--
-- NOT HERE: C2, C7A, C7B, C10 and D7. The public route already serves the prohibitions of their official sheet in place of the stored
-- ones (knowledge_visa._SHEET_LIST_FIELDS), so a change of the stored list would not be seen.
--
-- EXPECTED: 58 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- A1 (id 172)
    -- restrictions: decree: "Melakukan pengawasan kegiatan produksi terhadap produsen/ penjual (rapat, presentasi, paparan, melihat,
    -- atau sejenisnya terhadap produsen/ penjual) secara terus menerus"; decree: "Mengoperasikan, memperbaiki, atau memasang mesin".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Max 30 days stay', 'Cannot be extended', 'Must not continuously supervise the production activity of producers or sellers (meetings, presentations, briefings, observing or the like)', 'Must not operate, repair or install machinery']::text[],
        last_updated = now()
    WHERE code = 'A1'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Max 30 days stay', 'Cannot be extended']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row A1 (id 172 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- A36 (id 173)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Melakukan pengawasan kegiatan produksi terhadap produsen/
    -- penjual (rapat, presentasi, paparan, melihat, atau sejenisnya terhadap produsen/ penjual) secara terus menerus"; decree:
    -- "Mengoperasikan, memperbaiki, atau memasang mesin"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan atau
    -- korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Crew members only', 'Must have crew documentation', 'Must not sell goods or services', 'Must not continuously supervise the production activity of producers or sellers (meetings, presentations, briefings, observing or the like)', 'Must not operate, repair or install machinery', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'A36'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Crew members only', 'Must have crew documentation']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row A36 (id 173 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- A37 (id 174)
    -- restrictions: decree: "Melakukan pengawasan kegiatan produksi terhadap produsen/penjual (rapat, presentasi, paparan, melihat,
    -- atau sejenisnya terhadap produsen/ penjual) secara terus menerus"; decree: "Mengoperasikan, memperbaiki, atau memasang mesin".
    UPDATE visa_types SET
        restrictions = ARRAY['Maritime crew only', 'Must have seafarer documentation', 'Dilarang melakukan pengawasan kegiatan produksi terhadap produsen/penjual (rapat, presentasi, paparan, melihat, atau sejenisnya) secara terus menerus', 'Dilarang mengoperasikan, memperbaiki, atau memasang mesin']::text[],
        last_updated = now()
    WHERE code = 'A37'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Maritime crew only', 'Must have seafarer documentation']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row A37 (id 174 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- F1 (id 284)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung"; decree: "Menerima imbalan, upah, atau sejenisnya
    -- dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'F1'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row F1 (id 284 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- F4 (id 285)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung"; decree: "Menerima imbalan, upah, atau sejenisnya
    -- dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'F4'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row F4 (id 285 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C3 (id 197)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tujuan medis', 'Wajib surat dari rumah sakit', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C3'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tujuan medis', 'Wajib surat dari rumah sakit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C3 (id 197 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C4 (id 198)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung"; decree: "Menerima imbalan, upah, atau sejenisnya
    -- dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tugas resmi pemerintah', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C4'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tugas resmi pemerintah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C4 (id 198 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C5 (id 199)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Press credentials required', 'Ministry approval needed', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C5'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Press credentials required', 'Ministry approval needed']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C5 (id 199 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C5A (id 200)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia"; decree: "Melakukan kegiatan pembuatan konten media sosial yang masuk ke ranah jurnalistik atau
    -- pembuatan film yang membutuhkan izin tertentu.".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja untuk perusahaan Indonesia', 'Konten tidak boleh melanggar norma Indonesia', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia', 'Dilarang melakukan kegiatan pembuatan konten media sosial yang masuk ke ranah jurnalistik atau pembuatan film yang membutuhkan izin tertentu']::text[],
        last_updated = now()
    WHERE code = 'C5A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja untuk perusahaan Indonesia', 'Konten tidak boleh melanggar norma Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C5A (id 200 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C7 (id 202)
    -- restrictions: decree: "Mempertunjukkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan perundang-undangan atau
    -- norma yang berlaku"; decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia', 'Must not perform art, culture or behaviour that does not comply with the laws and regulations or prevailing norms', 'Must not sell goods or services']::text[],
        last_updated = now()
    WHERE code = 'C7'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C7 (id 202 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C7C (id 205)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Bekerja dalam hubungan kerja dengan perorangan atau
    -- korporasi di Indonesia"; decree: "Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian
    -- selain daripada yang ditentukan dalam itinerary dalam permohonan visanya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa', 'Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia', 'Dilarang memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian selain daripada yang ditentukan dalam itinerary dalam permohonan visanya']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C7C (id 205 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8 (id 206)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Bekerja dalam hubungan kerja dengan perorangan atau
    -- korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Federation invitation required', 'Event duration only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Federation invitation required', 'Event duration only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C8 (id 206 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8A (id 207)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Bekerja dalam hubungan kerja dengan perorangan atau
    -- korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Non-commercial sports activities only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C8A (id 207 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8B (id 208)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Bekerja dalam hubungan kerja dengan perorangan atau
    -- korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Non-commercial sports activities only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C8B (id 208 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C9 (id 209)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C9'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C9 (id 209 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C9A (id 210)
    -- restrictions: decree: "Melakukan penjualan barang"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan atau
    -- korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C9A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C9A (id 210 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C9B (id 211)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C9B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C9B (id 211 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C10A (id 180)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia', 'Dilarang menjual barang atau jasa secara langsung']::text[],
        last_updated = now()
    WHERE code = 'C10A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C10A (id 180 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C17 (id 188)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['No permanent work', 'Duration limited', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C17'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No permanent work', 'Duration limited']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C17 (id 188 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C22 (id 194)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Must be company-sponsored', 'Duration limited', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C22'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must be company-sponsored', 'Duration limited']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row C22 (id 194 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23 (id 225)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di perusahaan selain sponsor', 'Dilarang memegang jabatan selain yang disetujui', 'Wajib memiliki BPJS Kesehatan dan Ketenagakerjaan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E23'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di perusahaan selain sponsor', 'Dilarang memegang jabatan selain yang disetujui', 'Wajib memiliki BPJS Kesehatan dan Ketenagakerjaan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23 (id 225 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23A (id 226)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya"; decree: "Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan
    -- kerja di luar wilayah Kawasan Ekonomi Khusus".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya berlaku di area KEK', 'Wajib BPJS', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Dilarang melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja di luar wilayah Kawasan Ekonomi Khusus']::text[],
        last_updated = now()
    WHERE code = 'E23A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya berlaku di area KEK', 'Wajib BPJS']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23A (id 226 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23U (id 227)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk rumah tangga diplomat', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E23U'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk rumah tangga diplomat']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23U (id 227 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23V (id 228)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk pejabat atau staf kamar dagang asing', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E23V'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk pejabat atau staf kamar dagang asing']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23V (id 228 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23X (id 229)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Government assignment only', 'Sponsorship required', 'Work permit needed', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it']::text[],
        last_updated = now()
    WHERE code = 'E23X'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Government assignment only', 'Sponsorship required', 'Work permit needed']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23X (id 229 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23Y (id 230)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Keahlian digital spesifik', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E23Y'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Keahlian digital spesifik']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E23Y (id 230 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25 (id 231)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25 (id 231 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25A (id 232)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25A (id 232 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25B (id 233)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25B (id 233 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25C (id 234)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25C (id 234 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25D (id 235)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25D (id 235 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25E (id 236)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25E (id 236 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25F (id 237)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E25F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E25F (id 237 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E26 (id 238)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya"; decree: "Berada di darat dengan mekanisme
    -- yang tidak sesuai ketentuan peraturan perundang-undangan di bidang keimigrasian"; decree: "Melakukan penjualan barang atau jasa,
    -- terkecuali diperlukan dalam pekerjaannya".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk pekerjaan di kapal/offshore', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang berada di darat dengan mekanisme yang tidak sesuai ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E26'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk pekerjaan di kapal/offshore']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E26 (id 238 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E27 (id 239)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Melakukan pekerjaan yang tidak sesuai dengan izin
    -- tinggalnya".
    UPDATE visa_types SET
        restrictions = ARRAY['Kegiatan harus sesuai izin keagamaan', 'Dilarang menjual barang atau jasa', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya']::text[],
        last_updated = now()
    WHERE code = 'E27'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Kegiatan harus sesuai izin keagamaan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E27 (id 239 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E28 (id 240)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya".
    UPDATE visa_types SET
        restrictions = ARRAY['Min Rp 10 billion share ownership', 'Company must be BKPM registered', 'No activities outside investment scope', 'Must not do work that does not match the stay permit']::text[],
        last_updated = now()
    WHERE code = 'E28'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Min Rp 10 billion share ownership', 'Company must be BKPM registered', 'No activities outside investment scope']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E28 (id 240 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E28E (id 245)
    -- restrictions: decree: "Melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya".
    UPDATE visa_types SET
        restrictions = ARRAY['Investasi harus di KEK', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya']::text[],
        last_updated = now()
    WHERE code = 'E28E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Investasi harus di KEK']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E28E (id 245 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E29 (id 248)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung".
    UPDATE visa_types SET
        restrictions = ARRAY['Hasil penelitian harus dilaporkan ke pemerintah', 'Dilarang menjual barang atau jasa secara langsung']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hasil penelitian harus dilaporkan ke pemerintah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E29 (id 248 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E30 (id 249)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E30 (id 249 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E30A (id 250)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E30A (id 250 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E30B (id 251)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E30B (id 251 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E30E (id 252)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E30E (id 252 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E30F (id 253)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E30F (id 253 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31 (id 254)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must maintain family relationship', 'Tied to principal holder status', 'Must not sell goods or services']::text[],
        last_updated = now()
    WHERE code = 'E31'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must maintain family relationship', 'Tied to principal holder status']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31 (id 254 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31B (id 256)
    -- restrictions: decree: "Membawa keluarga untuk tinggal di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not bring family to live in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31B (id 256 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31D (id 258)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Proof of the marriage of the parents is required']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it', 'Proof of the marriage of the parents is required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31D (id 258 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31E (id 259)
    -- restrictions: decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia"; decree: "Membawa
    -- keluarga untuk tinggal di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not bring family to live in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31E (id 259 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31H (id 262)
    -- restrictions: decree: "Membawa keluarga untuk tinggal di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not bring family to live in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31H (id 262 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31J (id 263)
    -- restrictions: decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia"; decree: "Membawa
    -- keluarga untuk tinggal di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not bring family to live in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31J'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E31J (id 263 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32 (id 264)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E32'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E32 (id 264 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32G (id 271)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E32G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E32G (id 271 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32H (id 272)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E32H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E32H (id 272 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33C (id 276)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        last_updated = now()
    WHERE code = 'E33C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E33C (id 276 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33D (id 277)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Atas undangan pemerintah RI', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E33D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Atas undangan pemerintah RI']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E33D (id 277 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33G (id 280)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No overstay allowed', 'Work must match permit type', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E33G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No overstay allowed', 'Work must match permit type', 'No sales of goods/services except as required for work']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E33G (id 280 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E34 (id 281)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tujuan medis', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E34'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tujuan medis']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E34 (id 281 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E35 (id 282)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E35 (id 282 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E35A (id 283)
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun', 'Dilarang menjual barang atau jasa']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 forward: row E35A (id 283 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '494 forward: % of 58 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- A1 (id 172)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Max 30 days stay', 'Cannot be extended']::text[],
        last_updated = now()
    WHERE code = 'A1'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Max 30 days stay', 'Cannot be extended', 'Must not continuously supervise the production activity of producers or sellers (meetings, presentations, briefings, observing or the like)', 'Must not operate, repair or install machinery']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row A1 (id 172 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- A36 (id 173)
    UPDATE visa_types SET
        restrictions = ARRAY['Crew members only', 'Must have crew documentation']::text[],
        last_updated = now()
    WHERE code = 'A36'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Crew members only', 'Must have crew documentation', 'Must not sell goods or services', 'Must not continuously supervise the production activity of producers or sellers (meetings, presentations, briefings, observing or the like)', 'Must not operate, repair or install machinery', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row A36 (id 173 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- A37 (id 174)
    UPDATE visa_types SET
        restrictions = ARRAY['Maritime crew only', 'Must have seafarer documentation']::text[],
        last_updated = now()
    WHERE code = 'A37'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Maritime crew only', 'Must have seafarer documentation', 'Dilarang melakukan pengawasan kegiatan produksi terhadap produsen/penjual (rapat, presentasi, paparan, melihat, atau sejenisnya) secara terus menerus', 'Dilarang mengoperasikan, memperbaiki, atau memasang mesin']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row A37 (id 174 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- F1 (id 284)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang']::text[],
        last_updated = now()
    WHERE code = 'F1'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row F1 (id 284 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- F4 (id 285)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang']::text[],
        last_updated = now()
    WHERE code = 'F4'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row F4 (id 285 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C3 (id 197)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tujuan medis', 'Wajib surat dari rumah sakit']::text[],
        last_updated = now()
    WHERE code = 'C3'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tujuan medis', 'Wajib surat dari rumah sakit', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C3 (id 197 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C4 (id 198)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tugas resmi pemerintah']::text[],
        last_updated = now()
    WHERE code = 'C4'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tugas resmi pemerintah', 'Dilarang menjual barang atau jasa secara langsung', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C4 (id 198 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C5 (id 199)
    UPDATE visa_types SET
        restrictions = ARRAY['Press credentials required', 'Ministry approval needed']::text[],
        last_updated = now()
    WHERE code = 'C5'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Press credentials required', 'Ministry approval needed', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C5 (id 199 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C5A (id 200)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja untuk perusahaan Indonesia', 'Konten tidak boleh melanggar norma Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C5A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja untuk perusahaan Indonesia', 'Konten tidak boleh melanggar norma Indonesia', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia', 'Dilarang melakukan kegiatan pembuatan konten media sosial yang masuk ke ranah jurnalistik atau pembuatan film yang membutuhkan izin tertentu']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C5A (id 200 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C7 (id 202)
    UPDATE visa_types SET
        restrictions = ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C7'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia', 'Must not perform art, culture or behaviour that does not comply with the laws and regulations or prevailing norms', 'Must not sell goods or services']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C7 (id 202 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C7C (id 205)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang', 'Dilarang menjual barang atau jasa', 'Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia', 'Dilarang memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian selain daripada yang ditentukan dalam itinerary dalam permohonan visanya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C7C (id 205 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8 (id 206)
    UPDATE visa_types SET
        restrictions = ARRAY['Federation invitation required', 'Event duration only']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Federation invitation required', 'Event duration only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C8 (id 206 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8A (id 207)
    UPDATE visa_types SET
        restrictions = ARRAY['Non-commercial sports activities only']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C8A (id 207 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8B (id 208)
    UPDATE visa_types SET
        restrictions = ARRAY['Non-commercial sports activities only']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only', 'Must not sell goods or services', 'Must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C8B (id 208 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C9 (id 209)
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara']::text[],
        last_updated = now()
    WHERE code = 'C9'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C9 (id 209 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C9A (id 210)
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara']::text[],
        last_updated = now()
    WHERE code = 'C9A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C9A (id 210 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C9B (id 211)
    UPDATE visa_types SET
        restrictions = ARRAY['Wajib ada surat dari institusi penyelenggara']::text[],
        last_updated = now()
    WHERE code = 'C9B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib ada surat dari institusi penyelenggara', 'Dilarang menjual barang atau jasa', 'Dilarang menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C9B (id 211 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C10A (id 180)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C10A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia', 'Dilarang menjual barang atau jasa secara langsung']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C10A (id 180 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C17 (id 188)
    UPDATE visa_types SET
        restrictions = ARRAY['No permanent work', 'Duration limited']::text[],
        last_updated = now()
    WHERE code = 'C17'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No permanent work', 'Duration limited', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C17 (id 188 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C22 (id 194)
    UPDATE visa_types SET
        restrictions = ARRAY['Must be company-sponsored', 'Duration limited']::text[],
        last_updated = now()
    WHERE code = 'C22'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must be company-sponsored', 'Duration limited', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row C22 (id 194 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23 (id 225)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di perusahaan selain sponsor', 'Dilarang memegang jabatan selain yang disetujui', 'Wajib memiliki BPJS Kesehatan dan Ketenagakerjaan']::text[],
        last_updated = now()
    WHERE code = 'E23'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di perusahaan selain sponsor', 'Dilarang memegang jabatan selain yang disetujui', 'Wajib memiliki BPJS Kesehatan dan Ketenagakerjaan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23 (id 225 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23A (id 226)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya berlaku di area KEK', 'Wajib BPJS']::text[],
        last_updated = now()
    WHERE code = 'E23A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya berlaku di area KEK', 'Wajib BPJS', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Dilarang melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja di luar wilayah Kawasan Ekonomi Khusus']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23A (id 226 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23U (id 227)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk rumah tangga diplomat']::text[],
        last_updated = now()
    WHERE code = 'E23U'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk rumah tangga diplomat', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23U (id 227 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23V (id 228)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk pejabat atau staf kamar dagang asing']::text[],
        last_updated = now()
    WHERE code = 'E23V'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk pejabat atau staf kamar dagang asing', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23V (id 228 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23X (id 229)
    UPDATE visa_types SET
        restrictions = ARRAY['Government assignment only', 'Sponsorship required', 'Work permit needed']::text[],
        last_updated = now()
    WHERE code = 'E23X'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Government assignment only', 'Sponsorship required', 'Work permit needed', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23X (id 229 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23Y (id 230)
    UPDATE visa_types SET
        restrictions = ARRAY['Keahlian digital spesifik']::text[],
        last_updated = now()
    WHERE code = 'E23Y'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Keahlian digital spesifik', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E23Y (id 230 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25 (id 231)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25 (id 231 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25A (id 232)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25A (id 232 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25B (id 233)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25B (id 233 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25C (id 234)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25C (id 234 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25D (id 235)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25D (id 235 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25E (id 236)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25E (id 236 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25F (id 237)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan']::text[],
        last_updated = now()
    WHERE code = 'E25F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja di posisi selain yang disetujui', 'Wajib memiliki BPJS', 'Wajib bayar DKP-TKA US$100/bulan', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E25F (id 237 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E26 (id 238)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk pekerjaan di kapal/offshore']::text[],
        last_updated = now()
    WHERE code = 'E26'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk pekerjaan di kapal/offshore', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya', 'Dilarang berada di darat dengan mekanisme yang tidak sesuai ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Dilarang menjual barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E26 (id 238 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E27 (id 239)
    UPDATE visa_types SET
        restrictions = ARRAY['Kegiatan harus sesuai izin keagamaan']::text[],
        last_updated = now()
    WHERE code = 'E27'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Kegiatan harus sesuai izin keagamaan', 'Dilarang menjual barang atau jasa', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E27 (id 239 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E28 (id 240)
    UPDATE visa_types SET
        restrictions = ARRAY['Min Rp 10 billion share ownership', 'Company must be BKPM registered', 'No activities outside investment scope']::text[],
        last_updated = now()
    WHERE code = 'E28'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Min Rp 10 billion share ownership', 'Company must be BKPM registered', 'No activities outside investment scope', 'Must not do work that does not match the stay permit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E28 (id 240 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E28E (id 245)
    UPDATE visa_types SET
        restrictions = ARRAY['Investasi harus di KEK']::text[],
        last_updated = now()
    WHERE code = 'E28E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Investasi harus di KEK', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggalnya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E28E (id 245 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E29 (id 248)
    UPDATE visa_types SET
        restrictions = ARRAY['Hasil penelitian harus dilaporkan ke pemerintah']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hasil penelitian harus dilaporkan ke pemerintah', 'Dilarang menjual barang atau jasa secara langsung']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E29 (id 248 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E30 (id 249)
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E30 (id 249 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E30A (id 250)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E30A (id 250 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E30B (id 251)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E30B (id 251 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E30E (id 252)
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E30E (id 252 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E30F (id 253)
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E30F (id 253 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31 (id 254)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must maintain family relationship', 'Tied to principal holder status']::text[],
        last_updated = now()
    WHERE code = 'E31'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must maintain family relationship', 'Tied to principal holder status', 'Must not sell goods or services']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31 (id 254 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31B (id 256)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not bring family to live in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31B (id 256 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31D (id 258)
    UPDATE visa_types SET
        restrictions = ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it', 'Proof of the marriage of the parents is required']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Proof of the marriage of the parents is required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31D (id 258 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31E (id 259)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not bring family to live in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31E (id 259 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31H (id 262)
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not bring family to live in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31H (id 262 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31J (id 263)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31J'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not bring family to live in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E31J (id 263 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32 (id 264)
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E32 (id 264 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32G (id 271)
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E32G (id 271 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32H (id 272)
    UPDATE visa_types SET
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E32H (id 272 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33C (id 276)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E33C'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E33C (id 276 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33D (id 277)
    UPDATE visa_types SET
        restrictions = ARRAY['Atas undangan pemerintah RI']::text[],
        last_updated = now()
    WHERE code = 'E33D'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Atas undangan pemerintah RI', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E33D (id 277 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33G (id 280)
    UPDATE visa_types SET
        restrictions = ARRAY['No overstay allowed', 'Work must match permit type', 'No sales of goods/services except as required for work']::text[],
        last_updated = now()
    WHERE code = 'E33G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No overstay allowed', 'Work must match permit type', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E33G (id 280 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E34 (id 281)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk tujuan medis']::text[],
        last_updated = now()
    WHERE code = 'E34'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk tujuan medis', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E34 (id 281 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E35 (id 282)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E35 (id 282 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E35A (id 283)
    UPDATE visa_types SET
        restrictions = ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk warga negara dengan perjanjian WH', 'Maksimal 1 tahun', 'Dilarang menjual barang atau jasa']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '494 rollback: row E35A (id 283 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '494 rollback: % of 58 rows changed', total;
END
$$;
