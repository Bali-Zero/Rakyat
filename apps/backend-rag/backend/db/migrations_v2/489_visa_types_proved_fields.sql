-- visa_types: correct the fields that are PROVED wrong against the official visa page or the law (lane fix-visa, owner question 19).
--
-- WHAT: 28 fields on 24 rows of visa_types, in five columns only: benefits (11), name (1),
-- allowed_activities (2), restrictions (2), requirements (12). benefits, allowed_activities, restrictions and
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
--  6. requirements of eleven rows hold a generic placeholder ("Passport valid min 6 months", "Passport photo 4x6 red background",
--     "Return/onward ticket") although the official page has its own list: the list of the page replaces it, complete.
--     Where the page and the regulation contradict each other the words of the regulation are used, and the comment of the row says which line and which
--     article (E31B, E31C, E31E, E31H, E32A, E32B, E32C, E32D, E35). A line that only the page has, and that contradicts nothing, stays.
--     Rows whose saved page has no body (E32E, E32F) and rows without a page are NOT touched.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment above each UPDATE; ids differ on a
-- fresh database) and every changed column IS NOT DISTINCT FROM its stored value (read from the public listing on 2026-12-16).
-- A row that is missing or that someone changed since is SKIPPED with a NOTICE naming its code, as migration 488 does, and the other
-- rows still change: apply-all runs this file on a fresh database in CI and in every deploy, so it never raises. A second run
-- changes 0 rows (the old values are gone); an empty visa_types table passes with 0 rows. The last NOTICE says how many rows changed.
--
-- EXPECTED: 24 rows changed on the first run, 28 fields, 0 on the second. Every source sentence is in the comment above its UPDATE.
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
    -- requirements: the list of the official page of E29, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (7 elements).
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        requirements = ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara;', 'pasfoto berwarna terbaru (setahun terakhir)', 'daftar riwayat hidup (CV)', 'rincian perjalanan (itinerary)', 'Persyaratan khusus: bukti penjaminan dari Penjamin yang merupakan lembaga yang memiliki keterkaitan dalam penelitian ilmiah', 'Persyaratan khusus: Izin dari Badan Riset dan Inovasi Nasional']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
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
    -- E31B (id 256)
    -- requirements: the list of the official page of E31B, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (10 elements).
    -- Two elements come from the law and not from the page. The page of E31B (spouse of a permit holder) opens its list with "Surat permohonan visa
    -- dari suami/istri warga negara Indonesia", the first line of E31A, the spouse of an Indonesian: the client of E31B has no Indonesian spouse.
    -- Permenkumham 22/2023 art. 44(1)(b) asks "bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya", and art. 44(2)(b)
    -- and (3) the valid ITAS or ITAP of the spouse, or the spouse's limited stay visa while there is no permit yet. Permenkumham 11/2024 leaves art. 44.
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Rincian perjalanan (travel itinerary)', 'Persyaratan khusus: Bukti pelaporan atau pencatatan pada perwakilan Republik Indonesia/instansi berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah* jika perkawinan dilakukan di luar wilayah Indonesia;', 'Persyaratan khusus: Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang jika perkawinan dilakukan di wilayah Indonesia.', 'Persyaratan khusus: (Penerjemahan tidak diperlukan jika dokumen berbahasa Inggris)', 'Persyaratan khusus: Izin Tinggal Terbatas atau Izin Tinggal Tetap suami atau istri yang sah dan masih berlaku, atau Visa tinggal terbatas suami atau istri jika belum memiliki izin tersebut']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E31B (id 256 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31C (id 257)
    -- requirements: the list of the official page of E31C, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (9 elements).
    -- One element follows the law where the page leaves an asterisk without its note: Permenkumham 22/2023 art. 45(2)(b)(1) asks the translation
    -- of the marriage certificate "kecuali bahasa Inggris" (not for a document in English).
    UPDATE visa_types SET
        requirements = ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis, (untuk pemegang dokumen perjalanan selain paspor kebangsaan seperti paspor darurat, dokumen identitas, dll harus berlaku selama 12 bulan)', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Bukti kelahiran berupa Akta kelahiran yang dikeluarkan oleh kementerian atau lembaga berwenang; atau Bukti pelaporan kelahiran pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil (jika Orang Asing lahir di luar wilayah Indonesia).', 'Persyaratan khusus: Bukti perkawinan orang tua berupa: Bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali bahasa Inggris; atau Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang (jika perkawinan dilakukan di wilayah Indonesia).', 'Persyaratan khusus: Kartu Keluarga (KK) ayah/ibu Warga Negara Indonesia.']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E31C (id 257 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    -- requirements: the list of the official page of E31D, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (10 elements).
    UPDATE visa_types SET
        requirements = ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis, (untuk pemegang dokumen perjalanan selain paspor kebangsaan seperti paspor darurat, dokumen identitas, dll harus berlaku selama 12 bulan)', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Bukti kelahiran berupa:Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah*.', 'Persyaratan khusus: Bukti perkawinan orang tua berupa: Bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah*; atau Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang (jika perkawinan dilakukan di wilayah Indonesia).', 'Persyaratan khusus: Kartu Keluarga (KK) ayah/ibu Warga Negara Indonesia.', 'Persyaratan khusus: *tidak diperlukan jika dokumen dalam bahasa Inggris']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E31D (id 258 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31E (id 259)
    -- requirements: the list of the official page of E31E, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (9 elements).
    -- Two elements name the papers of Permenkumham 22/2023 art. 47(2)(a) and (b), "akta kelahiran" and "akta perkawinan atau buku nikah orang tua"; the page
    -- says "Surat keterangan lahir" and "Surat keterangan nikah atau buku nikah" and leaves out that the marriage is the parents'.
    UPDATE visa_types SET
        requirements = ARRAY['Bukti jaminan dari Penjamin (WNI) atau pernyataan komitmen orang tuanya (WNA)', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Akta perkawinan atau buku nikah orang tua yang telah diterjemahkan ke dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali yang ditulis dalam bahasa Inggris.', 'Persyaratan khusus: Akta kelahiran yang telah diterjemahkan ke dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali yang ditulis dalam bahasa Inggris.', 'Persyaratan khusus: Izin Tinggal Terbatas/Izin Tinggal Tetap atau Visa Tinggal Terbatas milik orang tua yang masih berlaku.']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E31E (id 259 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31H (id 262)
    -- requirements: the list of the official page of E31H, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (8 elements).
    -- Two elements follow the law and not the page. The page asks a commitment of the PARENT (the line of E31E); here the parent joins the child, and
    -- Permenkumham 11/2024 art. 50(1)(b) asks "bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian anaknya"; the birth certificate is the child's (art. 50(2)(a)).
    UPDATE visa_types SET
        requirements = ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian anaknya', 'Persyaratan khusus: Akta kelahiran anak yang telah diterjemahkan ke dalam Bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam Bahasa Inggris', 'Persyaratan khusus: Izin Tinggal Terbatas/Izin Tinggal Tetap atau Visa Tinggal Terbatas yang masih berlaku milik anak.']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E31H (id 262 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32A (id 265)
    -- requirements: the list of the official page of E32A, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (22 elements).
    -- Two elements follow the law and not the page: the page asks for documents proving that the foreigner "adalah warga negara Indonesia" (is an
    -- Indonesian citizen), but the visa is for a former citizen: Permenkumham 22/2023 art. 54(3) says "pernah menjadi warga negara Indonesia".
    -- The 90 days run from the day the permit is given (art. 54(2) "terhitung sejak tanggal diberikannya Izin Tinggal Terbatas"), not from the entry as the page says.
    -- The amounts are those of the page: art. 54(5) lets the Director General change the ones written in the regulation.
    UPDATE visa_types SET
        requirements = ARRAY['Paspor Kebangsaan yang sah dan masih berlaku paling singkat 6 (enam) bulan;', 'bukti Jaminan Keimigrasian;', 'bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia;', 'pasfoto berwarna terbaru; dan', 'dokumen lain untuk menerangkan maksud/tujuan kedatangan Orang Asing.', 'Persyaratan khusus: Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus: pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); atau', 'Persyaratan khusus: pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika),', 'Persyaratan khusus: Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus: Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: Bukti kepemilikan reksa dana di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); atau', 'Persyaratan khusus: Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika),', 'Persyaratan khusus: Dokumen lain yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: kartu tanda penduduk;', 'Persyaratan khusus: kartu keluarga;', 'Persyaratan khusus: akta kelahiran;', 'Persyaratan khusus: Paspor;', 'Persyaratan khusus: ijazah pendidikan formal; atau', 'Persyaratan khusus: sertipikat hak milik atas tanah']::text[],
        last_updated = now()
    WHERE code = 'E32A'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E32A (id 265 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32B (id 266)
    -- requirements: the list of the official page of E32B, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (30 elements).
    -- Three elements follow the law and not the page. The 90 days run from the day the permit is given, not from the entry: "terhitung sejak tanggal
    -- diberikannya Izin Tinggal Terbatas" (Permenkumham 22/2023 art. 53(2) and 55(2)), twice. The papers that prove the descent are alternatives ("atau" in art. 53(3) and
    -- 55(3)); the page asks the birth certificate AND a second paper, so its "dan" and the line that opens the second group are left out.
    -- The amounts are those of the page: art. 53(5) and 55(5) let the Director General change the ones written in the regulation.
    UPDATE visa_types SET
        requirements = ARRAY['Paspor Kebangsaan yang sah dan masih berlaku paling singkat 6 (enam) bulan;', 'bukti Jaminan Keimigrasian;', 'bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia;', 'pasfoto berwarna terbaru; dan', 'dokumen lain untuk menerangkan maksud/tujuan kedatangan Orang Asing', 'Persyaratan khusus (Visa 5 Tahun): Bukti Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$30.000 (tiga puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 5 Tahun): Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$30.000 (tiga puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 10 Tahun): Bukti Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$60.000 (enam puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 10 Tahun): Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan reksa dana di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$60.000 (enam puluh ribu dolar Amerika),', 'Persyaratan khusus: Dokumen lain yang membuktikan bahwa Orang Asing adalah keturunan keluarga sedarah paling banyak derajat kedua dari eks Warga Negara Indonesia, antara lain:', 'Persyaratan khusus: akta kelahiran;', 'Persyaratan khusus: kartu keluarga;', 'Persyaratan khusus: buku nikah atau akta perkawinan yang diterbitkan oleh kementerian atau lembaga berwenang; atau', 'Persyaratan khusus: dokumen lain yang membuktikan dan menjelaskan hubungan kekeluargaan dengan eks Warga Negara Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E32B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E32B (id 266 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32C (id 267)
    -- requirements: the list of the official page of E32C, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (13 elements).
    -- Two elements follow the law and not the page. The page opens with the guarantee line of E31E (a child of a permit holder), "atau pernyataan
    -- komitmen orang tuanya (WNA)": for a former citizen staying 2 years Permenkumham 22/2023 art. 51(1)(b) asks "bukti penjaminan dari Penjamin".
    -- The documents prove that the foreigner "pernah menjadi warga negara Indonesia" (art. 51(2)), not "adalah" as the page says.
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Dokumen yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: a) Kartu Tanda Penduduk;', 'Persyaratan khusus: b) Akta Kelahiran;', 'Persyaratan khusus: c) Kartu Keluarga;', 'Persyaratan khusus: d) Paspor Republik Indonesia;', 'Persyaratan khusus: e) Ijazah, atau', 'Persyaratan khusus: f) Sertifikat hak atas tanah']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E32C (id 267 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32D (id 268)
    -- requirements: the list of the official page of E32D, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (17 elements).
    -- Three elements follow the law and not the page. The page says no sponsor is needed and then opens with the guarantee line of E31E: for a former
    -- citizen staying 1 year without a sponsor Permenkumham 22/2023 art. 52(1)(b) asks "bukti Jaminan Keimigrasian". The documents prove that the
    -- foreigner "pernah menjadi warga negara Indonesia" (art. 52(3)), not "adalah" as the page says. The amount is the page's (art. 52(5)).
    -- The 90 days run from the day the permit is given (art. 52(2)), not from the entry as the page says.
    UPDATE visa_types SET
        requirements = ARRAY['Bukti Jaminan Keimigrasian', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Anda juga harus memenuhi:', 'Persyaratan khusus: Pernyataan komitmen yang harus diselesaikan dalam waktu paling lama 90 (sembilan puluh) hari sejak tanggal diberikannya Izin Tinggal Terbatas, seperti:', 'Persyaratan khusus: Pernyataan kesanggupan untuk membeli surat berharga negara Indonesia, saham pada perusahaan terbuka di Indonesia, reksa dana pada perusahaan terbuka di Indonesia, atau menyimpan dana dalam bentuk deposito pada bank milik negara dengan jumlah paling sedikit US$10.000 (sepuluh ribu dollar Amerika Serikat)', 'Persyaratan khusus: Pernyataan komitmen untuk mengendapkan nilai Jaminan Imigrasi sebesar US$10.000 (sepuluh ribu dolar Amerika Serikat),', 'Persyaratan khusus: Dokumen yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: a) Kartu Tanda Penduduk;', 'Persyaratan khusus: b) Akta Kelahiran;', 'Persyaratan khusus: c) Kartu Keluarga;', 'Persyaratan khusus: d) Paspor Republik Indonesia;', 'Persyaratan khusus: e) Ijazah, atau', 'Persyaratan khusus: f) Sertifikat hak atas tanah']::text[],
        last_updated = now()
    WHERE code = 'E32D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 forward: row E32D (id 268 in production) skipped: it is missing or does not hold the expected old values';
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
    -- requirements: the list of the official page of E35, general and special requirements, one element per line of the page; special ones start with "Persyaratan khusus" as in the rows already corrected (7 elements).
    -- One line of the page is left out: "Surat penjaminan dari Penjamin". Permenkumham 11/2024 art. 65(1)(b) asks a "bukti jaminan Keimigrasian" and art. 1 no. 19 defines
    -- it "sebagai pengganti Penjamin" (in place of a sponsor); art. 65(2) says it is the statement of the authority of the country of origin, which the list has.
    UPDATE visa_types SET
        name = 'E35 - Working Holiday KITAS',
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[],
        requirements = ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening).', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama.', 'Persyaratan khusus: Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND name IS NOT DISTINCT FROM 'E35 - Second Home KITAS (Variant)'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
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
    RAISE NOTICE '489 forward: % of 24 rows changed', total;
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
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara;', 'pasfoto berwarna terbaru (setahun terakhir)', 'daftar riwayat hidup (CV)', 'rincian perjalanan (itinerary)', 'Persyaratan khusus: bukti penjaminan dari Penjamin yang merupakan lembaga yang memiliki keterkaitan dalam penelitian ilmiah', 'Persyaratan khusus: Izin dari Badan Riset dan Inovasi Nasional']::text[];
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
    -- E31B (id 256)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Rincian perjalanan (travel itinerary)', 'Persyaratan khusus: Bukti pelaporan atau pencatatan pada perwakilan Republik Indonesia/instansi berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah* jika perkawinan dilakukan di luar wilayah Indonesia;', 'Persyaratan khusus: Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang jika perkawinan dilakukan di wilayah Indonesia.', 'Persyaratan khusus: (Penerjemahan tidak diperlukan jika dokumen berbahasa Inggris)', 'Persyaratan khusus: Izin Tinggal Terbatas atau Izin Tinggal Tetap suami atau istri yang sah dan masih berlaku, atau Visa tinggal terbatas suami atau istri jika belum memiliki izin tersebut']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E31B (id 256 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31C (id 257)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis, (untuk pemegang dokumen perjalanan selain paspor kebangsaan seperti paspor darurat, dokumen identitas, dll harus berlaku selama 12 bulan)', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Bukti kelahiran berupa Akta kelahiran yang dikeluarkan oleh kementerian atau lembaga berwenang; atau Bukti pelaporan kelahiran pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil (jika Orang Asing lahir di luar wilayah Indonesia).', 'Persyaratan khusus: Bukti perkawinan orang tua berupa: Bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali bahasa Inggris; atau Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang (jika perkawinan dilakukan di wilayah Indonesia).', 'Persyaratan khusus: Kartu Keluarga (KK) ayah/ibu Warga Negara Indonesia.']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E31C (id 257 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis, (untuk pemegang dokumen perjalanan selain paspor kebangsaan seperti paspor darurat, dokumen identitas, dll harus berlaku selama 12 bulan)', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Bukti kelahiran berupa:Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah*.', 'Persyaratan khusus: Bukti perkawinan orang tua berupa: Bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah*; atau Buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang (jika perkawinan dilakukan di wilayah Indonesia).', 'Persyaratan khusus: Kartu Keluarga (KK) ayah/ibu Warga Negara Indonesia.', 'Persyaratan khusus: *tidak diperlukan jika dokumen dalam bahasa Inggris']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E31D (id 258 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31E (id 259)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti jaminan dari Penjamin (WNI) atau pernyataan komitmen orang tuanya (WNA)', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Akta perkawinan atau buku nikah orang tua yang telah diterjemahkan ke dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali yang ditulis dalam bahasa Inggris.', 'Persyaratan khusus: Akta kelahiran yang telah diterjemahkan ke dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali yang ditulis dalam bahasa Inggris.', 'Persyaratan khusus: Izin Tinggal Terbatas/Izin Tinggal Tetap atau Visa Tinggal Terbatas milik orang tua yang masih berlaku.']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E31E (id 259 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31H (id 262)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian anaknya', 'Persyaratan khusus: Akta kelahiran anak yang telah diterjemahkan ke dalam Bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam Bahasa Inggris', 'Persyaratan khusus: Izin Tinggal Terbatas/Izin Tinggal Tetap atau Visa Tinggal Terbatas yang masih berlaku milik anak.']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E31H (id 262 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32A (id 265)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32A'
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor Kebangsaan yang sah dan masih berlaku paling singkat 6 (enam) bulan;', 'bukti Jaminan Keimigrasian;', 'bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia;', 'pasfoto berwarna terbaru; dan', 'dokumen lain untuk menerangkan maksud/tujuan kedatangan Orang Asing.', 'Persyaratan khusus: Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus: pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); atau', 'Persyaratan khusus: pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika),', 'Persyaratan khusus: Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus: Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika);', 'Persyaratan khusus: Bukti kepemilikan reksa dana di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); atau', 'Persyaratan khusus: Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika),', 'Persyaratan khusus: Dokumen lain yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: kartu tanda penduduk;', 'Persyaratan khusus: kartu keluarga;', 'Persyaratan khusus: akta kelahiran;', 'Persyaratan khusus: Paspor;', 'Persyaratan khusus: ijazah pendidikan formal; atau', 'Persyaratan khusus: sertipikat hak milik atas tanah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E32A (id 265 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32B (id 266)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor Kebangsaan yang sah dan masih berlaku paling singkat 6 (enam) bulan;', 'bukti Jaminan Keimigrasian;', 'bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia;', 'pasfoto berwarna terbaru; dan', 'dokumen lain untuk menerangkan maksud/tujuan kedatangan Orang Asing', 'Persyaratan khusus (Visa 5 Tahun): Bukti Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 5 Tahun): pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$30.000 (tiga puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 5 Tahun): Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 5 Tahun): Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$30.000 (tiga puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 10 Tahun): Bukti Jaminan Keimigrasian dengan melampirkan Surat Pernyataan Komitmen akan menanamkan investasi di Indonesia sebagai berikut:', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 10 Tahun): pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$60.000 (enam puluh ribu dolar Amerika),', 'Persyaratan khusus (Visa 10 Tahun): Pernyataan Komitmen diatas, harus dipenuhi dan dilaporkan ke Kantor Imigrasi yang menerbitkan Izin Tinggal Terbatas dalam waktu paling lama 90 hari terhitung sejak tanggal diberikannya Izin Tinggal Terbatas dengan melampirkan:', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan obligasi pemerintah Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan saham pada perusahaan terbuka di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika);', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan reksa dana di Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika); atau', 'Persyaratan khusus (Visa 10 Tahun): Bukti kepemilikan dana berupa deposito pada bank milik negara paling sedikit US$60.000 (enam puluh ribu dolar Amerika),', 'Persyaratan khusus: Dokumen lain yang membuktikan bahwa Orang Asing adalah keturunan keluarga sedarah paling banyak derajat kedua dari eks Warga Negara Indonesia, antara lain:', 'Persyaratan khusus: akta kelahiran;', 'Persyaratan khusus: kartu keluarga;', 'Persyaratan khusus: buku nikah atau akta perkawinan yang diterbitkan oleh kementerian atau lembaga berwenang; atau', 'Persyaratan khusus: dokumen lain yang membuktikan dan menjelaskan hubungan kekeluargaan dengan eks Warga Negara Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E32B (id 266 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32C (id 267)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Dokumen yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: a) Kartu Tanda Penduduk;', 'Persyaratan khusus: b) Akta Kelahiran;', 'Persyaratan khusus: c) Kartu Keluarga;', 'Persyaratan khusus: d) Paspor Republik Indonesia;', 'Persyaratan khusus: e) Ijazah, atau', 'Persyaratan khusus: f) Sertifikat hak atas tanah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E32C (id 267 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32D (id 268)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti Jaminan Keimigrasian', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Anda juga harus memenuhi:', 'Persyaratan khusus: Pernyataan komitmen yang harus diselesaikan dalam waktu paling lama 90 (sembilan puluh) hari sejak tanggal diberikannya Izin Tinggal Terbatas, seperti:', 'Persyaratan khusus: Pernyataan kesanggupan untuk membeli surat berharga negara Indonesia, saham pada perusahaan terbuka di Indonesia, reksa dana pada perusahaan terbuka di Indonesia, atau menyimpan dana dalam bentuk deposito pada bank milik negara dengan jumlah paling sedikit US$10.000 (sepuluh ribu dollar Amerika Serikat)', 'Persyaratan khusus: Pernyataan komitmen untuk mengendapkan nilai Jaminan Imigrasi sebesar US$10.000 (sepuluh ribu dolar Amerika Serikat),', 'Persyaratan khusus: Dokumen yang membuktikan bahwa Orang Asing tersebut pernah menjadi warga negara Indonesia, antara lain:', 'Persyaratan khusus: a) Kartu Tanda Penduduk;', 'Persyaratan khusus: b) Akta Kelahiran;', 'Persyaratan khusus: c) Kartu Keluarga;', 'Persyaratan khusus: d) Paspor Republik Indonesia;', 'Persyaratan khusus: e) Ijazah, atau', 'Persyaratan khusus: f) Sertifikat hak atas tanah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '489 rollback: row E32D (id 268 in production) skipped: it is missing or does not hold the expected new values';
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
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND name IS NOT DISTINCT FROM 'E35 - Working Holiday KITAS'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis,', 'rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening).', 'pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Persyaratan khusus: Surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama.', 'Persyaratan khusus: Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[];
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
    RAISE NOTICE '489 rollback: % of 24 rows changed', total;
END
$$;
