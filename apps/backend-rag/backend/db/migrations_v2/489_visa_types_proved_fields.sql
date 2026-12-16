-- visa_types: correct the fields that are PROVED wrong against the official visa page or the law (lane fix-visa, owner question 19).
--
-- WHAT: 17 fields on 15 rows of visa_types, in five columns only: benefits (11), name (1),
-- allowed_activities (2), restrictions (2), requirements (1). benefits, allowed_activities, restrictions and
-- requirements are TEXT[] (name is VARCHAR); last_updated is touched on a changed row, as migration 488 does. Nothing in duration,
-- extensions, stay, costs (cost_visa is the Bali Zero price, not the state fee), processing_*, process_steps, metadata, law_card,
-- card_sha256 or house_activities. Nothing about prices or processing times; stay and permission to
-- work only where the General of the campaign decided it (the free-text line of C22A and the restriction of C7).
--
-- WHY:
--  1. benefits: eleven rows promise "Path to KITAP" to a visa that is not on the closed list of the visas that pass to a permanent
--     stay permit (Permenkumham 22/2023 art. 173; Permenkumham 11/2024 art. 120(1)). Only that element is removed; the other two stay.
--     The activity of each code is the one of the official classification of visas, Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of
--     2 May 2025, annex: E26 "Bergabung untuk bekerja di atas kapal, alat apung, atau instalasi", E29 scientific research, E30, E30A, E30B, E30E and E30F
--     "Mengikuti pendidikan", E33G "Pekerja jarak jauh", E34 "Menjalani pengobatan", E35 and E35A "Kemudahan bekerja saat berlibur".
--  2. name of E35: the stored name says Second Home, the official page is the working holiday visa.
--  3. C11: the stored activities (social and cultural visits) are those of another visa; the page says exhibitor at meetings,
--     incentives, conventions and exhibitions. The stored "No business activities" becomes the sentence of the page.
--  4. C7C: "Portfolio or proof of talent" is not asked by the page; the invitation of the organiser, or the visa request of the
--     impresario with the contract, is.
--  5. C7: "Cannot receive Indonesian salary" hides that the page allows a payment for the activity. C22A: "Valid 60 days, extendable to
--     180 days" contradicts the page and the other columns of the same row.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment above each UPDATE; ids differ on a
-- fresh database) and every changed column IS NOT DISTINCT FROM its stored value (read from the public listing on 2026-12-16).
-- A row that is missing or that someone changed since is SKIPPED with a NOTICE naming its code, as migration 488 does, and the other
-- rows still change: apply-all runs this file on a fresh database in CI and in every deploy, so it never raises. A second run
-- changes 0 rows (the old values are gone); an empty visa_types table passes with 0 rows. The last NOTICE says how many rows changed.
--
-- EXPECTED: 15 rows changed on the first run, 17 fields, 0 on the second. Every source sentence is in the comment above its UPDATE.
-- Undo: the section below the marker puts the exact stored values back, guarded on the new ones; a row that is missing or was edited
-- since is skipped with a NOTICE in the same way.
--
-- Not here: the hand-run seed migrations/scripts/seed_visa_types_complete_2026.py is left as it is (hand-run, as
-- migration 488 says; if someone ran it, it would overwrite name and requirements of the rows it holds, 488 included).

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C11 (id 181)
    -- allowed_activities: official page of C11, "Mengikuti : pertemuan, insentif, konvensi, dan pameran (meeting, incentive, convention, and exhibition) untuk memasarkan barang atau jasa (exhibitor). Termasuk dengan visa ini anda dapat berwisata serta mengunjungi teman dan keluarga."
    -- restrictions: official page of C11, "Orang Asing dengan izin tinggal dari Visa C11 tidak diperkenankan menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia. Juga tidak dibolehkan melakukan penjualan barang atau jasa, kecuali diperlukan sebagai bagian dari pameran yang diikuti." "No work permitted" and "Cannot exceed validity period" stay as they are.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in meetings, incentives, conventions and exhibitions to market goods or services (as an exhibitor)', 'Tourism and visiting friends and family']::text[],
        restrictions = ARRAY['No work permitted', 'Must not receive payment, wages or the like from a person or company in Indonesia; must not sell goods or services, except as needed for the exhibition joined', 'Cannot exceed validity period']::text[],
        last_updated = now()
    WHERE code = 'C11'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Social and cultural visits', 'Visiting family and friends', 'Attending social/cultural events', 'Non-commercial purposes only']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'No business activities', 'Cannot exceed validity period']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row C11 (id 181 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C7 (id 202)
    -- restrictions: official page of C7, "Orang Asing dengan izin tinggal dari visa ini diperkenankan menerima imbalan atau fasilitas atas atas
    -- aktivitasnya. Namun dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia". It touches permission to work: decided
    -- by the General of the campaign on 2026-12-16. The official classification (M.IP-08.GR.01.01 of 2025, annex, C7) says the same: among the rights
    -- "Menerima imbalan atau fasilitas atas kegiatan yang dilakukan", among the prohibitions "Bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        restrictions = ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C7'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Event-based permit', 'Cannot receive Indonesian salary']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row C7 (id 202 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C22A (id 195)
    -- allowed_activities, last element only: official page of C22A, "Anda dapat tinggal di Indonesia maksimal 180 hari, dihitung sejak tanggal
    -- kedatangan" and "jangka waktu 180 Hari setiap kali perpanjangan [...] keseluruhan Izin Tinggal di Wilayah Indonesia tidak lebih dari 12 (dua belas)
    -- bulan". The columns duration and total_stay of this row already say the same. It touches the stay: decided by the General on 2026-12-16.
    UPDATE visa_types SET
        allowed_activities = ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[],
        last_updated = now()
    WHERE code = 'C22A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'Valid 60 days, extendable to 180 days']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row C22A (id 195 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C7C (id 205)
    -- requirements: official page of C7C, special requirements: "surat undangan dari penyelenggara kegiatan (bagi pelaku kegiatan seni dan budaya yang bersifat umum); atau surat permohonan visa dari impresariat dan kontrak kerja sama penampil dengan penyelenggara kegiatan (bagi penampil musik atau pendukung)." Only the third element changes.
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid for at least 6 months', 'Sponsor letter', 'Surat undangan dari penyelenggara kegiatan (bagi pelaku kegiatan seni dan budaya yang bersifat umum); atau surat permohonan visa dari impresariat dan kontrak kerja sama penampil dengan penyelenggara kegiatan (bagi penampil musik atau pendukung)']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Sponsor letter', 'Portfolio or proof of talent']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row C7C (id 205 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E26 (id 238)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter c; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: work on ships, floating equipment or offshore installations).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E26'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E26 (id 238 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E29 (id 248)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter f; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: scientific research).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E29 (id 248 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30 (id 249)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter g; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: following education).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E30 (id 249 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30A (id 250)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter g; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: following education).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E30A (id 250 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30B (id 251)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter g; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: following education).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E30B (id 251 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30E (id 252)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter g; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: following education).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E30E (id 252 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30F (id 253)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter g; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: following education).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E30F (id 253 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E33G (id 280)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter j no. 5; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: remote worker, not among nos. 1-4 of the second home that art. 120(1) names).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E33G'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E33G (id 280 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E34 (id 281)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter k; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: undergoing medical treatment).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E34'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E34 (id 281 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E35 (id 282)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter l; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: working while on holiday).
    -- name: the official page of E35 is titled "E35 Visa Kemudahan Bekerja Saat Berlibur" (working holiday visa); the stored name says Second Home. Form of the neighbour E35A kept.
    UPDATE visa_types SET
        name = 'E35 - Working Holiday KITAS',
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND name IS NOT DISTINCT FROM 'E35 - Second Home KITAS (Variant)'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E35 (id 282 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E35A (id 283)
    -- benefits: drop "Path to KITAP" only. Source: Permenkumham 11/2024 art. 33(2) letter l; not in the closed list of art. 120(1) of the same regulation nor of Permenkumham 22/2023 art. 173 (activity: working while on holiday).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E35A (id 283 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    RAISE NOTICE '489 forward: % of 15 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C11 (id 181)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Social and cultural visits', 'Visiting family and friends', 'Attending social/cultural events', 'Non-commercial purposes only']::text[],
        restrictions = ARRAY['No work permitted', 'No business activities', 'Cannot exceed validity period']::text[],
        last_updated = now()
    WHERE code = 'C11'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in meetings, incentives, conventions and exhibitions to market goods or services (as an exhibitor)', 'Tourism and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not receive payment, wages or the like from a person or company in Indonesia; must not sell goods or services, except as needed for the exhibition joined', 'Cannot exceed validity period']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row C11 (id 181 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C7 (id 202)
    UPDATE visa_types SET
        restrictions = ARRAY['Event-based permit', 'Cannot receive Indonesian salary']::text[],
        last_updated = now()
    WHERE code = 'C7'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Event-based permit', 'May receive payment or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row C7 (id 202 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C22A (id 195)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'Valid 60 days, extendable to 180 days']::text[],
        last_updated = now()
    WHERE code = 'C22A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row C22A (id 195 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C7C (id 205)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid for at least 6 months', 'Sponsor letter', 'Portfolio or proof of talent']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Sponsor letter', 'Surat undangan dari penyelenggara kegiatan (bagi pelaku kegiatan seni dan budaya yang bersifat umum); atau surat permohonan visa dari impresariat dan kontrak kerja sama penampil dengan penyelenggara kegiatan (bagi penampil musik atau pendukung)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row C7C (id 205 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E26 (id 238)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E26'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E26 (id 238 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E29 (id 248)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E29 (id 248 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30 (id 249)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E30 (id 249 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30A (id 250)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E30A (id 250 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30B (id 251)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E30B (id 251 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30E (id 252)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E30E (id 252 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30F (id 253)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E30F (id 253 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E33G (id 280)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E33G'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E33G (id 280 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E34 (id 281)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E34'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E34 (id 281 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E35 (id 282)
    UPDATE visa_types SET
        name = 'E35 - Second Home KITAS (Variant)',
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND name IS NOT DISTINCT FROM 'E35 - Working Holiday KITAS'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E35 (id 282 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E35A (id 283)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E35A (id 283 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    RAISE NOTICE '489 rollback: % of 15 rows changed', total;
END
$$;
