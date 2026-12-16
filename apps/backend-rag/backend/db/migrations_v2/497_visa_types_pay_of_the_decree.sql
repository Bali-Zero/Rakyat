-- visa_types: the pay that the decree allows, with its limit in the same sentence (lane fix-visa).
--
-- WHAT: allowed_activities alone, on 8 rows (C7B, C7C, C8, C8A, C8B, D8, E35, E35A): the right to receive pay or facilities is added at
-- the end of the list, with its limit written in the same sentence. On C7B and C7C the sentence is in Indonesian, on C8, C8A, C8B and D8
-- in English, as the rows are. On E35 the first entry, "Bekerja dan berlibur di Indonesia", is wider than the decree: it is replaced,
-- where it stands, by the first right of the decree, and the rights 2, 3 and 5 follow at the end. On E35A the rights 2, 3 and 4 follow
-- at the end (its first entry is already the first right). No other entry is removed or moved. last_updated is touched on a changed row.
--
-- WHY: the decree gives these holders pay or facilities for the activity, or a defined paid work, and never an employment relationship.
-- Our rows did not say it. The pay never stands alone: on C7B, C7C, C8, C8A, C8B and D8 the ban of the employment relationship is in the
-- same sentence; on E35 and E35A the limit of the decree ("tidak terikat kontrak ..." and the agreement) is in the same sentence, and
-- on E35A the six months at most too. A right never becomes "may work".
--
-- SOURCE: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025 on the classification of visas, annex, column
-- Hak (and Larangan) of each code. Its words and its page are above each UPDATE. On E35A, page 80 is an image with no text layer: it
-- was read from the image by two separate readers, who gave the same words. Used in the field allowed_activities because the public
-- route serves it as stored (knowledge_visa.py, "never projected"), while the bans of C7B are served from the official sheet.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and allowed_activities IS NOT DISTINCT
-- FROM its stored value, read from the production table on 2026-12-16 at 23:57. A row that is missing, or with other activities since,
-- is SKIPPED with a NOTICE naming its code and the others still change. The file holds no RAISE EXCEPTION, because apply-all runs it on
-- a fresh database in CI and in every deploy.
--
-- NOT HERE: restrictions and benefits, which are not touched on any row. The "Multiple entry/exit" of E35A in benefits is a separate
-- question: the decree gives multiple entry to E35 (page 79, point 4) and not to E35A.
--
-- EXPECTED: 8 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C7B (id 204)
    -- allowed_activities: decree, pages 16-17: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja
    -- dalam hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Kru pertunjukan musik', 'Teknisi, roadie, crew produksi', 'Maksimal 30 hari', 'Diperkenankan menerima imbalan atau fasilitas atas kegiatan yang dilakukan, tetapi dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C7B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Kru pertunjukan musik', 'Teknisi, roadie, crew produksi', 'Maksimal 30 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row C7B (id 204 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C7C (id 205)
    -- allowed_activities: decree, page 17: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja dalam
    -- hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari', 'Diperkenankan menerima imbalan atau fasilitas atas kegiatan yang dilakukan, tetapi dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row C7C (id 205 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8 (id 206)
    -- allowed_activities: decree, page 18: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja dalam
    -- hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row C8 (id 206 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8A (id 207)
    -- allowed_activities: decree, page 18: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja dalam
    -- hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row C8A (id 207 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C8B (id 208)
    -- allowed_activities: decree, page 19: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja dalam
    -- hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row C8B (id 208 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D8 (id 222)
    -- allowed_activities: decree, page 33: Hak: "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan"; Larangan: "Bekerja dalam
    -- hubungan kerja dengan perorangan atau korporasi di Indonesia". Our sentence keeps the ban in the same line.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row D8 (id 222 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E35 (id 282)
    -- allowed_activities: decree, pages 78-79, Uraian: "Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu
    -- sesuai dengan perjanjian antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan"; Hak 1, 2, 3 and 5 of the
    -- row.
    -- Hak 1: "Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia
    -- dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di
    -- Indonesia". Hak 2: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan
    -- teman". Hak 3: "Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang
    -- keimigrasian". Hak 5: "Menerima upah atas pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia
    -- dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di
    -- Indonesia".
    -- The first stored entry ("Bekerja dan berlibur di Indonesia") is wider than the decree and becomes Hak 1; the other two stay. The
    -- decree has no separate ban of the employment relationship for this code: its limit is "tidak terikat kontrak" inside Hak 1 and Hak
    -- 5, with the agreement.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Menerima upah atas pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja dan berlibur di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row E35 (id 282 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E35A (id 283)
    -- allowed_activities: decree, pages 79-80, Hak 2, 3 and 4 of the row (the stored first entry is already Hak 1). Page 80 is an image
    -- with no text layer: it was read from the image by two separate readers, who gave the same words.
    -- Hak 2: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman". Hak
    -- 3: "Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian".
    -- Hak 4: "Menerima upah atas pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara
    -- Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi
    -- di Indonesia".
    -- The decree has no separate ban of the employment relationship for this code: its limit is "tidak terikat kontrak" inside Hak 1 and
    -- Hak 4, with the agreement with Australia and the six months at most.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Menerima upah atas pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 forward: row E35A (id 283 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '497 forward: % of 8 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C7B (id 204)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Kru pertunjukan musik', 'Teknisi, roadie, crew produksi', 'Maksimal 30 hari']::text[],
        last_updated = now()
    WHERE code = 'C7B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Kru pertunjukan musik', 'Teknisi, roadie, crew produksi', 'Maksimal 30 hari', 'Diperkenankan menerima imbalan atau fasilitas atas kegiatan yang dilakukan, tetapi dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row C7B (id 204 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C7C (id 205)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari', 'Diperkenankan menerima imbalan atau fasilitas atas kegiatan yang dilakukan, tetapi dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row C7C (id 205 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8 (id 206)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row C8 (id 206 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8A (id 207)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row C8A (id 207 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C8B (id 208)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row C8B (id 208 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D8 (id 222)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row D8 (id 222 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E35 (id 282)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Bekerja dan berlibur di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Menerima upah atas pekerjaan tertentu selama waktu tertentu sesuai dengan perjanjian antara Indonesia dengan negara lain dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row E35 (id 282 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E35A (id 283)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Membawa keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Menerima upah atas pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '497 rollback: row E35A (id 283 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '497 rollback: % of 8 rows changed', total;
END
$$;
