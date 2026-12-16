-- visa_types: the requirements of eight visas, from the article of the law and the official page (lane fix-visa).
--
-- WHAT: the column requirements (TEXT[]) of 8 rows: E29, E31B, E31C, E31D, E31E, E31H, E32C, E35. Nothing else is written but
-- last_updated: no duration, extension, stay, cost, price, processing time, name, activity or restriction.
--
-- WHY: the eight rows hold the same three placeholder lines (passport of 6 months, photo 4x6 with a red background, return
-- ticket). Two of them are asked by no source for these visas, and what the visa does ask (the guarantee, the proof of the
-- family tie, the proof of former citizenship) is missing. Clients read the list through GET /api/knowledge/visa.
--
-- SOURCES: Permenkumham 22/2023 (E29 art. 41, E31B art. 44, E31C art. 45, E31D art. 46, E31E art. 47, E32C art. 51), Permenkumham
-- 11/2024 for the articles it rewrote (E31H art. 50, E35 art. 65), and the official page of each visa on www.imigrasi.go.id, read on
-- 2026-12-16 (E29 and E35: 2026-12-15). Where the law and the page word a thing differently the law's words are used; a paper that only
-- the page asks (curriculum, itinerary, the details of a paper) stays and is marked "page only" above its UPDATE. Alternatives
-- are one element, so that no line alone reads as one more paper to bring.
--
-- E32C, passport: the text of art. 51(1)(a) reads "6 (dua belas) bulan", six in figures and twelve in words. The page asks six
-- months and six is what the row said: this migration does not change it.
--
-- Not here: E32A, E32B and E32D. The law and the official page give different amounts and instruments of the guarantee: their
-- rows stay as they are until the owner decides.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment; ids differ on a fresh database) and
-- the column IS NOT DISTINCT FROM its stored value (read from the public listing on 2026-12-16). A row that is missing or that
-- someone changed since is SKIPPED with a NOTICE naming its code, as migrations 488 and 489 do, and the others still change: apply-all
-- runs this file on a fresh database in CI and in every deploy, so it never raises. A second run changes 0 rows.
--
-- EXPECTED: 8 rows changed on the first run, 0 on the second. Undo: the section below the marker puts the stored list back, guarded
-- on the new one.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E29 (id 248)
    -- Permenkumham 22/2023 art. 41 and the official page of E29. Element by element: 1 law and page (1.a); 2 law and page (1.b); 3 law
    -- and page (1.c); 4 law and page (1.d); 5 law and page (2); 6 page only; 7 page only.
    UPDATE visa_types SET
        requirements = ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti penjaminan dari Penjamin yang merupakan lembaga yang memiliki keterkaitan dalam penelitian ilmiah', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Keterangan dari instansi yang berwenang di bidang penelitian ilmiah (Izin dari Badan Riset dan Inovasi Nasional)', 'Daftar riwayat hidup (CV)', 'Rincian perjalanan (itinerary)']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E29 (id 248 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31B (id 256)
    -- Permenkumham 22/2023 art. 44 and the official page of E31B. Element by element: 1 law (1.b); 2 law and page (1.a); 3 law and
    -- page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2.a); 8 page only; 9 law (2.b, 3).
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Rincian perjalanan (travel itinerary)', 'Akta perkawinan atau buku nikah yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris; jika perkawinan dilakukan di wilayah Indonesia, dokumen diterbitkan oleh kementerian atau lembaga berwenang', 'Bukti pelaporan atau pencatatan pada perwakilan Republik Indonesia/instansi berwenang di bidang pencatatan sipil, jika perkawinan dilakukan di luar wilayah Indonesia', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap suami atau istri yang sah dan masih berlaku; jika suami atau istri belum memilikinya, dapat digantikan dengan Visa tinggal terbatas suami atau istri']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E31B (id 256 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31C (id 257)
    -- Permenkumham 22/2023 art. 45 and the official page of E31C. Element by element: 1 law and page (1.b); 2 law and page (1.a); 3
    -- law and page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2.a); 8 law and page (2.b); 9 law and page
    -- (2.c).
    UPDATE visa_types SET
        requirements = ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Bukti kelahiran berupa: akta kelahiran yang dikeluarkan oleh kementerian atau lembaga berwenang; atau bukti pelaporan kelahiran pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil, dalam hal Orang Asing lahir di luar Wilayah Indonesia', 'Bukti perkawinan orang tua berupa: bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil, dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali bahasa Inggris; atau buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang, dalam hal perkawinan dilakukan di Wilayah Indonesia', 'Kartu keluarga ayah atau ibu warga negara Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E31C (id 257 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    -- Permenkumham 22/2023 art. 46 and the official page of E31D. Element by element: 1 law and page (1.b); 2 law and page (1.a); 3
    -- law and page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2.a); 8 law and page (2.b); 9 law and page
    -- (2.c).
    UPDATE visa_types SET
        requirements = ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Bukti perkawinan orang tua berupa: bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali dalam bahasa Inggris, dalam hal perkawinan dilakukan di luar Wilayah Indonesia; atau buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang, dalam hal perkawinan dilakukan di Wilayah Indonesia', 'Kartu keluarga ayah atau ibu warga negara Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E31D (id 258 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31E (id 259)
    -- Permenkumham 22/2023 art. 47 and the official page of E31E. Element by element: 1 law (1.b); 2 law and page (1.a); 3 law and
    -- page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2.a); 8 law and page (2.b); 9 law and page (2.c, 3);
    -- 10 law (4,5).
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian orang tuanya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Akta perkawinan atau buku nikah orang tua yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap orang tua yang masih berlaku; jika ayah dan/atau ibu belum memilikinya, dapat digantikan dengan Visa tinggal terbatas ayah dan/atau ibu', 'Dalam hal pertimbangan kemanusiaan dan kesehatan, batasan usia (belum berusia 18 tahun) tidak berlaku, dibuktikan dengan: bukti keterangan kondisi medis; atau bukti dalam pengampuan, yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E31E (id 259 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31H (id 262)
    -- Permenkumham 11/2024 art. 50 and the official page of E31H. Element by element: 1 law (1.b); 2 law and page (1.a); 3 law and
    -- page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2.a); 8 law and page (2.b, 3).
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian anaknya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran anak yang telah diterjemahkan dalam Bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap anak yang masih berlaku; jika anak belum memilikinya, dapat digantikan dengan Visa tinggal terbatas anak']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E31H (id 262 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32C (id 267)
    -- Permenkumham 22/2023 art. 51 and the official page of E32C. Element by element: 1 law (1.b); 2 law and page (1.a); 3 law and
    -- page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (2, 2.a, 2.b, 2.c, 2.d, 2.e, 2.f).
    UPDATE visa_types SET
        requirements = ARRAY['Bukti penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Bukti pernah menjadi warga negara Indonesia, salah satu dari: Kartu Tanda Penduduk; Kartu Keluarga; Akta Kelahiran; Paspor Republik Indonesia; Ijazah; atau sertipikat hak milik atas tanah']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E32C (id 267 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E35 (id 282)
    -- Permenkumham 11/2024 art. 65 and the official page of E35. Element by element: 1 law and page (1.b,2); 2 law and page (1.a); 3
    -- law and page (1.c); 4 law and page (1.d); 5 page only; 6 page only; 7 law and page (3).
    UPDATE visa_types SET
        requirements = ARRAY['Bukti Jaminan Keimigrasian berupa keterangan dari instansi yang berwenang di negara asal Orang Asing (surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama)', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia, berupa rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening)', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 forward: row E35 (id 282 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    RAISE NOTICE '490 forward: % of 8 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E29 (id 248)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E29'
      AND requirements IS NOT DISTINCT FROM ARRAY['Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti penjaminan dari Penjamin yang merupakan lembaga yang memiliki keterkaitan dalam penelitian ilmiah', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Keterangan dari instansi yang berwenang di bidang penelitian ilmiah (Izin dari Badan Riset dan Inovasi Nasional)', 'Daftar riwayat hidup (CV)', 'Rincian perjalanan (itinerary)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E29 (id 248 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31B (id 256)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Rincian perjalanan (travel itinerary)', 'Akta perkawinan atau buku nikah yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris; jika perkawinan dilakukan di wilayah Indonesia, dokumen diterbitkan oleh kementerian atau lembaga berwenang', 'Bukti pelaporan atau pencatatan pada perwakilan Republik Indonesia/instansi berwenang di bidang pencatatan sipil, jika perkawinan dilakukan di luar wilayah Indonesia', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap suami atau istri yang sah dan masih berlaku; jika suami atau istri belum memilikinya, dapat digantikan dengan Visa tinggal terbatas suami atau istri']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E31B (id 256 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31C (id 257)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Bukti kelahiran berupa: akta kelahiran yang dikeluarkan oleh kementerian atau lembaga berwenang; atau bukti pelaporan kelahiran pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil, dalam hal Orang Asing lahir di luar Wilayah Indonesia', 'Bukti perkawinan orang tua berupa: bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil, dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali bahasa Inggris; atau buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang, dalam hal perkawinan dilakukan di Wilayah Indonesia', 'Kartu keluarga ayah atau ibu warga negara Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E31C (id 257 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND requirements IS NOT DISTINCT FROM ARRAY['Surat permohonan visa dari ayah/ibu Warga Negara Indonesia', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Bukti perkawinan orang tua berupa: bukti pelaporan atau pencatatan pada Perwakilan Republik Indonesia atau instansi yang berwenang di bidang pencatatan sipil dan akta perkawinan yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah kecuali dalam bahasa Inggris, dalam hal perkawinan dilakukan di luar Wilayah Indonesia; atau buku nikah atau akta perkawinan yang dikeluarkan oleh kementerian atau lembaga berwenang, dalam hal perkawinan dilakukan di Wilayah Indonesia', 'Kartu keluarga ayah atau ibu warga negara Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E31D (id 258 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31E (id 259)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian orang tuanya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Akta perkawinan atau buku nikah orang tua yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap orang tua yang masih berlaku; jika ayah dan/atau ibu belum memilikinya, dapat digantikan dengan Visa tinggal terbatas ayah dan/atau ibu', 'Dalam hal pertimbangan kemanusiaan dan kesehatan, batasan usia (belum berusia 18 tahun) tidak berlaku, dibuktikan dengan: bukti keterangan kondisi medis; atau bukti dalam pengampuan, yang telah diterjemahkan dalam bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E31E (id 259 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31H (id 262)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian anaknya', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Akta kelahiran anak yang telah diterjemahkan dalam Bahasa Indonesia oleh penerjemah tersumpah, kecuali dalam bahasa Inggris', 'Izin Tinggal Terbatas atau Izin Tinggal Tetap anak yang masih berlaku; jika anak belum memilikinya, dapat digantikan dengan Visa tinggal terbatas anak']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E31H (id 262 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32C (id 267)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti penjaminan dari Penjamin', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup selama berada di wilayah Indonesia berupa rekening koran 3 bulan terakhir atas nama Orang Asing atau penjamin dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Bukti pernah menjadi warga negara Indonesia, salah satu dari: Kartu Tanda Penduduk; Kartu Keluarga; Akta Kelahiran; Paspor Republik Indonesia; Ijazah; atau sertipikat hak milik atas tanah']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E32C (id 267 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E35 (id 282)
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E35'
      AND requirements IS NOT DISTINCT FROM ARRAY['Bukti Jaminan Keimigrasian berupa keterangan dari instansi yang berwenang di negara asal Orang Asing (surat rekomendasi dari Badan Imigrasi di negara yang bekerja sama)', 'Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis', 'Bukti memiliki biaya hidup bagi dirinya dan/atau keluarganya selama berada di Wilayah Indonesia, berupa rekening koran pribadi dengan jumlah minimal USD $2000 (dua ribu Dolar Amerika Serikat) atau jumlah yang setara dalam kurun waktu 3 bulan terakhir (termasuk nama, tanggal periode, dan saldo rekening)', 'Pasfoto berwarna terbaru (setahun terakhir)', 'Daftar riwayat hidup', 'Riwayat perjalanan (itinerary)', 'Sertifikat pendidikan dari perguruan tinggi atau lembaga pendidikan sederajat bagi yang telah lulus, atau surat keterangan sebagai mahasiswa aktif perguruan tinggi sekurang-kurangnya 2 (dua) tahun yang dilengkapi dengan kartu tanda mahasiswa dari perguruan tinggi di negara yang bersangkutan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '490 rollback: row E35 (id 282 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    RAISE NOTICE '490 rollback: % of 8 rows changed', total;
END
$$;
