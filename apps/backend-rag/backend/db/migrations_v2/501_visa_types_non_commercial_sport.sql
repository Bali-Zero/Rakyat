-- visa_types: C8 and D8 say the non-commercial sport of the decree (lane fix-visa).
--
-- WHAT: allowed_activities alone, on 2 rows. The first entry becomes the activity of the decree: non-commercial sport on the invitation
-- of the Indonesian government, at an international championship or at an event of an international sports organization. On C8 the
-- three generic entries ("Sports activities in Indonesia", "Competitions and tournaments", "Training camps") leave, and the second
-- right of the decree takes their place; on D8 only "non-commercial" enters the first entry. The pay sentence that 497 wrote stays
-- last, unchanged, on both. last_updated is touched on a changed row.
--
-- WHY: without the frame of the decree the generic entries of C8 are wider than it (a commercial tournament, any training camp), and
-- the first entry of D8 left out that the sport is non-commercial.
--
-- SOURCE: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025 on the classification of visas, annex, columns
-- Jenis Kegiatan, Uraian Kegiatan and Hak of each code. Its words and its page are above each UPDATE. The public route serves
-- allowed_activities as stored (knowledge_visa.py, "never projected"), so the stored change is the served one.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and the column IS NOT DISTINCT FROM
-- its stored value, read from the public route on 2026-12-24 at 23:46 WITA. A row that is missing, or edited since, is SKIPPED with a
-- NOTICE naming its code and the other still changes. The file holds no RAISE EXCEPTION, because apply-all runs it on a fresh
-- database in CI and in every deploy.
--
-- NOT HERE: the benefits of C8 and D8 and the restrictions of C8, which this file does not touch; no other column and no other row.
--
-- EXPECTED: 2 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C8 (id 206)
    -- allowed_activities: decree, page 18: Jenis Kegiatan: "Olahraga yang tidak bersifat komersial"; Uraian Kegiatan: "Mengikuti
    -- kegiatan olahraga atas undangan pemerintah Indonesia, kejuaraan olahraga tingkat internasional, atau kegiatan olahraga yang
    -- diselenggarakan oleh organisasi keolahragaan internasional"; Hak: "Melakukan kegiatan yang berhubungan dengan keolahragaan",
    -- "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '501 forward: row C8 (id 206 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- D8 (id 222)
    -- allowed_activities: decree, page 33: Jenis Kegiatan: "Olahraga yang tidak bersifat komersial"; Uraian Kegiatan: "Mengikuti
    -- kegiatan olahraga atas undangan pemerintah Indonesia, kejuaraan olahraga tingkat internasional, atau kegiatan olahraga yang
    -- diselenggarakan oleh organisasi keolahragaan internasional". Only "non-commercial" enters the first entry.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '501 forward: row D8 (id 222 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '501 forward: % of 2 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C8 (id 206)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Sports activities in Indonesia', 'Competitions and tournaments', 'Training camps', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '501 rollback: row C8 (id 206 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- D8 (id 222)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family', 'May receive payment or facilities for the activity carried out, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '501 rollback: row D8 (id 222 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '501 rollback: % of 2 rows changed', total;
END
$$;
