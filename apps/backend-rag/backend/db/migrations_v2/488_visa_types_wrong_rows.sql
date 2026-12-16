-- visa_types: correct the rows that name the wrong person, requirement or activity (owner question 13).
--
-- WHAT: 44 text fields on 21 rows of visa_types, in four columns only: name (7), allowed_activities (18),
-- restrictions (17), requirements (2). name, allowed_activities, restrictions and requirements are TEXT[]
-- (name is VARCHAR); last_updated is touched on a changed row, as migration 334 does. Nothing in duration,
-- extensions, costs, processing_*, process_steps, metadata, law_card, card_sha256 or house_activities.
-- Processing times are the owner's and are in no field of this file.
--
-- WHY: the stored text names the wrong person (E31B-E31D, E31H), the wrong requirement (E33A-E33C) or the
-- wrong activity (C7C, C8A, C8B, C12, D3, D7, E30A, E30B, BRIDGING, E23, E33) against the official visa sheet
-- (services/visa_engine/families/law/) and, where the sheet is silent, the Kepmen extraction. Several rows carry
-- an official sentence with its own exception ("unless the work requires it", "terkecuali"): no plain work
-- ban is written next to it.
-- E30A/E30B lose the exception "kecuali part-time dengan izin", which no source gives.
--
-- GUARD: one UPDATE per row, WHERE code = ... AND every changed column IS NOT DISTINCT FROM its stored value
-- (read from production by a read-only SELECT before this migration was written). A row someone changed since is
-- left alone, and a second run changes 0 rows. The NOTICE reports how many of the 21 rows changed; a lower
-- number is not an error.
--
-- EXPECTED: 21 rows changed on the first run, 0 on the second. Proof of every sentence: lane fix-visa, q13-draft
-- (fields.json), quoted in the PR body. Undo: the section below the marker puts the exact stored values back,
-- guarded on the new ones.
--
-- Not here: the generic "Passport photo 4x6 red background" document lists (overlaid from the sheet in code, next
-- PR of the K series) and the hand-run seed migrations/scripts/seed_visa_types_complete_2026.py.

SET lock_timeout = '5s';
SET statement_timeout = '60s';

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E31B
    UPDATE visa_types SET
        name = 'E31B - Dependent KITAS (Spouse of ITAS/ITAP Holder)',
        allowed_activities = ARRAY['Joining a spouse who holds a limited stay permit (ITAS) or a permanent stay permit (ITAP)', 'Living in Indonesia as long as the immigration regulations are met', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        restrictions = ARRAY['No work permitted']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND name IS NOT DISTINCT FROM 'E31B - Dependent KITAS (Child)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Living with KITAS holder parent', 'Child dependent status', 'Family accompaniment']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Age restrictions apply', 'Tied to parent status']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31C
    UPDATE visa_types SET
        name = 'E31C - Dependent KITAS (Child of a Lawful Foreign-Indonesian Marriage)',
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        restrictions = ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND name IS NOT DISTINCT FROM 'E31C - Dependent KITAS (Parent)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Living with KITAS holder child', 'Parent dependent status', 'Family accompaniment']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Tied to child status']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31D
    UPDATE visa_types SET
        name = 'E31D - Dependent KITAS (Child of a Foreigner Married to an Indonesian Citizen)',
        allowed_activities = ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        restrictions = ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it', 'Proof of the marriage of the parents is required']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND name IS NOT DISTINCT FROM 'E31D - Spouse KITAS (KITAS Holder Spouse)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Spouse of KITAS holder', 'Marriage-based dependent', 'Family accompaniment']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'Marriage certificate required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31H
    UPDATE visa_types SET
        name = 'E31H - Dependent KITAS (Parent of a Child Holding ITAS/ITAP)',
        allowed_activities = ARRAY['Joining a biological child who holds a limited stay permit (ITAS) or a permanent stay permit (ITAP)', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[],
        restrictions = ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND name IS NOT DISTINCT FROM 'E31H - Spouse KITAS (Variant)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Spouse dependent (variant)', 'Marriage-based residence', 'Family accompaniment']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'Marriage certificate required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33
    UPDATE visa_types SET
        allowed_activities = ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Tinggal 5-10 tahun']::text[],
        last_updated = now()
    WHERE code = 'E33'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home USD 130k deposit/properti', 'Tinggal 5-10 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33A
    UPDATE visa_types SET
        name = 'E33A - Second Home KITAS (Expert Invited by the Government)',
        allowed_activities = ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena keahliannya, dengan penjamin Pemerintah Pusat']::text[],
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E33A'
      AND name IS NOT DISTINCT FROM 'E33A - Second Home KITAS (Property)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home via properti Rp 2 miliar+']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Properti atas nama sendiri']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33B
    UPDATE visa_types SET
        name = 'E33B - Second Home KITAS (Special Expertise Collaboration)',
        allowed_activities = ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena keahliannya, tanpa penjamin, dengan Jaminan Keimigrasian']::text[],
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E33B'
      AND name IS NOT DISTINCT FROM 'E33B - Second Home KITAS (Deposit)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home via deposito USD 130k']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Deposito tidak boleh ditarik']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33C
    UPDATE visa_types SET
        name = 'E33C - Second Home KITAS (World Figure Invited by the Government)',
        allowed_activities = ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena ketokohannya, dengan penjamin Pemerintah Pusat']::text[],
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[],
        last_updated = now()
    WHERE code = 'E33C'
      AND name IS NOT DISTINCT FROM 'E33C - Second Home KITAS (Business)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home via pendirian usaha']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Perusahaan harus aktif']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33F
    UPDATE visa_types SET
        restrictions = ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required']::text[],
        last_updated = now()
    WHERE code = 'E33F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work or business activities', 'Health insurance required', 'Financial proof required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C7C
    UPDATE visa_types SET
        allowed_activities = ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari']::text[],
        restrictions = ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Produksi film dan sinema di Indonesia', 'Syuting film, dokumenter, iklan TV', 'Maksimal 30 hari']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Wajib izin produksi dari Kemkominfo', 'Tidak dapat diperpanjang']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C8A
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[],
        restrictions = ARRAY['Non-commercial sports activities only']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Sports activities (variant A)', 'Athletic competitions', 'Sports events']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Federation invitation required', 'Event duration only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C8B
    UPDATE visa_types SET
        allowed_activities = ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[],
        restrictions = ARRAY['Non-commercial sports activities only']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Sports activities (variant B)', 'Athletic competitions', 'Sports events']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Federation invitation required', 'Event duration only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C12
    UPDATE visa_types SET
        allowed_activities = ARRAY['Pre-investment or business start-up visits, such as site surveys and feasibility studies', 'Tourism and visiting friends and family']::text[],
        restrictions = ARRAY['Must not sell goods or services or receive wages, compensation or similar for work or business from a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'C12'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Educational visits', 'Visiting educational institutions', 'Academic observation', 'Educational seminars/workshops']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Cannot enroll in formal study programs', 'No work permitted']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- D3
    UPDATE visa_types SET
        allowed_activities = ARRAY['Undergoing medical treatment in Indonesia', 'Tourism and visiting friends and family']::text[],
        last_updated = now()
    WHERE code = 'D3'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple social/cultural visits', 'Family visits', 'Cultural events']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- D7
    UPDATE visa_types SET
        allowed_activities = ARRAY['Arts and culture activities in Indonesia, such as showing, presenting or performing a work related to arts and culture, including theatre and circus arts', 'Tourism and visiting friends and family']::text[],
        restrictions = ARRAY['May receive compensation or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[],
        last_updated = now()
    WHERE code = 'D7'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Multiple official visits', 'Government duties', 'Diplomatic activities']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Officials only', 'Official invitation required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E30A
    UPDATE visa_types SET
        allowed_activities = ARRAY['Menempuh pendidikan di Indonesia untuk jenjang sekolah menengah atas dan jenjang di bawahnya', 'Membawa anggota keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Keluar masuk Indonesia selama Izin Masuk Kembali masih berlaku', 'Berwisata dan mengunjungi teman atau keluarga']::text[],
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Belajar di institusi pendidikan Indonesia', 'Untuk pelajar, mahasiswa, peserta pelatihan', 'Sponsor dari institusi pendidikan terdaftar']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E30B
    UPDATE visa_types SET
        allowed_activities = ARRAY['Menempuh pendidikan di Indonesia pada jenjang sarjana, pascasarjana hingga doktoral', 'Membawa anggota keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Keluar masuk Indonesia selama Izin Masuk Kembali masih berlaku', 'Berwisata dan mengunjungi teman atau keluarga']::text[],
        restrictions = ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Belajar di institusi pendidikan Indonesia', 'Untuk pelajar, mahasiswa, peserta pelatihan', 'Sponsor dari institusi pendidikan terdaftar']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- BRIDGING
    UPDATE visa_types SET
        allowed_activities = ARRAY['Staying in Indonesia between two stay permits: a bridge from the previous stay permit to a new one, without leaving Indonesia', 'Applying for a change of status to a limited stay permit (ITAS)', 'No overstay is charged if the application is approved after the previous stay permit has ended']::text[],
        restrictions = ARRAY['Valid only onshore, for foreigners who are already in Indonesia', 'No longer valid if the foreigner leaves Indonesian territory', 'The application and the payment of immigration fees must be made at the latest 3 days before the previous stay permit expires']::text[],
        last_updated = now()
    WHERE code = 'BRIDGING'
      AND allowed_activities IS NOT DISTINCT FROM NULL::text[]
      AND restrictions IS NOT DISTINCT FROM NULL::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E23
    UPDATE visa_types SET
        allowed_activities = ARRAY['Bekerja di Indonesia dengan sponsor perusahaan', 'Wajib memiliki RPTKA (Rencana Penggunaan TKA) dari Kemenaker', 'Wajib memiliki izin bekerja dari Kementerian Tenaga Kerja', 'Posisi harus sesuai dengan jabatan yang disetujui']::text[],
        last_updated = now()
    WHERE code = 'E23'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja di Indonesia dengan sponsor perusahaan', 'Wajib memiliki RPTKA (Rencana Penggunaan TKA) dari Kemenaker', 'Wajib memiliki IMTA (Izin Mempekerjakan TKA)', 'Posisi harus sesuai dengan jabatan yang disetujui']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- A36
    UPDATE visa_types SET
        restrictions = ARRAY['Crew members only', 'Must have crew documentation']::text[],
        requirements = ARRAY['Passport valid for at least 6 months', 'Listed in the General Declaration or the crew list of the ship, aircraft or vehicle, except private vehicles and cargo', 'Active crew member (captain, pilot, or crew)']::text[],
        last_updated = now()
    WHERE code = 'A36'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Crew members only', 'Transit purposes', 'Must have crew documentation']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Listed in General Declaration or Crew List', 'Active crew member (captain, pilot, or crew)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- A37
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid for at least 6 months', 'Listed in the General Declaration or the crew list of the ship, aircraft or vehicle, except private vehicles and cargo', 'Vessel operates in Indonesian waters (archipelagic, territorial, EEZ)']::text[],
        last_updated = now()
    WHERE code = 'A37'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Listed in General Declaration or Crew List', 'Vessel operates in Indonesian waters (archipelagic, territorial, EEZ)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    RAISE NOTICE '488 forward: % of 21 rows changed', total;
END
$$;

-- === ROLLBACK ===

DO $$
DECLARE
    n integer;
    total integer := 0;
BEGIN
    -- E31B
    UPDATE visa_types SET
        name = 'E31B - Dependent KITAS (Child)',
        allowed_activities = ARRAY['Living with KITAS holder parent', 'Child dependent status', 'Family accompaniment']::text[],
        restrictions = ARRAY['No work permitted', 'Age restrictions apply', 'Tied to parent status']::text[],
        last_updated = now()
    WHERE code = 'E31B'
      AND name IS NOT DISTINCT FROM 'E31B - Dependent KITAS (Spouse of ITAS/ITAP Holder)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Joining a spouse who holds a limited stay permit (ITAS) or a permanent stay permit (ITAP)', 'Living in Indonesia as long as the immigration regulations are met', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31C
    UPDATE visa_types SET
        name = 'E31C - Dependent KITAS (Parent)',
        allowed_activities = ARRAY['Living with KITAS holder child', 'Parent dependent status', 'Family accompaniment']::text[],
        restrictions = ARRAY['No work permitted', 'Tied to child status']::text[],
        last_updated = now()
    WHERE code = 'E31C'
      AND name IS NOT DISTINCT FROM 'E31C - Dependent KITAS (Child of a Lawful Foreign-Indonesian Marriage)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31D
    UPDATE visa_types SET
        name = 'E31D - Spouse KITAS (KITAS Holder Spouse)',
        allowed_activities = ARRAY['Spouse of KITAS holder', 'Marriage-based dependent', 'Family accompaniment']::text[],
        restrictions = ARRAY['No work without separate permit', 'Marriage certificate required']::text[],
        last_updated = now()
    WHERE code = 'E31D'
      AND name IS NOT DISTINCT FROM 'E31D - Dependent KITAS (Child of a Foreigner Married to an Indonesian Citizen)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Doing work-related activities or attending education, as long as it has been reported to Immigration', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not stay in Indonesia beyond the period of the stay permit', 'Must not do work that does not match the stay permit', 'Must not sell goods or services, unless the work requires it', 'Proof of the marriage of the parents is required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E31H
    UPDATE visa_types SET
        name = 'E31H - Spouse KITAS (Variant)',
        allowed_activities = ARRAY['Spouse dependent (variant)', 'Marriage-based residence', 'Family accompaniment']::text[],
        restrictions = ARRAY['No work without separate permit', 'Marriage certificate required']::text[],
        last_updated = now()
    WHERE code = 'E31H'
      AND name IS NOT DISTINCT FROM 'E31H - Dependent KITAS (Parent of a Child Holding ITAS/ITAP)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Joining a biological child who holds a limited stay permit (ITAS) or a permanent stay permit (ITAP)', 'Entering and leaving Indonesia while the Re-entry Permit is valid', 'Tourism and visiting friends or family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work without separate permit', 'This visa cannot be used to join a golden visa holder as a Family Dependant']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33
    UPDATE visa_types SET
        allowed_activities = ARRAY['Second Home USD 130k deposit/properti', 'Tinggal 5-10 tahun']::text[],
        last_updated = now()
    WHERE code = 'E33'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di Indonesia senilai paling sedikit US$1.000.000 atau setara', 'Tinggal 5-10 tahun']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33A
    UPDATE visa_types SET
        name = 'E33A - Second Home KITAS (Property)',
        allowed_activities = ARRAY['Second Home via properti Rp 2 miliar+']::text[],
        restrictions = ARRAY['Properti atas nama sendiri']::text[],
        last_updated = now()
    WHERE code = 'E33A'
      AND name IS NOT DISTINCT FROM 'E33A - Second Home KITAS (Expert Invited by the Government)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena keahliannya, dengan penjamin Pemerintah Pusat']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33B
    UPDATE visa_types SET
        name = 'E33B - Second Home KITAS (Deposit)',
        allowed_activities = ARRAY['Second Home via deposito USD 130k']::text[],
        restrictions = ARRAY['Deposito tidak boleh ditarik']::text[],
        last_updated = now()
    WHERE code = 'E33B'
      AND name IS NOT DISTINCT FROM 'E33B - Second Home KITAS (Special Expertise Collaboration)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena keahliannya, tanpa penjamin, dengan Jaminan Keimigrasian']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33C
    UPDATE visa_types SET
        name = 'E33C - Second Home KITAS (Business)',
        allowed_activities = ARRAY['Second Home via pendirian usaha']::text[],
        restrictions = ARRAY['Perusahaan harus aktif']::text[],
        last_updated = now()
    WHERE code = 'E33C'
      AND name IS NOT DISTINCT FROM 'E33C - Second Home KITAS (World Figure Invited by the Government)'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Second Home bagi orang asing yang diundang oleh pemerintah karena ketokohannya, dengan penjamin Pemerintah Pusat']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E33F
    UPDATE visa_types SET
        restrictions = ARRAY['No work or business activities', 'Health insurance required', 'Financial proof required']::text[],
        last_updated = now()
    WHERE code = 'E33F'
      AND restrictions IS NOT DISTINCT FROM ARRAY['No work permitted', 'Proof of income or allowance of at least US$3,000 per month is required']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C7C
    UPDATE visa_types SET
        allowed_activities = ARRAY['Produksi film dan sinema di Indonesia', 'Syuting film, dokumenter, iklan TV', 'Maksimal 30 hari']::text[],
        restrictions = ARRAY['Wajib izin produksi dari Kemkominfo', 'Tidak dapat diperpanjang']::text[],
        last_updated = now()
    WHERE code = 'C7C'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Memperlihatkan, menampilkan, atau mempertunjukkan (perform) suatu keterampilan atau keahlian', 'Berwisata serta mengunjungi teman dan keluarga', 'Maksimal 30 hari']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang menampilkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan atau norma yang berlaku', 'Tidak dapat diperpanjang']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C8A
    UPDATE visa_types SET
        allowed_activities = ARRAY['Sports activities (variant A)', 'Athletic competitions', 'Sports events']::text[],
        restrictions = ARRAY['Federation invitation required', 'Event duration only']::text[],
        last_updated = now()
    WHERE code = 'C8A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an athlete: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C8B
    UPDATE visa_types SET
        allowed_activities = ARRAY['Sports activities (variant B)', 'Athletic competitions', 'Sports events']::text[],
        restrictions = ARRAY['Federation invitation required', 'Event duration only']::text[],
        last_updated = now()
    WHERE code = 'C8B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Taking part in non-commercial sports activities as an official: on invitation of the Indonesian government, in international-level championships, or in events held by an international sports organization', 'Tourism and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Non-commercial sports activities only']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- C12
    UPDATE visa_types SET
        allowed_activities = ARRAY['Educational visits', 'Visiting educational institutions', 'Academic observation', 'Educational seminars/workshops']::text[],
        restrictions = ARRAY['Cannot enroll in formal study programs', 'No work permitted']::text[],
        last_updated = now()
    WHERE code = 'C12'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Pre-investment or business start-up visits, such as site surveys and feasibility studies', 'Tourism and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Must not sell goods or services or receive wages, compensation or similar for work or business from a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- D3
    UPDATE visa_types SET
        allowed_activities = ARRAY['Multiple social/cultural visits', 'Family visits', 'Cultural events']::text[],
        last_updated = now()
    WHERE code = 'D3'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Undergoing medical treatment in Indonesia', 'Tourism and visiting friends and family']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- D7
    UPDATE visa_types SET
        allowed_activities = ARRAY['Multiple official visits', 'Government duties', 'Diplomatic activities']::text[],
        restrictions = ARRAY['Officials only', 'Official invitation required']::text[],
        last_updated = now()
    WHERE code = 'D7'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Arts and culture activities in Indonesia, such as showing, presenting or performing a work related to arts and culture, including theatre and circus arts', 'Tourism and visiting friends and family']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['May receive compensation or facilities for the activity, but must not work in an employment relationship with a person or company in Indonesia']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E30A
    UPDATE visa_types SET
        allowed_activities = ARRAY['Belajar di institusi pendidikan Indonesia', 'Untuk pelajar, mahasiswa, peserta pelatihan', 'Sponsor dari institusi pendidikan terdaftar']::text[],
        restrictions = ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30A'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Menempuh pendidikan di Indonesia untuk jenjang sekolah menengah atas dan jenjang di bawahnya', 'Membawa anggota keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Keluar masuk Indonesia selama Izin Masuk Kembali masih berlaku', 'Berwisata dan mengunjungi teman atau keluarga']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E30B
    UPDATE visa_types SET
        allowed_activities = ARRAY['Belajar di institusi pendidikan Indonesia', 'Untuk pelajar, mahasiswa, peserta pelatihan', 'Sponsor dari institusi pendidikan terdaftar']::text[],
        restrictions = ARRAY['Dilarang bekerja kecuali part-time dengan izin', 'Harus aktif mengikuti program pendidikan']::text[],
        last_updated = now()
    WHERE code = 'E30B'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Menempuh pendidikan di Indonesia pada jenjang sarjana, pascasarjana hingga doktoral', 'Membawa anggota keluarga untuk tinggal di Indonesia sepanjang memenuhi ketentuan peraturan perundang-undangan di bidang keimigrasian', 'Keluar masuk Indonesia selama Izin Masuk Kembali masih berlaku', 'Berwisata dan mengunjungi teman atau keluarga']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal', 'Dilarang melakukan pekerjaan yang tidak sesuai dengan izin tinggal', 'Dilarang melakukan penjualan barang atau jasa, terkecuali diperlukan dalam pekerjaannya', 'Harus aktif mengikuti program pendidikan']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- BRIDGING
    UPDATE visa_types SET
        allowed_activities = NULL::text[],
        restrictions = NULL::text[],
        last_updated = now()
    WHERE code = 'BRIDGING'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Staying in Indonesia between two stay permits: a bridge from the previous stay permit to a new one, without leaving Indonesia', 'Applying for a change of status to a limited stay permit (ITAS)', 'No overstay is charged if the application is approved after the previous stay permit has ended']::text[]
      AND restrictions IS NOT DISTINCT FROM ARRAY['Valid only onshore, for foreigners who are already in Indonesia', 'No longer valid if the foreigner leaves Indonesian territory', 'The application and the payment of immigration fees must be made at the latest 3 days before the previous stay permit expires']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- E23
    UPDATE visa_types SET
        allowed_activities = ARRAY['Bekerja di Indonesia dengan sponsor perusahaan', 'Wajib memiliki RPTKA (Rencana Penggunaan TKA) dari Kemenaker', 'Wajib memiliki IMTA (Izin Mempekerjakan TKA)', 'Posisi harus sesuai dengan jabatan yang disetujui']::text[],
        last_updated = now()
    WHERE code = 'E23'
      AND allowed_activities IS NOT DISTINCT FROM ARRAY['Bekerja di Indonesia dengan sponsor perusahaan', 'Wajib memiliki RPTKA (Rencana Penggunaan TKA) dari Kemenaker', 'Wajib memiliki izin bekerja dari Kementerian Tenaga Kerja', 'Posisi harus sesuai dengan jabatan yang disetujui']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- A36
    UPDATE visa_types SET
        restrictions = ARRAY['Crew members only', 'Transit purposes', 'Must have crew documentation']::text[],
        requirements = ARRAY['Passport valid for at least 6 months', 'Listed in General Declaration or Crew List', 'Active crew member (captain, pilot, or crew)']::text[],
        last_updated = now()
    WHERE code = 'A36'
      AND restrictions IS NOT DISTINCT FROM ARRAY['Crew members only', 'Must have crew documentation']::text[]
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Listed in the General Declaration or the crew list of the ship, aircraft or vehicle, except private vehicles and cargo', 'Active crew member (captain, pilot, or crew)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    -- A37
    UPDATE visa_types SET
        requirements = ARRAY['Passport valid for at least 6 months', 'Listed in General Declaration or Crew List', 'Vessel operates in Indonesian waters (archipelagic, territorial, EEZ)']::text[],
        last_updated = now()
    WHERE code = 'A37'
      AND requirements IS NOT DISTINCT FROM ARRAY['Passport valid for at least 6 months', 'Listed in the General Declaration or the crew list of the ship, aircraft or vehicle, except private vehicles and cargo', 'Vessel operates in Indonesian waters (archipelagic, territorial, EEZ)']::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;
    RAISE NOTICE '488 rollback: % of 21 rows changed', total;
END
$$;
