-- visa_types: the card of the Second Home visa (E33) says about work, study and length of stay what Immigration says (lane fix-visa).
--
-- WHAT: 1 row (E33), two columns.
--   restrictions: "Working without a permit is forbidden" becomes "Work, study or other additional activities only after reporting the
--   additional activity to the immigration office that issued the stay permit", and a second line, as in E33E, "Before any paid activity
--   the case is checked with us".
--   allowed_activities: "Stay of 5-10 years" becomes "First stay permit of at most 5 years, can be extended; all stay permits together
--   not more than 10 years".
--
-- WHY: the official page (imigrasi.go.id, detail-visa/e33-visa-rumah-kedua, read again on 2026-12-25) says "anda juga dapat melakukan
-- kegiatan bekerja, menempuh pendidikan atau kegiatan lainnya dengan melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang
-- menerbitkan izin tinggal" and "izin tinggal pertama dengan masa berlaku paling lama 5 tahun dan dapat diperpanjang dengan ketentuan
-- keseluruhan Izin Tinggal di Wilayah Indonesia tidak lebih dari 10 (sepuluh) tahun". The owner decided on 2026-12-25 to write it so.
--
-- GUARD: one UPDATE per row, WHERE code (the primary key of production is in the comment) and the changed column IS NOT DISTINCT FROM its
-- stored value, read from production on 2026-12-25. A row that is missing, or edited since, is SKIPPED with a NOTICE. The file holds no
-- RAISE EXCEPTION, because apply-all runs it on a fresh database in CI and in every deploy.
--
-- NOT HERE: E33E already says it (id 278); E33F and E33G do not get it, because their official pages do not say it.
--
-- EXPECTED: 2 updates of the same row on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E33 (id 273)
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, menempuh pendidikan atau kegiatan tambahan lainnya hanya setelah melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Sebelum kegiatan berbayar, kasusnya diperiksa bersama kami', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja tanpa izin', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '511 forward: row E33 (id 273 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33 (id 273)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Izin tinggal pertama paling lama 5 tahun, dapat diperpanjang; keseluruhan izin tinggal tidak lebih dari 10 tahun']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Tinggal 5-10 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '511 forward: row E33 (id 273 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '511 forward: % of 2 rows changed', total;
END
$$;

-- === ROLLBACK ===
DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E33 (id 273)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja tanpa izin', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, menempuh pendidikan atau kegiatan tambahan lainnya hanya setelah melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Sebelum kegiatan berbayar, kasusnya diperiksa bersama kami', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '511 rollback: row E33 (id 273 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33 (id 273)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Tinggal 5-10 tahun']::text[],
        last_updated = CURRENT_TIMESTAMP
    WHERE code = 'E33'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Izin tinggal pertama paling lama 5 tahun, dapat diperpanjang; keseluruhan izin tinggal tidak lebih dari 10 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '511 rollback: row E33 (id 273 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '511 rollback: % of 2 rows changed', total;
END
$$;
