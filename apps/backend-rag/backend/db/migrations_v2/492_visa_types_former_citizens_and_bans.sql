-- visa_types: former Indonesian citizens and their descendants, the ban on selling, and who a worker's KITAP is for (lane fix-visa).
--
-- WHAT: 31 fields on 22 rows: allowed_activities (9), benefits (5), requirements (3), restrictions (14). last_updated is touched on a changed row.
-- Nothing in duration, extensions, stay, costs, processing times, process steps, metadata, law_card or house_activities.
--
-- WHY:
--  * E32, E32A to E32D, E32G, E32H: every row said "former citizens or descendants" and "can work with an extra permit". The decree
--    gives E32A, E32C and E32D to former citizens and E32B, E32G and E32H to descendants to the second degree. On work the rows now say
--    what each source says: the official page names it (E32A, E32B: only after reporting it; E32C, E32D: within the rules, and with no
--    pay from a person or company in Indonesia); Permen Imipas 3/2025, art. 35, gives the right to former citizens who hold a permanent
--    stay permit and names neither these limited permits nor the descendants; the decree does not list it and forbids any other
--    activity without a request to combine or change activities; any paid activity is checked with us first. E32G has no text on its
--    page: the decree does not list work. E32H: work with the central government, in the words of the decree.
--  * E32A, E32B, E32D: the amount of the immigration guarantee. The official page and Permen Imipas 3/2025 (arts. 7; 10 and 11; 6)
--    give the same one; art. 45 of the same act revoked the articles of the 2023 regulation that asked more.
--  * E31C, the child of a lawful marriage between a foreigner and an Indonesian: the right to work of art. 35 of the same act, with its
--    limit (to support oneself and the family). The sentence of the page on reporting to Immigration stays.
--  * Twelve family, second-home and former-citizen visas: the ban on selling goods or services. The page adds "unless the work requires
--    it"; the decree writes no exception (for E33F it names direct selling alone): the row says that an exception is possible only
--    after a check with us. E33E says it already.
--  * E25E, E25F, E23U, E23X, E23Y: "Path to KITAP" becomes the condition of the law (Permenkumham 11/2024, art. 120(5)).
--  * C20: "installing or repairing a broken machine" could be read as installing a broken machine.
--
-- SOURCES: the official classification of visas, Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex,
-- row of each code ("decree" below); the official page of the visa on www.imigrasi.go.id, saved on 2026-12-16; Permen Imipas 3/2025 on
-- the diaspora; Permenkumham 11/2024. The sources of each changed field are above its UPDATE, quoted. The
-- sentences that send the client to us ("only after the case is checked with us", "kasusnya diperiksa bersama kami") are ours. The
-- wording on work, the guarantee and the ban was decided by the General of the campaign on 2026-12-16.
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and EVERY changed column IS NOT
-- DISTINCT FROM its stored value, read from the production table on 2026-12-16 after migration 491. Not from the public listing,
-- which adds sentences of the official sheet to some rows (E31E here). A row that is missing, or with one of those columns changed
-- since, is SKIPPED with a NOTICE naming its code and the others still change. The file holds no RAISE EXCEPTION, because apply-all
-- runs it on a fresh database in CI and in every deploy.
--
-- EXPECTED: 22 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E32A (id 265)
    -- allowed_activities: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "dapat melakukan kegiatan
    -- bekerja, menempuh pendidikan atau kegiatan lainnya dengan melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang
    -- menerbitkan izin tinggal"; Permen Imipas 3/2025: "pemegang Izin Tinggal Tetap bagi eks Warga Negara Indonesia dan eks subyek
    -- anak berkewarganegaraan ganda Republik Indonesia"; decree: "Melakukan kegiatan lain selain jenis kegiatannya sesuai dengan
    -- uraian kegiatan dan haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan".
    -- restrictions: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "melakukan penjualan barang atau
    -- jasa, terkecuali diperlukan dalam pekerjaannya"; decree: "Melakukan penjualan barang atau jasa".
    -- requirements: official page: "pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$25.000 (dua puluh
    -- lima ribu dolar Amerika); pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$25.000
    -- (dua puluh lima ribu dolar Amerika); pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$25.000 (dua
    -- puluh lima ribu dolar Amerika); atau pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling
    -- sedikit US$25.000 (dua puluh lima ribu dolar Amerika)"; Permen Imipas 3/2025: "a. pernyataan komitmen akan membeli obligasi
    -- pemerintah Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); b. pernyataan komitmen akan membeli saham
    -- pada perusahaan terbuka di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); c. pernyataan komitmen akan
    -- membeli reksa dana di Indonesia paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika); atau d. pernyataan komitmen akan
    -- menempatkan dana berupa deposito pada bank milik negara paling sedikit US$25.000 (dua puluh lima ribu dolar Amerika)"; our own
    -- sentence, not a quote: "The amount is confirmed with us before any money is moved".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Halaman resmi: bekerja atau menempuh pendidikan hanya dengan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$25,000 in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, art. 7)', 'The amount is confirmed with us before any money is moved']::text[],
        last_updated = now()
    WHERE code = 'E32A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32A (id 265 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32C (id 267)
    -- allowed_activities: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "Tinggal dan melakukan
    -- aktivitas yang berhubungan dengan pekerjaan, serta menempuh pendidikan di Indonesia selama mengikuti ketentuan yang berlaku";
    -- Permen Imipas 3/2025: "pemegang Izin Tinggal Tetap bagi eks Warga Negara Indonesia dan eks subyek anak berkewarganegaraan ganda
    -- Republik Indonesia"; decree: "Melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian kegiatan dan haknya, kecuali
    -- telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan".
    -- restrictions: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "Anda dilarang menerima imbalan,
    -- upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia"; official page: "melakukan penjualan barang atau jasa,
    -- terkecuali diperlukan dalam pekerjaannya"; decree: "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk eks WNI', 'Masa tinggal maksimal 2 tahun', 'Membutuhkan penjamin/sponsor untuk pengajuan visa', 'Halaman resmi: aktivitas yang berhubungan dengan pekerjaan dan pendidikan selama mengikuti ketentuan yang berlaku', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Halaman resmi: dilarang menerima imbalan, upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Masa tinggal maksimal 2 tahun', 'Membutuhkan penjamin/sponsor untuk pengajuan visa', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32C (id 267 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32D (id 268)
    -- allowed_activities: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "Tinggal dan melakukan
    -- aktivitas yang berhubungan dengan pekerjaan, serta menempuh pendidikan di Indonesia selama memenuhi ketentuan rangkap izin
    -- tinggal"; Permen Imipas 3/2025: "pemegang Izin Tinggal Tetap bagi eks Warga Negara Indonesia dan eks subyek anak
    -- berkewarganegaraan ganda Republik Indonesia"; decree: "Melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian
    -- kegiatan dan haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan".
    -- restrictions: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; official page: "Anda dilarang menerima imbalan,
    -- upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia"; official page: "melakukan penjualan barang atau jasa,
    -- terkecuali diperlukan dalam pekerjaannya"; decree: "Melakukan penjualan barang atau jasa".
    -- requirements: official page: "Pernyataan kesanggupan untuk membeli surat berharga negara Indonesia, saham pada perusahaan
    -- terbuka di Indonesia, reksa dana pada perusahaan terbuka di Indonesia, atau menyimpan dana dalam bentuk deposito pada bank milik
    -- negara dengan jumlah paling sedikit US$10.000 (sepuluh ribu dollar Amerika Serikat)"; Permen Imipas 3/2025: "a. pernyataan
    -- komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$10.000 (sepuluh ribu dolar Amerika); b. pernyataan
    -- komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$10.000 (sepuluh ribu dolar Amerika); c.
    -- pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$10.000 (sepuluh ribu dolar Amerika); atau d.
    -- pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$10.000 (sepuluh ribu dolar
    -- Amerika)"; our own sentence, not a quote: "The amount is confirmed with us before any money is moved".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk eks WNI', 'Masa tinggal maksimal 1 tahun', 'Tidak membutuhkan penjamin/sponsor untuk pengajuan visa', 'Halaman resmi: aktivitas yang berhubungan dengan pekerjaan dan pendidikan selama memenuhi ketentuan rangkap izin tinggal', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Halaman resmi: dilarang menerima imbalan, upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$10,000 in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, art. 6)', 'The amount is confirmed with us before any money is moved']::text[],
        last_updated = now()
    WHERE code = 'E32D'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Masa tinggal maksimal 1 tahun', 'Tidak membutuhkan penjamin/sponsor untuk pengajuan visa', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32D (id 268 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32B (id 266)
    -- allowed_activities: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua"; official page:
    -- "dapat melakukan kegiatan bekerja, menempuh pendidikan atau kegiatan lainnya dengan melakukan pelaporan rangkap kegiatan ke
    -- kantor imigrasi yang menerbitkan izin tinggal"; Permen Imipas 3/2025: "pemegang Izin Tinggal Tetap bagi eks Warga Negara
    -- Indonesia dan eks subyek anak berkewarganegaraan ganda Republik Indonesia"; decree: "Melakukan kegiatan lain selain jenis
    -- kegiatannya sesuai dengan uraian kegiatan dan haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan
    -- jenis kegiatan".
    -- restrictions: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua"; official page: "melakukan
    -- penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree: "Melakukan penjualan barang atau jasa".
    -- requirements: official page: "pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga
    -- puluh ribu dolar Amerika); pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000
    -- (tiga puluh ribu dolar Amerika); pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh
    -- ribu dolar Amerika); atau pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit
    -- US$30.000 (tiga puluh ribu dolar Amerika)"; official page: "pernyataan komitmen akan membeli obligasi pemerintah Indonesia
    -- paling sedikit US$60.000 (enam puluh ribu dolar Amerika); pernyataan komitmen akan membeli saham pada perusahaan terbuka di
    -- Indonesia paling sedikit US$60.000 (enam puluh ribu dolar Amerika); pernyataan komitmen akan membeli reksa dana di Indonesia
    -- paling sedikit US$60.000 (enam puluh ribu dolar Amerika); atau pernyataan komitmen akan menempatkan dana berupa deposito pada
    -- bank milik negara paling sedikit US$60.000 (enam puluh ribu dolar Amerika)"; Permen Imipas 3/2025: "a. pernyataan komitmen akan
    -- membeli obligasi pemerintah Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); b. pernyataan komitmen akan
    -- membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); c. pernyataan
    -- komitmen akan membeli reksa dana di Indonesia paling sedikit US$30.000 (tiga puluh ribu dolar Amerika); atau d. pernyataan
    -- komitmen akan menempatkan dana berupa deposito pada bank milik negara paling sedikit US$30.000 (tiga puluh ribu dolar Amerika)";
    -- Permen Imipas 3/2025: "a. pernyataan komitmen akan membeli obligasi pemerintah Indonesia paling sedikit US$60.000 (enam puluh
    -- ribu dolar Amerika); b. pernyataan komitmen akan membeli saham pada perusahaan terbuka di Indonesia paling sedikit US$60.000
    -- (enam puluh ribu dolar Amerika); c. pernyataan komitmen akan membeli reksa dana di Indonesia paling sedikit US$60.000 (enam
    -- puluh ribu dolar Amerika); atau d. pernyataan komitmen akan menempatkan dana berupa deposito pada bank milik negara paling
    -- sedikit US$60.000 (enam puluh ribu dolar Amerika)"; our own sentence, not a quote: "The amount is confirmed with us before any
    -- money is moved".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua', 'Dapat tinggal jangka panjang di Indonesia', 'Halaman resmi: bekerja atau menempuh pendidikan hanya dengan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Permen Imipas 3/2025 pasal 35 tidak menyebut keturunan eks WNI di antara yang boleh bekerja', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[],
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$30,000 for a stay of 5 years, or US$60,000 for 10 years, in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, arts. 10 and 11)', 'The amount is confirmed with us before any money is moved']::text[],
        last_updated = now()
    WHERE code = 'E32B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32B (id 266 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32G (id 271)
    -- allowed_activities: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua"; our own sentence,
    -- not a quote: "Bekerja: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa
    -- bersama kami".
    -- restrictions: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua', 'Dapat tinggal jangka panjang di Indonesia', 'Bekerja: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami']::text[],
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32G'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32G (id 271 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32H (id 272)
    -- allowed_activities: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua yang memiliki keahlian
    -- khusus dengan Penjamin pemerintah pusat"; decree: "Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja
    -- dengan pemerintah Pusat".
    -- restrictions: decree: "Orang asing Keturunan eks warga negara Indonesia paling banyak derajat kedua".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua; memiliki keahlian khusus dengan Penjamin pemerintah pusat', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja dengan pemerintah Pusat']::text[],
        restrictions = ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32H'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32H (id 272 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E32 (id 264)
    -- allowed_activities: our own sentence, not a quote: "Hak bekerja tergantung kodenya (E32A sampai E32H); kasusnya diperiksa
    -- bersama kami".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Hak bekerja tergantung kodenya (E32A sampai E32H); kasusnya diperiksa bersama kami']::text[],
        last_updated = now()
    WHERE code = 'E32'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E32 (id 264 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31B (id 256)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31B (id 256 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31E (id 259)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31E (id 259 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31F (id 260)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31F (id 260 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31G (id 261)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31G (id 261 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31H (id 262)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31H (id 262 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31J (id 263)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E31J'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31J (id 263 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33F (id 279)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa secara langsung".
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[],
        last_updated = now()
    WHERE code = 'E33F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E33F (id 279 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E33 (id 273)
    -- restrictions: official page: "melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya"; decree:
    -- "Melakukan penjualan barang atau jasa".
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja tanpa izin', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[],
        last_updated = now()
    WHERE code = 'E33'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja tanpa izin']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E33 (id 273 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E31C (id 257)
    -- allowed_activities: Permen Imipas 3/2025: "Diaspora pemegang Izin Tinggal tertentu dapat melakukan pekerjaan dan/atau usaha
    -- untuk memenuhi kebutuhan hidup dan/atau keluarganya"; Permen Imipas 3/2025: "pemegang Izin Tinggal Terbatas dalam rangka
    -- penyatuan keluarga bagi anak hasil perkawinan yang sah antara Orang Asing dengan Warga Negara Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family', 'Working and/or running a business to support oneself and/or family (Permen Imipas 3/2025, art. 35)']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E31C (id 257 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25E (id 236)
    -- benefits: Permenkumham 11/2024: "Orang Asing yang bekerja dengan jabatan pimpinan tertinggi perusahaan atau kepala perwakilan
    -- perusahaan asing yang beroperasi di Wilayah Indonesia".
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[],
        last_updated = now()
    WHERE code = 'E25E'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E25E (id 236 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E25F (id 237)
    -- benefits: Permenkumham 11/2024: "Orang Asing yang bekerja dengan jabatan pimpinan tertinggi perusahaan atau kepala perwakilan
    -- perusahaan asing yang beroperasi di Wilayah Indonesia".
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[],
        last_updated = now()
    WHERE code = 'E25F'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E25F (id 237 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23U (id 227)
    -- benefits: Permenkumham 11/2024: "Orang Asing yang bekerja dengan jabatan pimpinan tertinggi perusahaan atau kepala perwakilan
    -- perusahaan asing yang beroperasi di Wilayah Indonesia".
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[],
        last_updated = now()
    WHERE code = 'E23U'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E23U (id 227 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23X (id 229)
    -- benefits: Permenkumham 11/2024: "Orang Asing yang bekerja dengan jabatan pimpinan tertinggi perusahaan atau kepala perwakilan
    -- perusahaan asing yang beroperasi di Wilayah Indonesia".
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[],
        last_updated = now()
    WHERE code = 'E23X'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E23X (id 229 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- E23Y (id 230)
    -- benefits: Permenkumham 11/2024: "Orang Asing yang bekerja dengan jabatan pimpinan tertinggi perusahaan atau kepala perwakilan
    -- perusahaan asing yang beroperasi di Wilayah Indonesia".
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[],
        last_updated = now()
    WHERE code = 'E23Y'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row E23Y (id 230 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    -- C20 (id 192)
    -- allowed_activities: our own sentence, not a quote: "Installing a machine or repairing a broken one".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Installing a machine or repairing a broken one', 'Tourism, purchasing goods and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'C20'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Installing or repairing a broken machine', 'Tourism, purchasing goods and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 forward: row C20 (id 192 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;

    RAISE NOTICE '492 forward: % of 22 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E32A (id 265)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Halaman resmi: bekerja atau menempuh pendidikan hanya dengan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$25,000 in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, art. 7)', 'The amount is confirmed with us before any money is moved']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32A (id 265 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32C (id 267)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Masa tinggal maksimal 2 tahun', 'Membutuhkan penjamin/sponsor untuk pengajuan visa', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk eks WNI', 'Masa tinggal maksimal 2 tahun', 'Membutuhkan penjamin/sponsor untuk pengajuan visa', 'Halaman resmi: aktivitas yang berhubungan dengan pekerjaan dan pendidikan selama mengikuti ketentuan yang berlaku', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Halaman resmi: dilarang menerima imbalan, upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32C (id 267 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32D (id 268)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Masa tinggal maksimal 1 tahun', 'Tidak membutuhkan penjamin/sponsor untuk pengajuan visa', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32D'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk eks WNI', 'Masa tinggal maksimal 1 tahun', 'Tidak membutuhkan penjamin/sponsor untuk pengajuan visa', 'Halaman resmi: aktivitas yang berhubungan dengan pekerjaan dan pendidikan selama memenuhi ketentuan rangkap izin tinggal', 'Permen Imipas 3/2025 pasal 35 memberi hak bekerja kepada eks WNI pemegang Izin Tinggal Tetap, dan tidak menyebut izin tinggal terbatas ini', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku', 'Halaman resmi: dilarang menerima imbalan, upah, atau yang serupa dari orang pribadi atau perusahaan di Indonesia', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$10,000 in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, art. 6)', 'The amount is confirmed with us before any money is moved']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32D (id 268 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32B (id 266)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        requirements = ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket']::text[],
        last_updated = now()
    WHERE code = 'E32B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua', 'Dapat tinggal jangka panjang di Indonesia', 'Halaman resmi: bekerja atau menempuh pendidikan hanya dengan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal', 'Permen Imipas 3/2025 pasal 35 tidak menyebut keturunan eks WNI di antara yang boleh bekerja', 'Keputusan Menteri M.IP-08.GR.01.01 tidak mencantumkan hak bekerja untuk kode ini dan melarang kegiatan lain, kecuali telah mengajukan rangkap atau perubahan jenis kegiatan; sebelum kegiatan berbayar apa pun, kasusnya diperiksa bersama kami']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid min 6 months', 'Passport photo 4x6 red background', 'Return/onward ticket', 'Immigration guarantee: a commitment to place at least US$30,000 for a stay of 5 years, or US$60,000 for 10 years, in Indonesian government bonds, shares of a listed company, mutual funds or a deposit in a state bank (official page read on 16 December 2026; Permen Imipas 3/2025, arts. 10 and 11)', 'The amount is confirmed with us before any money is moved']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32B (id 266 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32G (id 271)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32G'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua', 'Dapat tinggal jangka panjang di Indonesia', 'Bekerja: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32G (id 271 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32H (id 272)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32H'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk keturunan eks WNI, paling banyak derajat kedua; memiliki keahlian khusus dengan Penjamin pemerintah pusat', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja dengan pemerintah Pusat']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status keturunan eks WNI (paling banyak derajat kedua)', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32H (id 272 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E32 (id 264)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        last_updated = now()
    WHERE code = 'E32'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Hak bekerja tergantung kodenya (E32A sampai E32H); kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E32 (id 264 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31B (id 256)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31B (id 256 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31E (id 259)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply']::text[],
        last_updated = now()
    WHERE code = 'E31E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31E (id 259 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31F (id 260)
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit']::text[],
        last_updated = now()
    WHERE code = 'E31F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31F (id 260 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31G (id 261)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted']::text[],
        last_updated = now()
    WHERE code = 'E31G'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31G (id 261 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31H (id 262)
    UPDATE visa_types SET
        restrictions = ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31H (id 262 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31J (id 263)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Age restrictions apply']::text[],
        last_updated = now()
    WHERE code = 'E31J'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31J (id 263 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33F (id 279)
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required']::text[],
        last_updated = now()
    WHERE code = 'E33F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required', 'Must not sell goods or services; an exception is possible only after the case is checked with us']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E33F (id 279 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E33 (id 273)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja tanpa izin']::text[],
        last_updated = now()
    WHERE code = 'E33'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja tanpa izin', 'Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E33 (id 273 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E31C (id 257)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family', 'Working and/or running a business to support oneself and/or family (Permen Imipas 3/2025, art. 35)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E31C (id 257 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25E (id 236)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E25E'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E25E (id 236 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E25F (id 237)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E25F'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E25F (id 237 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23U (id 227)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E23U'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E23U (id 227 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23X (id 229)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E23X'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E23X (id 229 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- E23Y (id 230)
    UPDATE visa_types SET
        benefits = ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'Path to KITAP']::text[],
        last_updated = now()
    WHERE code = 'E23Y'
      AND benefits IS NOT DISTINCT FROM ARRAY['Legal stay in Indonesia', 'Multiple entry/exit', 'KITAP: for workers, only for the highest officer of a company or the head of a foreign company''s representative office in Indonesia (Permenkumham 11/2024, art. 120(5))']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row E23Y (id 230 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    -- C20 (id 192)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Installing or repairing a broken machine', 'Tourism, purchasing goods and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'C20'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Installing a machine or repairing a broken one', 'Tourism, purchasing goods and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '492 rollback: row C20 (id 192 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;

    RAISE NOTICE '492 rollback: % of 22 rows changed', total;
END
$$;
