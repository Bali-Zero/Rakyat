-- visa_types: rows that carry the text of another visa, and rows that are wrong or silent on permission to work (lane fix-visa).
--
-- WHAT: 46 fields on 26 rows: allowed_activities (22), benefits (3), name (2), requirements (1), restrictions (18).
-- The purpose inside metadata of C21, which repeats its old name, changes with it. last_updated is touched on a changed row.
-- Nothing in duration, extensions, stay, costs, processing times, process steps, the rest of metadata, law_card or house_activities.
--
-- WHY: many rows were filled with the activities, restrictions or benefits of a neighbour (a medical visit on the film visa, a ship
-- crew on the court summons, transit on the sports visa). Others speak of permission to work in words that their sources do not hold,
-- name people the decree does not (on E32E and E32F the descendants of former citizens, whose codes are E32G and E32H), or leave out a
-- right the decree gives (E31A, E31D).
--
-- SOURCES: the official classification of visas, Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex,
-- row of each code ("decree" below); the official page of the visa on www.imigrasi.go.id where one was saved on 2026-12-16;
-- Permenkumham 22/2023 and 11/2024 for a paper to bring. The sources of each changed field are above its UPDATE, quoted;
-- a sentence of ours is named as ours. A field changes only when every source that speaks of the point contradicts it, when it is the
-- text of another visa, or when it leaves out a right or a ban of the decree. The words on permission to work were decided by
-- the General of the campaign on 2026-12-16 (question 21): the words of the decree, "outside an employment relationship" always
-- said, and where the decree is silent the row says that it does not list the right and that the case is checked with us.
--
-- Not here: the rows on which the page and the decree disagree (E35 among them), lengths of stay and prices written inside the
-- activities, "No work permitted" on C11A, C13, C14 and D4, which the decree neither states nor contradicts, and the other rows of former
-- citizens and their descendants (E32, E32A to E32D, E32G, E32H), which still say "Dapat bekerja dengan izin tambahan".
--
-- GUARD: one UPDATE per row, WHERE code = ... (the primary key of production is in the comment) and EVERY changed column IS NOT
-- DISTINCT FROM its stored value (the public listing of 2026-12-16, with the fields of migration 489). A row that is missing or that
-- someone changed since is SKIPPED with a NOTICE naming its code and the others still change; the file never raises, because apply-all
-- runs it on a fresh database in CI and in every deploy.
--
-- EXPECTED: 26 rows changed on the first run, 0 on the second. Undo: the section below the marker, guarded on the new values.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C9A (id 210)
    -- allowed_activities: decree: "Mengikuti pelatihan singkat keagamaan"; decree: "Melakukan kegiatan yang berhubungan dengan wisata,
    -- melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Mengikuti pelatihan singkat keagamaan', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C9A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Studi banding, kursus singkat, pelatihan', 'Program pendidikan non-degree', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C9A (id 210 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C9B (id 211)
    -- allowed_activities: decree: "Mengikuti pelatihan singkat Bahasa Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan
    -- wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Mengikuti pelatihan singkat Bahasa Indonesia', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C9B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Studi banding, kursus singkat, pelatihan', 'Program pendidikan non-degree', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C9B (id 211 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C10 (id 179)
    -- allowed_activities: decree: "Mengikuti pertemuan, insentif, konvensi, dan pameran (meeting, incentive, convention, and
    -- exhibition) sebagai narasumber, penceramah, atau penyaji"; official page: "melakukan kegiatan pertemuan, insentif, konvensi, dan
    -- pameran, atau kegiatan sejenis lain sebagai narasumber, penceramah, atau penyaji maupun orang yang berpengaruh"; decree:
    -- "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman"; official
    -- page: "Termasuk dengan visa ini anda dapat berwisata serta mengunjungi teman dan keluarga".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Mengikuti pertemuan, insentif, konvensi, dan pameran (meeting, incentive, convention, and exhibition) sebagai narasumber, penceramah, atau penyaji', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C10'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Pertemuan bisnis di Indonesia', 'Meeting, negosiasi, konferensi', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C10 (id 179 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C10A (id 180)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan memberikan ceramah keagamaan"; decree: "Menerima
    -- imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan
    -- wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman"; decree: "Memberikan ceramah keagamaan".
    -- restrictions: decree: "Bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"; decree: "Menerima imbalan,
    -- upah, atau sejenisnya dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Melakukan kegiatan yang berhubungan dengan memberikan ceramah keagamaan', 'Diperkenankan menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[],
        restrictions = ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C10A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Pertemuan bisnis di Indonesia', 'Meeting, negosiasi, konferensi', 'Maksimal 60 hari']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja atau menerima gaji dari Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C10A (id 180 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C11A (id 182)
    -- allowed_activities: decree: "Mengikuti pertemuan, insentif, konvensi, dan pameran (meeting, incentive, convention, and
    -- exhibition) untuk memasarkan barang atau jasa (exhibitor) khusus warga negara dari negara subyek calling visa"; decree:
    -- "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman"; decree:
    -- "untuk memasarkan barang atau jasa (exhibitor) khusus warga negara dari negara subyek calling visa".
    -- restrictions: decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia"; decree: "Melakukan
    -- penjualan barang atau jasa secara langsung, terkecuali diperlukan sebagai bagian dari pameran".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in meetings, incentives, conventions and exhibitions to market goods or services (as an exhibitor), only for citizens of calling-visa countries', 'Visiting family and friends']::text[],
        restrictions = ARRAY['No work permitted', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not sell goods or services directly, except as needed for the exhibition']::text[],
        last_updated = now()
    WHERE code = 'C11A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Social and cultural visits (variant)', 'Visiting family and friends', 'Attending social/cultural events']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'No business activities']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C11A (id 182 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C13 (id 184)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan bergabung dengan alat angkut yang sedang berada di
    -- Indonesia (join vessel)"; decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta
    -- mengunjungi keluarga dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan bergabung dengan alat angkut yang sedang
    -- berada di Indonesia (join vessel)".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Joining a means of transport that is in Indonesia (join vessel)', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C13'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Short-term educational training', 'Workshops and seminars', 'Non-formal training programs']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Training duration limited']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C13 (id 184 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C14 (id 185)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan pembuatan film"; decree: "Melakukan kegiatan yang
    -- berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Making a film that uses locations in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C14'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Medical treatment in Indonesia', 'Hospital/clinic visits', 'Health recovery']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must have proof of medical appointment']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C14 (id 185 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C15 (id 186)
    -- allowed_activities: decree: "Melakukan pekerjaan tidak terencana yang tidak dapat diwakilkan/dikuasakan kepada orang lain dalam
    -- rangka penanggulangan kejadian yang disebabkan antara lain bencana alam, kerusakan mesin utama,"; decree: "Menerima imbalan,
    -- upah, atau sejenisnya dari perorangan atau korporasi di Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan wisata,
    -- melakukan pembelian barang, serta mengunjungi keluarga dan teman"; decree: "Melakukan kegiatan yang berhubungan dengan melakukan
    -- pekerjaan darurat dan mendesak".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa".
    -- benefits: decree: "Melakukan pekerjaan tidak terencana yang tidak dapat diwakilkan/dikuasakan kepada orang lain dalam rangka
    -- penanggulangan kejadian yang disebabkan antara lain bencana alam, kerusakan mesin utama,".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Doing urgent, unplanned work that cannot be delegated to another person, to deal with an event such as a natural disaster, main-engine failure, riot, demonstration or unrest that needs quick handling to avoid fatal loss to a company and/or the public', 'May receive payment, wages or the like from a person or company in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services']::text[],
        benefits = ARRAY['Emergency and urgent work', 'Natural disaster recovery', 'Urgent, unplanned handling of a main-engine failure that cannot be delegated to another person and is needed to avoid fatal loss to a company and/or the public', 'Crisis management']::text[],
        last_updated = now()
    WHERE code = 'C15'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Official government visits', 'Diplomatic duties', 'Inter-government meetings']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Government officials only', 'Official invitation required']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Emergency and urgent work', 'Natural disaster recovery', 'Machine repair', 'Crisis management']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C15 (id 186 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C16 (id 187)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan pemberian bimbingan, penyuluhan, dan pelatihan dalam
    -- penerapan dan inovasi teknologi industri untuk meningkatkan mutu dan desain produk industri serta kerja sama pemasaran luar
    -- negeri bagi Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta
    -- mengunjungi keluarga dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung"; decree: "Menerima imbalan, upah, atau sejenisnya
    -- dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Giving guidance, counselling and training in applying industrial technology and innovation to improve the quality and design of industrial products, and foreign marketing cooperation for Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services directly', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C16'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Pre-investment surveys', 'Market research', 'Potential business site visits']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No business transactions', 'Observation only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C16 (id 187 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C17 (id 188)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan audit, kendali mutu produksi, atau inspeksi pada cabang
    -- perusahaan di Indonesia"; decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta
    -- mengunjungi keluarga dan teman".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Auditing, production quality control or inspection at a branch of a company in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'C17'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Technical consultation', 'Knowledge transfer', 'Short-term technical assistance']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C17 (id 188 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C19 (id 190)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan layanan kepada konsumen terhadap barang dan/atau jasa
    -- yang dijual"; decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga
    -- dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Providing service to customers for goods and/or services that were sold', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C19'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Film/documentary production', 'Commercial photography', 'Media activities']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Ministry permit required', 'Cannot sell products directly']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C19 (id 190 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C20 (id 192)
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan pemasangan atau perbaikan atas kerusakan mesin"; decree:
    -- "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Installing or repairing a broken machine', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C20'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Religious activities', 'Visiting places of worship', 'Religious seminars/retreats']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No missionary work', 'No proselytizing']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C20 (id 192 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C21 (id 193)
    -- name: decree: "Memenuhi panggilan dalam proses peradilan".
    -- allowed_activities: decree: "Melakukan kegiatan yang berhubungan dengan proses peradilan sesuai panggilan dari pihak yang
    -- berwenang"; decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga
    -- dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa"; decree: "Menerima imbalan, upah, atau sejenisnya dari perorangan
    -- atau korporasi di Indonesia".
    -- benefits: decree: "Melakukan kegiatan yang berhubungan dengan proses peradilan sesuai panggilan dari pihak yang berwenang";
    -- decree: "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    -- requirements: Permenkumham 11/2024: "untuk memenuhi panggilan dalam proses peradilan, berupa keterangan dari instansi pemerintah
    -- yang berwenang di bidang penegakan hukum".
    UPDATE visa_types SET
        name = 'C21 - Court Summons',
        allowed_activities = ARRAY['Attending court proceedings as summoned by the competent authority', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        benefits = ARRAY['Attending court proceedings as summoned by the competent authority', 'Tourism and visiting friends and family']::text[],
        requirements = ARRAY['Passport valid for at least 6 months', 'Statement from the government authority competent for law enforcement']::text[],
        metadata = jsonb_set(metadata, '{purpose}', '"Court Summons"'::jsonb),
        last_updated = now()
    WHERE code = 'C21'
      AND name IS NOT DISTINCT FROM 'C21 - Training Instructor'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Joining ship/aircraft crew', 'Transit to join vessel', 'Crew change']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must have employment contract', 'Transportation crew only']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Conducting training sessions', 'Skills transfer', 'Professional development instruction']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Invitation from training institution']::text[]
      AND metadata->>'purpose' IS NOT DISTINCT FROM 'Training Instructor';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C21 (id 193 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- D4 (id 218)
    -- allowed_activities: decree: "Mengunjungi suatu tempat atau melakukan kegiatan dalam rangka tugas resmi pemerintahan"; decree:
    -- "Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    -- restrictions: decree: "Melakukan penjualan barang atau jasa secara langsung"; decree: "Menerima imbalan, upah, atau sejenisnya
    -- dari perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Visiting a place or carrying out activities for official government duty', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['No work permitted', 'Must not sell goods or services directly', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'D4'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple sports visits', 'Recurring competitions', 'Training programs']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Event-based']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row D4 (id 218 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- D8 (id 222)
    -- allowed_activities: decree: "Mengikuti kegiatan olahraga atas undangan pemerintah Indonesia, kejuaraan olahraga tingkat
    -- internasional, atau kegiatan olahraga yang diselenggarakan oleh organisasi keolahragaan internasional"; decree: "Melakukan
    -- kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman".
    -- restrictions: decree: "Bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"; decree: "Melakukan penjualan
    -- barang atau jasa".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family']::text[],
        restrictions = ARRAY['Must not work in an employment relationship with a person or company in Indonesia', 'Must not sell goods or services', 'Limited stay per visit']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple transit visits', 'Transit through Indonesia']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Transit purposes only', 'Limited stay per visit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row D8 (id 222 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E23V (id 228)
    -- name: decree: "sebagai pejabat atau staf pada kamar dagang asing".
    -- allowed_activities: decree: "sebagai pejabat atau staf pada kamar dagang asing".
    -- restrictions: decree: "sebagai pejabat atau staf pada kamar dagang asing".
    UPDATE visa_types SET
        name = 'E23V - Working KITAS (Foreign Chamber of Commerce)',
        allowed_activities = ARRAY['Bekerja sebagai pejabat atau staf pada kamar dagang asing']::text[],
        restrictions = ARRAY['Hanya untuk pejabat atau staf kamar dagang asing']::text[],
        last_updated = now()
    WHERE code = 'E23V'
      AND name IS NOT DISTINCT FROM 'E23V - Working KITAS (Trade Office)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja di kantor dagang asing', 'Trade representative office', 'Sponsor dari kantor dagang']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk kantor dagang resmi']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E23V (id 228 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- C22A (id 195)
    -- allowed_activities: decree: "Melakukan magang yang dipersyaratkan dalam kurikulum akademik di luar negeri"; official page:
    -- "melakukan pemagangan di institusi pendidikan, perusahaan atau tempat lain untuk memenuhi persyaratan akademik pendidikan luar
    -- negeri".
    -- benefits: decree: "Melakukan magang yang dipersyaratkan dalam kurikulum akademik di luar negeri".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Internship at an educational institution, a company or another place, to meet the academic requirements of a foreign education', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[],
        benefits = ARRAY['Academic internship programs', 'Research internships']::text[],
        last_updated = now()
    WHERE code = 'C22A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Academic internship programs', 'University exchange', 'Research internships']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row C22A (id 195 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31A (id 255)
    -- allowed_activities: decree: "Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya sesuai
    -- ketentuan peraturan perundang-undangan".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Living with Indonesian spouse', 'Marriage-based residence', 'Family reunification', 'Working and/or running a business to support oneself and/or family, as the laws and regulations provide']::text[],
        last_updated = now()
    WHERE code = 'E31A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Living with Indonesian spouse', 'Marriage-based residence', 'Family reunification']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E31A (id 255 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32E (id 269)
    -- allowed_activities: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; decree: "Melakukan pekerjaan dan/atau
    -- usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya di luar hubungan kerja dengan Perusahaan atau perseorangan di
    -- Indonesia".
    -- restrictions: decree: "Orang asing yang pernah menjadi warga negara Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya di luar hubungan kerja dengan perusahaan atau perseorangan di Indonesia']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32E'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E32E (id 269 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E32F (id 270)
    -- allowed_activities: decree: "Orang asing yang pernah menjadi warga negara Indonesia"; decree: "Melakukan kegiatan yang
    -- berhubungan dengan pekerjaan dalam hubungan kerja dengan pemerintah Pusat"; decree: "Melakukan pekerjaan dan/atau usaha untuk
    -- memenuhi kebutuhan hidup dan/atau keluarganya".
    -- restrictions: decree: "Orang asing yang pernah menjadi warga negara Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja dengan pemerintah Pusat', 'Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32F'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E32F (id 270 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30 (id 249)
    -- restrictions: decree, row E30 read whole: our own sentence, not a quote, on what it does not list: "Bekerja, termasuk paruh
    -- waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E30 (id 249 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30E (id 252)
    -- restrictions: decree, row E30E read whole: our own sentence, not a quote, on what it does not list: "Bekerja, termasuk paruh
    -- waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E30E (id 252 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E30F (id 253)
    -- restrictions: decree, row E30F read whole: our own sentence, not a quote, on what it does not list: "Bekerja, termasuk paruh
    -- waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami".
    UPDATE visa_types SET
        restrictions = ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E30F (id 253 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E35A (id 283)
    -- allowed_activities: decree: "Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam)
    -- bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat
    -- kontrak dengan perorangan atau korporasi di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja dan berlibur di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E35A (id 283 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    -- allowed_activities: official page: "melakukan kegiatan yang berhubungan dengan pekerjaan atau mengikuti pendidikan, sepanjang
    -- telah dilaporkan ke Imigrasi"; decree: "Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya
    -- di luar hubungan kerja dengan Perusahaan atau perseorangan di Indonesia".
    UPDATE visa_types SET
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Working and/or running a business to support oneself and/or family, outside an employment relationship with a company or person in Indonesia', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E31D (id 258 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    -- E33E (id 278)
    -- restrictions: official page: "Selain itu, anda juga dapat melakukan kegiatan bekerja, menempuh pendidikan atau kegiatan lainnya
    -- dengan melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal"; decree: "Melakukan kegiatan yang
    -- berhubungan dengan investasi, bisnis, atau pembelian barang"; decree: "Melakukan penjualan barang atau jasa secara langsung";
    -- our own sentence, not a quote: "Before any paid activity the case is checked with us"; official page: "Anda dilarang tinggal di
    -- wilayah Indonesia melebihi jangka waktu izin tinggal".
    UPDATE visa_types SET
        restrictions = ARRAY['Official page: additional activities such as work or study are possible only after reporting them to the immigration office that issued the permit', 'Decree: investment, business and the purchase of goods are allowed; selling goods or services directly is not', 'Before any paid activity the case is checked with us', 'No overstay allowed', 'Must have health insurance valid in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E33E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work or business activities', 'No overstay allowed', 'Must have health insurance valid in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 forward: row E33E (id 278 in production) skipped: it is missing or does not hold the expected old values';
    END IF;
    total := total + n;
    RAISE NOTICE '491 forward: % of 26 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- C9A (id 210)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Studi banding, kursus singkat, pelatihan', 'Program pendidikan non-degree', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C9A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Mengikuti pelatihan singkat keagamaan', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C9A (id 210 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C9B (id 211)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Studi banding, kursus singkat, pelatihan', 'Program pendidikan non-degree', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C9B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Mengikuti pelatihan singkat Bahasa Indonesia', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C9B (id 211 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C10 (id 179)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Pertemuan bisnis di Indonesia', 'Meeting, negosiasi, konferensi', 'Maksimal 60 hari']::text[],
        last_updated = now()
    WHERE code = 'C10'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Mengikuti pertemuan, insentif, konvensi, dan pameran (meeting, incentive, convention, and exhibition) sebagai narasumber, penceramah, atau penyaji', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C10 (id 179 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C10A (id 180)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Pertemuan bisnis di Indonesia', 'Meeting, negosiasi, konferensi', 'Maksimal 60 hari']::text[],
        restrictions = ARRAY['Dilarang bekerja atau menerima gaji dari Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C10A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Melakukan kegiatan yang berhubungan dengan memberikan ceramah keagamaan', 'Diperkenankan menerima imbalan, upah, atau sejenisnya dari perorangan atau korporasi di Indonesia', 'Melakukan kegiatan yang berhubungan dengan wisata, melakukan pembelian barang, serta mengunjungi keluarga dan teman', 'Maksimal 60 hari']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C10A (id 180 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C11A (id 182)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Social and cultural visits (variant)', 'Visiting family and friends', 'Attending social/cultural events']::text[],
        restrictions = ARRAY['No work permitted', 'No business activities']::text[],
        last_updated = now()
    WHERE code = 'C11A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in meetings, incentives, conventions and exhibitions to market goods or services (as an exhibitor), only for citizens of calling-visa countries', 'Visiting family and friends']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not receive payment, wages or the like from a person or company in Indonesia', 'Must not sell goods or services directly, except as needed for the exhibition']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C11A (id 182 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C13 (id 184)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Short-term educational training', 'Workshops and seminars', 'Non-formal training programs']::text[],
        restrictions = ARRAY['No work permitted', 'Training duration limited']::text[],
        last_updated = now()
    WHERE code = 'C13'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Joining a means of transport that is in Indonesia (join vessel)', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C13 (id 184 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C14 (id 185)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Medical treatment in Indonesia', 'Hospital/clinic visits', 'Health recovery']::text[],
        restrictions = ARRAY['No work permitted', 'Must have proof of medical appointment']::text[],
        last_updated = now()
    WHERE code = 'C14'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Making a film that uses locations in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C14 (id 185 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C15 (id 186)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Official government visits', 'Diplomatic duties', 'Inter-government meetings']::text[],
        restrictions = ARRAY['Government officials only', 'Official invitation required']::text[],
        benefits = ARRAY['Emergency and urgent work', 'Natural disaster recovery', 'Machine repair', 'Crisis management']::text[],
        last_updated = now()
    WHERE code = 'C15'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing urgent, unplanned work that cannot be delegated to another person, to deal with an event such as a natural disaster, main-engine failure, riot, demonstration or unrest that needs quick handling to avoid fatal loss to a company and/or the public', 'May receive payment, wages or the like from a person or company in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Emergency and urgent work', 'Natural disaster recovery', 'Urgent, unplanned handling of a main-engine failure that cannot be delegated to another person and is needed to avoid fatal loss to a company and/or the public', 'Crisis management']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C15 (id 186 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C16 (id 187)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Pre-investment surveys', 'Market research', 'Potential business site visits']::text[],
        restrictions = ARRAY['No business transactions', 'Observation only']::text[],
        last_updated = now()
    WHERE code = 'C16'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Giving guidance, counselling and training in applying industrial technology and innovation to improve the quality and design of industrial products, and foreign marketing cooperation for Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services directly', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C16 (id 187 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C17 (id 188)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Technical consultation', 'Knowledge transfer', 'Short-term technical assistance']::text[],
        last_updated = now()
    WHERE code = 'C17'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Auditing, production quality control or inspection at a branch of a company in Indonesia', 'Tourism, purchasing goods and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C17 (id 188 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C19 (id 190)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Film/documentary production', 'Commercial photography', 'Media activities']::text[],
        restrictions = ARRAY['Ministry permit required', 'Cannot sell products directly']::text[],
        last_updated = now()
    WHERE code = 'C19'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Providing service to customers for goods and/or services that were sold', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C19 (id 190 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C20 (id 192)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Religious activities', 'Visiting places of worship', 'Religious seminars/retreats']::text[],
        restrictions = ARRAY['No missionary work', 'No proselytizing']::text[],
        last_updated = now()
    WHERE code = 'C20'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Installing or repairing a broken machine', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C20 (id 192 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C21 (id 193)
    UPDATE visa_types SET
        name = 'C21 - Training Instructor',
        allowed_activities = ARRAY['Joining ship/aircraft crew', 'Transit to join vessel', 'Crew change']::text[],
        restrictions = ARRAY['Must have employment contract', 'Transportation crew only']::text[],
        benefits = ARRAY['Conducting training sessions', 'Skills transfer', 'Professional development instruction']::text[],
        requirements = ARRAY['Passport valid for at least 6 months', 'Invitation from training institution']::text[],
        metadata = jsonb_set(metadata, '{purpose}', '"Training Instructor"'::jsonb),
        last_updated = now()
    WHERE code = 'C21'
      AND name IS NOT DISTINCT FROM 'C21 - Court Summons'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Attending court proceedings as summoned by the competent authority', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Attending court proceedings as summoned by the competent authority', 'Tourism and visiting friends and family']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Statement from the government authority competent for law enforcement']::text[]
      AND metadata->>'purpose' IS NOT DISTINCT FROM 'Court Summons';
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C21 (id 193 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- D4 (id 218)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Multiple sports visits', 'Recurring competitions', 'Training programs']::text[],
        restrictions = ARRAY['No work permitted', 'Event-based']::text[],
        last_updated = now()
    WHERE code = 'D4'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Visiting a place or carrying out activities for official government duty', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Must not sell goods or services directly', 'Must not receive payment, wages or the like from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row D4 (id 218 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- D8 (id 222)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Multiple transit visits', 'Transit through Indonesia']::text[],
        restrictions = ARRAY['Transit purposes only', 'Limited stay per visit']::text[],
        last_updated = now()
    WHERE code = 'D8'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in sports activities on the invitation of the Indonesian government, in international-level sports championships, or in sports activities organized by an international sports organization', 'Tourism, purchasing goods and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not work in an employment relationship with a person or company in Indonesia', 'Must not sell goods or services', 'Limited stay per visit']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row D8 (id 222 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E23V (id 228)
    UPDATE visa_types SET
        name = 'E23V - Working KITAS (Trade Office)',
        allowed_activities = ARRAY['Bekerja di kantor dagang asing', 'Trade representative office', 'Sponsor dari kantor dagang']::text[],
        restrictions = ARRAY['Hanya untuk kantor dagang resmi']::text[],
        last_updated = now()
    WHERE code = 'E23V'
      AND name IS NOT DISTINCT FROM 'E23V - Working KITAS (Foreign Chamber of Commerce)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja sebagai pejabat atau staf pada kamar dagang asing']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Hanya untuk pejabat atau staf kamar dagang asing']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E23V (id 228 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- C22A (id 195)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Academic internship at Indonesian universities', 'University exchange programs', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[],
        benefits = ARRAY['Academic internship programs', 'University exchange', 'Research internships']::text[],
        last_updated = now()
    WHERE code = 'C22A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Internship at an educational institution, a company or another place, to meet the academic requirements of a foreign education', 'Research internships under academic supervision', 'Educational activities per internship agreement', 'First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total']::text[]
      AND benefits IS NOT DISTINCT FROM ARRAY['Academic internship programs', 'Research internships']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row C22A (id 195 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31A (id 255)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Living with Indonesian spouse', 'Marriage-based residence', 'Family reunification']::text[],
        last_updated = now()
    WHERE code = 'E31A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Living with Indonesian spouse', 'Marriage-based residence', 'Family reunification', 'Working and/or running a business to support oneself and/or family, as the laws and regulations provide']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E31A (id 255 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32E (id 269)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32E'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya di luar hubungan kerja dengan perusahaan atau perseorangan di Indonesia']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E32E (id 269 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E32F (id 270)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Untuk eks WNI atau keturunan WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Dapat bekerja dengan izin tambahan']::text[],
        restrictions = ARRAY['Harus membuktikan status eks WNI atau keturunan', 'Mengikuti aturan izin tinggal yang berlaku']::text[],
        last_updated = now()
    WHERE code = 'E32F'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Hanya untuk eks WNI', 'Dapat tinggal jangka panjang di Indonesia', 'Melakukan kegiatan yang berhubungan dengan pekerjaan dalam hubungan kerja dengan pemerintah Pusat', 'Melakukan pekerjaan dan/atau usaha untuk memenuhi kebutuhan hidup dan/atau keluarganya']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Harus membuktikan status eks WNI', 'Mengikuti aturan izin tinggal yang berlaku']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E32F (id 270 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30 (id 249)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E30 (id 249 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30E (id 252)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E30E (id 252 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E30F (id 253)
    UPDATE visa_types SET
        restrictions = ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Bekerja, termasuk paruh waktu: hak ini tidak tercantum dalam Keputusan Menteri M.IP-08.GR.01.01 untuk kode ini; kasusnya diperiksa bersama kami', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E30F (id 253 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E35A (id 283)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Bekerja dan berlibur di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[],
        last_updated = now()
    WHERE code = 'E35A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Melakukan liburan dan dapat melakukan pekerjaan tertentu dalam kurun waktu paling lama 6 (enam) bulan sesuai dengan perjanjian antara Indonesia dengan Australia dan ketentuan peraturan perundang-undangan yang tidak terikat kontrak dengan perorangan atau korporasi di Indonesia', 'Program Working Holiday untuk negara tertentu', 'Usia 18-30 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E35A (id 283 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E31D (id 258)
    UPDATE visa_types SET
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Working and/or running a business to support oneself and/or family, outside an employment relationship with a company or person in Indonesia', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E31D (id 258 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    -- E33E (id 278)
    UPDATE visa_types SET
        restrictions = ARRAY['No work or business activities', 'No overstay allowed', 'Must have health insurance valid in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'E33E'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Official page: additional activities such as work or study are possible only after reporting them to the immigration office that issued the permit', 'Decree: investment, business and the purchase of goods are allowed; selling goods or services directly is not', 'Before any paid activity the case is checked with us', 'No overstay allowed', 'Must have health insurance valid in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RAISE NOTICE '491 rollback: row E33E (id 278 in production) skipped: it is missing or does not hold the expected new values';
    END IF;
    total := total + n;
    RAISE NOTICE '491 rollback: % of 26 rows changed', total;
END
$$;
