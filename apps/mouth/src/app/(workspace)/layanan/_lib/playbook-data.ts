import { getPricingSnapshotEntry } from "@/lib/pricing-snapshot";

export type PlaybookCategory =
  | "visa"
  | "company"
  | "tax"
  | "property"
  | "compliance";

export interface PlaybookSkuRef {
  label: string;
  category: string;
  key: string;
}

export interface PlaybookServiceCard {
  id: string;
  rank: number;
  code: string;
  title: string;
  category: PlaybookCategory;
  ringkasan: string;
  estimasiWaktu: string;
  skus: readonly PlaybookSkuRef[];
  catatanHarga?: string;
  aturan2027: readonly string[];
  dokumenKlien: readonly string[];
  jebakanFatal: readonly string[];
  sumberHukum: readonly string[];
  kataKunci: readonly string[];
  verifikasi: string;
}

export const CATEGORY_LABELS: Record<PlaybookCategory | "all", string> = {
  all: "Semua",
  visa: "Visa & KITAS",
  company: "Perusahaan & OSS",
  tax: "Pajak & CoreTax",
  property: "Properti",
  compliance: "Kepatuhan & Izin",
};

export function resolvePlaybookPrice(ref: PlaybookSkuRef): string {
  const entry = getPricingSnapshotEntry(ref.category, ref.key);
  if (!entry) return "Hubungi tim";
  if (entry.price && entry.price.trim().length > 0) return entry.price.trim();
  if (entry.tier_range && entry.tier_range.length === 2) {
    return `${entry.tier_range[0]} – ${entry.tier_range[1]}`;
  }
  return "Hubungi tim";
}

export const PLAYBOOK_SERVICES_2027: readonly PlaybookServiceCard[] = [
  {
    id: "c1-tourism",
    rank: 1,
    code: "C1",
    title: "Visa Wisata Single Entry (C1) & Perpanjangan",
    category: "visa",
    ringkasan:
      "Visa kunjungan wisata sekali masuk 60 hari, dapat diperpanjang hingga total 180 hari. Dilarang kerja atau menjadi pembicara.",
    estimasiWaktu: "5 hari kerja (e-Visa baru) · 7–10 hari kerja (perpanjangan)",
    skus: [
      { label: "C1 Baru (60 hari)", category: "single_entry_visas", key: "C1 Tourism" },
      { label: "Perpanjangan +60 hari", category: "single_entry_visas", key: "C1 Tourism Extension" },
    ],
    aturan2027: [
      "Masa masuk 90 hari sejak terbit; izin tinggal awal 60 hari, bisa diperpanjang +60 hari hingga maks. 180 hari (Permenkumham 11/2024 Pasal 95(3)).",
      "Perpanjangan wajib diajukan paling cepat 14 hari sebelum habis dan sebelum tanggal kedaluwarsa, disertai biometrik hadir langsung di Kanim (SE IMI-417.GR/2025).",
      "Sejak 31 Maret 2026 (SE Kanim Denpasar & Ngurah Rai), pemegang saham/direksi/komisaris PT PMA ditolak otomatis untuk perpanjangan C1 di Bali.",
    ],
    dokumenKlien: [
      "Paspor asli/scan halaman bio (masa berlaku min. 6 bulan)",
      "Rekening koran 3 bulan terakhir saldo min. USD 2.000",
      "Pasfoto berwarna terbaru (< 1 tahun)",
      "Alamat tinggal di Bali & jadwal hadir biometrik (untuk perpanjangan)",
    ],
    jebakanFatal: [
      "Mengajukan perpanjangan C1 untuk pemegang saham/direktur PT PMA di Bali → penolakan otomatis; arahkan ke D12, C2, atau KITAS.",
      "Klien menjadi pembicara workshop/retreat atau bekerja lokal dengan C1 → melanggar Pasal 122 UU 6/2011.",
      "Melewatkan jadwal biometrik atau bayar lewat jatuh tempo → overstay Rp 1.000.000/hari.",
    ],
    sumberHukum: [
      "UU 6/2011 jo. UU 63/2024",
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95 & 97",
      "SE Kanim Denpasar & Ngurah Rai 31 Mar 2026",
      "SE Dirjen Imigrasi IMI-417.GR/2025",
    ],
    kataKunci: ["c1", "b211a", "wisata", "tourism", "single entry", "perpanjangan", "extend"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "b1-voa",
    rank: 2,
    code: "B1",
    title: "Visa on Arrival (B1 / e-VOA) & Perpanjangan +30 Hari",
    category: "visa",
    ringkasan:
      "Visa kunjungan singkat 30 hari, hanya bisa diperpanjang 1 kali (+30 hari, maks. total 60 hari). Berbeda dengan Bebas Visa A1.",
    estimasiWaktu: "1–2 hari kerja (e-VOA) · 5–7 hari kerja (perpanjangan + biometrik)",
    skus: [
      { label: "e-VOA B1 (30 hari)", category: "single_entry_visas", key: "B1 Visa on Arrival (VOA)" },
      { label: "Perpanjangan +30 hari", category: "single_entry_visas", key: "B1 Visa on Arrival Extension" },
    ],
    aturan2027: [
      "Masa tinggal 30 hari + 1 kali perpanjangan 30 hari (maks. 60 hari total, Permenkumham 11/2024 Pasal 95(7)).",
      "e-VOA B1 dapat dipakai lewat Autogate Ngurah Rai (paspor biometrik) dan dapat beralih ke Bridging Visa secara onshore.",
      "Perpanjangan wajib hadir biometrik di Kanim (SE IMI-417.GR/2025) dan diajukan 14 hari sebelum hingga sebelum kedaluwarsa.",
    ],
    dokumenKlien: [
      "Scan halaman bio paspor (masa berlaku min. 6 bulan)",
      "Pasfoto digital & alamat menginap di Bali",
      "Tiket pulang/keluar Indonesia dalam batas 30/60 hari",
      "PDF e-VOA atau cap masuk bandara (untuk perpanjangan)",
    ],
    jebakanFatal: [
      "Masuk pakai Bebas Visa A1 gratis (ASEAN / Permenimipas 10/2026) → A1 TIDAK BISA diperpanjang maupun dikonversi.",
      "Mengira B1 bisa diperpanjang dua kali → batas mutlak 60 hari; untuk > 60 hari pilih C1 atau Bridging Visa.",
      "Salah hitung hari tinggal → hari tiba dan hari keluar keduanya dihitung; overstay Rp 1.000.000/hari.",
    ],
    sumberHukum: [
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95(7) & 97",
      "PP 45/2024 Lampiran III.B & III.C",
      "Permenimipas 10/2026 (BVK A1)",
      "SE IMI-417.GR/2025",
    ],
    kataKunci: ["b1", "voa", "evoa", "autogate", "a1", "bebas visa", "30 hari"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "d12-pre-investment",
    rank: 3,
    code: "D12",
    title: "Visa Pra-Investasi Multiple Entry (D12 — 1 & 2 Tahun)",
    category: "visa",
    ringkasan:
      "Visa multi-masuk 1–2 tahun untuk survei bisnis/pra-investasi, tinggal hingga 180 hari per masuk dan bisa diperpanjang +180 hari.",
    estimasiWaktu: "5–7 hari kerja (e-Visa baru) · 7–10 hari kerja (perpanjangan +180 hari)",
    skus: [
      { label: "D12 — 1 Tahun", category: "multiple_entry_visas", key: "D12 Business Investigation (1 Year)" },
      { label: "D12 — 2 Tahun", category: "multiple_entry_visas", key: "D12 Business Investigation (2 Years)" },
      { label: "Perpanjangan +180 hari", category: "multiple_entry_visas", key: "D12 Extension" },
    ],
    aturan2027: [
      "Berlaku 1 atau 2 tahun sejak tanggal terbit (tidak dibatasi jendela masuk 90 hari); maks. 180 hari tiap kedatangan.",
      "Dapat diperpanjang 180 hari per perpanjangan secara onshore dengan batas keseluruhan izin tinggal tidak lebih dari 12 bulan (Permenkumham 11/2024 Pasal 95(4)).",
      "Alternatif tepat bagi direktur/pemegang saham PT PMA yang ditolak perpanjangan C1, namun tetap bukan izin kerja operasional.",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan (saran: >= 18 bln untuk 1 thn, >= 30 bln untuk 2 thn)",
      "Rekening koran 3 bulan terakhir saldo min. USD 5.000",
      "Pasfoto terbaru, CV, dan rencana perjalanan (itinerary)",
      "Surat undangan/penjelasan rencana pra-investasi di Indonesia",
    ],
    jebakanFatal: [
      "Mengoperasikan usaha harian/menerima gaji lokal dengan D12 → melanggar Pasal 122 UU 6/2011; operasional wajib E23.",
      "Tinggal > 183 hari dalam 12 bulan (apalagi setelah perpanjangan +180 hari) → memicu status Wajib Pajak Dalam Negeri (SPDN).",
      "Mengira D12 bisa dikonversi lewat Bridging Visa → D12 tidak termasuk daftar Pasal 94A(2).",
    ],
    sumberHukum: [
      "Permenkumham 11/2024 Pasal 95(4), 97 & 94A(2)",
      "Kepmen Imipas M.IP-08.GR.01.01/2025",
      "PP 45/2024 Lampiran III.B & III.C",
    ],
    kataKunci: ["d12", "pra investasi", "business investigation", "multiple entry", "180 hari", "12 bulan"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "e23-working-freelance",
    rank: 4,
    code: "E23",
    title: "Working KITAS (E23) & Freelance / Impresariat (6 Bulan)",
    category: "visa",
    ringkasan:
      "Izin kerja & tinggal TKA disponsori perusahaan Indonesia (1 tahun) atau Impresariat 6 bulan. Wajib RPTKA, DKP-TKA, SKTT, BPJS.",
    estimasiWaktu: "10–20 hari kerja (RPTKA) + 4 hari kerja (e-Visa E23)",
    skus: [
      { label: "Working KITAS Offshore (1 thn)", category: "kitas_permits", key: "Working KITAS (Offshore)" },
      { label: "Working KITAS Onshore/Altus (1 thn)", category: "kitas_permits", key: "Working KITAS (Altus/Onshore)" },
      { label: "Perpanjangan E23 (1 thn)", category: "kitas_permits", key: "Working KITAS (Extend)" },
      { label: "Freelance E23 Offshore (6 bln)", category: "kitas_permits", key: "Freelance E23 (Offshore)" },
      { label: "Freelance E23 Onshore (6 bln)", category: "kitas_permits", key: "Freelance E23 (Altus/Onshore)" },
    ],
    catatanHarga: "Di luar DKP-TKA Kemnaker (USD 100/bulan dibayar di muka) dan wajib pasca-terbit (SKTT, BPJS, NPWP/CoreTax).",
    aturan2027: [
      "IMTA sudah dihapus; diganti alur RPTKA + DKP-TKA + Notifikasi (PP 34/2021). MERP otomatis masuk dalam ITAS (UU 63/2024 Pasal 64).",
      "TKA kontrak >= 6 bulan WAJIB didaftarkan BPJS Kesehatan (Perpres 117/2026 Pasal 1(2), 10, 117, 125 — iuran 5%: 4% perusahaan + 1% pekerja, setor maks. tgl 10; pertukaran data BPJS Kes–TK Pasal 12) dan BPJS Ketenagakerjaan.",
      "Alih status onshore wajib mengikuti One Sponsor Policy (SE Kemnaker 3/836/PK.04/I/2026); batas kumulatif ITAS 6 tahun (1–2 thn) atau 3 tahun (6 bln, Permenkumham 11/2024 Pasal 113).",
    ],
    dokumenKlien: [
      "Paspor (saran berlaku >= 18 bln u/ 1 thn, >= 30 bln u/ 2 thn) + pasfoto",
      "CV, ijazah/sertifikat kompetensi & surat pengalaman kerja",
      "Rekening koran 3 bulan >= USD 2.000",
      "Dokumen perusahaan sponsor: NIB KBLI 2025 aktif, WLKP aktif, tidak terblokir AHU",
    ],
    jebakanFatal: [
      "Bekerja di luar jabatan/lokasi RPTKA atau untuk klien luar (terutama Freelance E23) → Pasal 122 UU 6/2011 & deportasi.",
      "Menempatkan TKA di jabatan HR/Personalia → dilarang keras (PP 34/2021 & UU 27/2026).",
      "Tidak mendaftarkan BPJS Kesehatan → pemberi kerja menanggung langsung biaya medis pekerja (Perpres 117/2026 Pasal 10(5) & 128(2)), sanksi layanan publik & denda rawat inap maks. Rp 20 juta (Pasal 128(7)–(8)).",
    ],
    sumberHukum: [
      "PP 34/2021 & UU 27/2026",
      "Perpres 117/2026 Pasal 1(2), 10, 12, 117, 122, 125, 128, 136–137",
      "UU 63/2024 Pasal 64 (MERP)",
      "SE Kemnaker 3/836/PK.04/I/2026",
    ],
    kataKunci: ["e23", "working kitas", "imta", "rptka", "tka", "freelance", "impresariat", "bpjs", "perpres 117"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "e28a-investor",
    rank: 5,
    code: "E28A",
    title: "Investor KITAS (E28A — 2 Tahun) & Investor KITAP",
    category: "visa",
    ringkasan:
      "Izin tinggal 2 tahun bagi pemegang saham pribadi >= Rp 10 miliar di PT PMA sponsor. Berbeda dengan modal disetor PT PMA Rp 2,5 miliar!",
    estimasiWaktu: "5–10 hari kerja (e-Visa) + biometrik untuk onshore/perpanjangan",
    skus: [
      { label: "E28A Offshore (2 thn)", category: "kitas_permits", key: "Investor KITAS 2 Years (Offshore)" },
      { label: "E28A Onshore/Altus (2 thn)", category: "kitas_permits", key: "Investor KITAS 2 Years (Altus/Onshore)" },
      { label: "Perpanjangan E28A (2 thn)", category: "kitas_permits", key: "Investor KITAS 2 Years (Extend)" },
      { label: "Investor KITAP + MERP", category: "kitap_permits", key: "Investor KITAP + MERP" },
    ],
    aturan2027: [
      "Syarat saham pribadi E28A tetap >= Rp 10 miliar di PT PMA (Investor KITAP: >= Rp 15 miliar), meskipun modal disetor minimum PT PMA di BKPM 5/2025 & 7/2026 adalah Rp 2,5 miliar.",
      "Wajib melampirkan rekening giro perusahaan 2 bulan terakhir (atau jika PT PMA baru < 2 bulan, wajib serahkan ke Kanim dalam 90 hari sejak masuk).",
      "MERP otomatis terintegrasi sepanjang masa berlaku ITAS/ITAP (UU 63/2024 Pasal 64); batas kumulatif ITAS 6 tahun.",
    ],
    dokumenKlien: [
      "Paspor (saran berlaku >= 30 bulan untuk E28A 2 tahun) & pasfoto",
      "Akta PT PMA + SK Kemenkum AHU yang mencatat saham pribadi >= Rp 10 miliar",
      "NIB & profil OSS-RBA aktif (LKPM patuh, tidak terblokir SABH)",
      "Rekening giro perusahaan 2 bulan terakhir",
    ],
    jebakanFatal: [
      "Menjanjikan E28A kepada klien yang baru setor modal Rp 2,5 miliar → ditolak karena syarat E28A tetap Rp 10 miliar saham pribadi.",
      "Pemegang E28A melakukan kerja operasional teknis/lapangan di luar peran direktur/komisaris/investor → melanggar izin tinggal.",
      "PT PMA shell tanpa aktivitas/LKPM/virtual office fiktif → target utama razia Wasdakim.",
    ],
    sumberHukum: [
      "imigrasi.go.id/E28A",
      "Permenkumham 11/2024 Pasal 113(1)",
      "BKPM 5/2025 jo. 7/2026",
      "UU 63/2024 Pasal 64",
    ],
    kataKunci: ["e28a", "investor", "kitas", "kitap", "10 miliar", "15 miliar", "pt pma"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "e31-family-spouse",
    rank: 6,
    code: "E31",
    title: "KITAS Keluarga & Pasangan (E31A / E31B / E31E) & Born KITAS",
    category: "visa",
    ringkasan:
      "Izin tinggal untuk pasangan WNI (E31A), pasangan/anak pemegang KITAS (E31B/E31E), dan bayi lahir di Indonesia (Born KITAS).",
    estimasiWaktu: "5–10 hari kerja (e-Visa) + SKTT dalam 14 hari setelah terbit",
    skus: [
      { label: "Spouse 1 Thn Offshore", category: "kitas_permits", key: "Spouse 1 Year (Offshore)" },
      { label: "Spouse 2 Thn Offshore", category: "kitas_permits", key: "Spouse 2 Years (Offshore)" },
      { label: "Dependent 1 Thn Offshore", category: "kitas_permits", key: "Dependent 1 Year (Offshore)" },
      { label: "Born KITAS (Bayi)", category: "kitas_permits", key: "Born KITAS" },
      { label: "Dependent KITAP + MERP", category: "kitap_permits", key: "Dependent KITAP + MERP" },
    ],
    aturan2027: [
      "Selalu klasifikasikan kode lengkap (E31A pasangan WNI, E31B pasangan WNA KITAS/KITAP, E31E anak < 18 thn belum menikah) — jangan pakai kode generik E31.",
      "Perkawinan di luar negeri (E31A & E31B) WAJIB melampirkan bukti pelaporan/pencatatan perkawinan di perwakilan RI atau Disdukcapil.",
      "E31B/E31E dilarang bekerja di Indonesia; masa berlakunya mengikuti masa berlaku pemegang KITAS utama.",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan (saran >= 18/30 bln) & pasfoto terbaru",
      "Buku Nikah / Akta Perkawinan (+ bukti lapor perkawinan jika menikah di luar negeri) atau Akta Lahir anak",
      "KTP & KK sponsor WNI (E31A) atau e-ITAS/paspor pemegang KITAS utama (E31B/E31E)",
      "Rekening koran 3 bulan min. USD 2.000",
    ],
    jebakanFatal: [
      "Mengajukan akta nikah luar negeri hanya dengan terjemahan tersumpah tanpa surat lapor/pencatatan RI → penyebab penolakan #1.",
      "Pemegang E31B bekerja/freelance lokal tanpa beralih ke E23 → melanggar Pasal 122 UU 6/2011.",
      "Pasangan campur WNI (E31A) membeli Hak Milik tanpa Perjanjian Pisah Harta (Putusan MK 69/2015) → risiko hilangnya hak atas tanah.",
    ],
    sumberHukum: [
      "imigrasi.go.id/E31A, E31B, E31E",
      "UU 6/2011 Pasal 54, 61, 122 jo. UU 63/2024 Pasal 64",
      "Permenkumham 11/2024 Pasal 113(1)",
    ],
    kataKunci: ["e31", "e31a", "e31b", "e31e", "spouse", "dependent", "keluarga", "born kitas", "pisah harta"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "e33-remote-second-home",
    rank: 7,
    code: "E33G/E33",
    title: "Remote Worker (E33G) & Second Home / Senior (E33 / E33E / E33F)",
    category: "visa",
    ringkasan:
      "Empat produk berbeda: E33G wajib kontrak kerja perusahaan luar negeri (>= USD 60k/thn); E33/E33E berbasis deposito bank BUMN; E33F pensiun 55+.",
    estimasiWaktu: "5–10 hari kerja (e-Visa) · Gerbang bukti bank/properti 90 hari untuk E33/E33E",
    skus: [
      { label: "E33G Remote Worker Offshore", category: "kitas_permits", key: "E33G Remote Worker (Offshore)" },
      { label: "E33G Remote Worker Onshore", category: "kitas_permits", key: "E33G Remote Worker (Altus/Onshore)" },
      { label: "E33 Second Home (5 thn)", category: "kitas_permits", key: "E33 Second Home (5 Years)" },
      { label: "E33E Senior 55+ (5 thn)", category: "kitas_permits", key: "E33E Second Home Senior (5 Years)" },
      { label: "E33F Senior 55+ (1 thn Offshore)", category: "kitas_permits", key: "E33F Second Home Senior (1 Year, Offshore)" },
    ],
    aturan2027: [
      "E33G (1 thn, maks. 6 thn, tanpa sponsor): WAJIB kontrak kerja (Perjanjian Kerja) dengan perusahaan di luar Indonesia + penghasilan >= USD 60.000/tahun + rekening 3 bln >= USD 2.000.",
      "E33 (5 thn, tanpa sponsor): komitmen deposito USD 130.000 di bank BUMN atas nama sendiri ATAU apartemen/rumah susun mewah jadi senilai >= USD 1 juta (wajib dibuktikan dalam 90 hari).",
      "E33E (55+, 5 thn): deposito USD 50.000 bank BUMN + pensiun >= USD 3.000/bln; E33F (55+, 1 thn): WAJIB sponsor, pensiun >= USD 3.000/bln tanpa deposito.",
    ],
    dokumenKlien: [
      "Paspor berlaku memadai & pasfoto terbaru",
      "E33G: Perjanjian kerja perusahaan luar negeri + bukti transfer/rekening >= USD 60.000/thn & saldo >= USD 2.000",
      "E33 / E33E: Surat pernyataan komitmen deposito bank BUMN (USD 130k / USD 50k) atau bukti apartemen USD 1M",
      "E33E / E33F: Bukti usia >= 55 tahun & dana pensiun/penghasilan >= USD 3.000/bulan",
    ],
    jebakanFatal: [
      "Mengajukan E33G untuk freelancer/invoice B2B tanpa kontrak kerja perusahaan asing → penolakan #1 di Imigrasi.",
      "Menawarkan vila/leasehold/tanah HGB untuk jalur properti USD 1M E33 → jalur E33 HANYA berlaku untuk apartemen/rumah susun jadi bersertifikat.",
      "Melewati batas 90 hari serah bukti deposito BUMN (E33/E33E) → ITAS dicabut; tinggal > 183 hari tetap memicu pajak SPDN.",
    ],
    sumberHukum: [
      "imigrasi.go.id/E33G, E33, E33E, E33F",
      "PP 40/2023 & Permenkumham 11/2024 Pasal 113(1)–(2)",
      "UU 63/2024 Pasal 64",
    ],
    kataKunci: ["e33g", "e33", "e33e", "e33f", "remote worker", "digital nomad", "second home", "retirement", "pensiun"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "pt-pma-setup",
    rank: 8,
    code: "PT PMA",
    title: "Pendirian PT PMA, Akta Perubahan & OSS-RBA / KBLI 2025",
    category: "company",
    ringkasan:
      "Modal disetor >= Rp 2,5M (lock-in 12 bln khusus Capex), rencana investasi > Rp 10M/KBLI 5 digit. Di Bali, OSS membatasi 18 KBLI tertentu untuk PT PMA baru — wajib pra-cek KBLI.",
    estimasiWaktu: "2–4 minggu kerja (Pra-cek OSS → Akta/AHU/BO → NIB & KKPR)",
    skus: [
      { label: "Pendirian PT PMA Baru", category: "company_services", key: "New Company (PT PMA)" },
      { label: "Akta Perubahan (Revisi)", category: "company_services", key: "Akta Perubahan (Revision Company)" },
    ],
    aturan2027: [
      "BKPM 5/2025 jo. BKPM 7/2026 (19 Nov 2026): modal disetor >= Rp 2,5 miliar wajib mengendap 12 bulan dan hanya untuk belanja modal/Capex (Pasal 27); rencana investasi > Rp 10 miliar per KBLI 5 digit per lokasi.",
      "Sejak minggu ketiga Mei 2026 hingga kebijakan lebih lanjut (siaran pers Pemprov Bali 24 Jul 2026 bersama BKPM), OSS membatasi perizinan PT PMA baru di Bali untuk 18 bidang usaha KBLI tertentu — bukan seluruh KBLI risiko rendah/menengah-rendah; selalu cek status KBLI di KBLI Navigator dan uji OSS live sebelum akta.",
      "Permenkum 24/2026 (3 Nov 2026): batas daftar akta/RUPS di SABH 30 hari + wajib lapor RUPS tahunan; Permenkum 35/2026: update Pemilik Manfaat (BO) maks. 3 hari kerja.",
    ],
    dokumenKlien: [
      "Paspor & alamat min. 2 pemegang saham, 1 direktur, 1 komisaris",
      "3 usulan nama PT (3 kata) & daftar kode KBLI 2025 yang sudah lolos cek OSS Bali",
      "Bukti alamat/kontrak sewa kantor sesuai zonasi RDTR & syarat KKPR KBLI yang diajukan (cek kelayakan domisili di OSS sebelum akta)",
      "Data Pemilik Manfaat (Beneficial Owner) untuk pelaporan AHU",
    ],
    jebakanFatal: [
      "Membuat akta PT PMA di Bali sebelum cek KBLI 2025 & tes OSS live → berisiko tertolak jika masuk daftar 18 KBLI terbatas di Bali atau tidak memenuhi KKPR/zonasi RDTR.",
      "Menarik modal disetor Rp 2,5 miliar untuk biaya operasional (Opex) dalam 12 bulan pertama → melanggar BKPM 7/2026 Pasal 27.",
      "Lupa lapor RUPS tahunan (Permenkum 24/2026) atau update BO 3 hari kerja (Permenkum 35/2026) → blokir berantai SABH → OSS → LKPM.",
    ],
    sumberHukum: [
      "UU 40/2007 & PP 28/2025 (abroga PP 5/2021)",
      "Permeninvestasi/BKPM 5/2025 jo. 7/2026 Pasal 26–27",
      "PerbanBPS 7/2025 (KBLI 2025)",
      "Permenkum 24/2026 & 35/2026",
      "Siaran Pers Pemprov Bali 24 Jul 2026 (pembatasan 18 KBLI OSS Bali)",
    ],
    kataKunci: ["pt pma", "oss", "nib", "kbli 2025", "virtual office", "modal 2.5", "akta perubahan", "bo", "rups"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "tax-coretax-lkpm",
    rank: 9,
    code: "TAX",
    title: "Pajak Bulanan & Tahunan, CoreTax DJP, NPWP & LKPM",
    category: "tax",
    ringkasan:
      "Seluruh pajak berjalan di CoreTax via PIC Direktur (EFIN dihapus). PPh bayar tgl 15 / lapor tgl 20; SPT Tahunan 3 bln OP / 4 bln Badan (termasuk Bagian Tahun Pajak).",
    estimasiWaktu: "3–5 hari kerja (Aktivasi CoreTax/NPWP) · Siklus bulanan & triwulanan",
    skus: [
      { label: "Bulanan Bundled (0–50 tx)", category: "tax_accounting.monthly_tax_bundled", key: "Tier 0-50" },
      { label: "SPT Tahunan Badan", category: "tax_accounting.annual_standalone", key: "Annual Tax Company" },
      { label: "SPT Tahunan Pribadi", category: "tax_accounting.annual_standalone", key: "Annual Tax Personal" },
      { label: "LKPM Tahunan", category: "tax_accounting.annual_standalone", key: "LKPM Yearly Report" },
      { label: "NPWP + CoreTax (dgn KITAS)", category: "consultant_services", key: "NPWP Personal + Coretax Activation" },
      { label: "Aktivasi CoreTax PT PMA", category: "tax_accounting.standalone_services", key: "Coretax Activation — Company" },
    ],
    aturan2027: [
      "CoreTax penuh (PMK 81/2024 jo. PMK 1/2026): NPWP 16 digit, NITKU 22 digit, login perusahaan via Impersonate PIC Direktur + SERTEL (EFIN sudah tidak berlaku).",
      "PER-3/PJ/2026 Pasal 3–8: SPT Tahunan 3 bulan (OP) / 4 bulan (Badan) setelah akhir Tahun Pajak ATAU Bagian Tahun Pajak; salah memilih jenis periode → SPT dianggap tidak disampaikan & dihapus dari CoreTax (Pasal 3(6)). Tersedia perpanjangan elektronik maks. 2 bulan (Pasal 5–6).",
      "PPh bulanan bayar maks. tgl 15, SPT Masa maks. tgl 20; PPN akhir bulan berikutnya (efektif 11% umum / 12% barang mewah, PMK 131/2024). LKPM aturan umum tgl 1–15 (BKPM 5/2025 Pasal 286; selalu cek pengumuman OSS triwulanan, mis. Q4 2026: 1–10 Jan 2027).",
    ],
    dokumenKlien: [
      "NPWP 16 digit & akses akun CoreTax pribadi Direktur (untuk peran PIC)",
      "Rekening koran perusahaan & bukti transaksi/invoice maks. tanggal 5 tiap bulan",
      "Daftar gaji karyawan lokal/TKA, bukti sewa, dan data Capex/Opex triwulanan (untuk LKPM)",
      "Sertifikat/Form DGT (PMK 112/2025) jika memakai tarif P3B/tax treaty",
    ],
    jebakanFatal: [
      "Mengajukan SPT Tahun Pajak penuh padahal wajib Bagian Tahun Pajak (datang/pergi permanen atau PT berdiri/bubar tengah tahun) → dibatalkan & dihapus otomatis oleh DJP (PER-3/PJ/2026 Pasal 3(6)).",
      "Melakukan Pembetulan SPT pada SPT Lebih Bayar tanpa cek → di bawah PER-12/PJ/2026 (skema Replace) otomatis membatalkan restitusi berjalan.",
      "Mengira PT PMA baru bisa memakai PPh Final UMKM 0,5% → dilarang PP 20/2026; perusahaan dormant tetap wajib SPT Nihil & LKPM.",
    ],
    sumberHukum: [
      "PMK 81/2024 jo. PMK 1/2026 & PMK 131/2024",
      "PER-3/PJ/2026 Pasal 2–8, 20, 22, 24–25",
      "PER-12/PJ/2026 & PP 20/2026",
      "BKPM 5/2025 Pasal 286 (LKPM)",
    ],
    kataKunci: ["pajak", "tax", "coretax", "spt", "lkpm", "npwp", "efin", "ppn", "per-3", "umkm", "0.5%"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "property-dd",
    rank: 10,
    code: "PROP",
    title: "Due Diligence Properti, Leasehold (Hak Sewa), HGB & Hak Pakai",
    category: "property",
    ringkasan:
      "WNA tidak boleh memiliki Hak Milik. Tiga jalur sah: Hak Sewa notarial (IDR), HGB via PT PMA (80 thn: 30+20+30), atau Hak Pakai residensial.",
    estimasiWaktu: "2–3 minggu (Due Diligence BPN + RDTR + PBG/SLF) · 2–8 minggu (penutupan akta)",
    skus: [],
    catatanHarga: "Tarif menyesuaikan nilai & cakupan transaksi — minta penawaran resmi tim properti & notaris.",
    aturan2027: [
      "PP 18/2021: masa berlaku HGB & Hak Pakai adalah 80 tahun total (30 + 20 + 30), BUKAN 70 tahun. Sejak 2 Feb 2026 (Pasal 96), Girik/Letter C tidak lagi berlaku sebagai bukti kepemilikan mandiri.",
      "IMB sudah dihapus dan diganti PBG + SLF lewat SIMBG (PP 16/2021). Tata ruang/KKPR kini diatur PP 34/2026 (mencabut PP 21/2021).",
      "Hak Sewa (Leasehold) adalah kontrak perdata notarial (tidak didaftarkan di BPN), tetap berlaku saat pemilik wafat/menjual tanah (KUHPerdata Pasal 1575–1576), dan wajib dibayar dalam Rupiah (UU 7/2011).",
    ],
    dokumenKlien: [
      "Salinan sertifikat BPN (SHM/SHGB/HP) & lokasi koordinat GPS persis lahan",
      "KTP/KK pemilik tanah (+ akta nikah/persetujuan pasangan) atau akta PT penjual",
      "Bukti PBB lunas 5–10 tahun terakhir",
      "PBG/IMB lama, SLF, dan perjanjian sewa/draft penawaran (bila ada)",
    ],
    jebakanFatal: [
      "Memakai perjanjian Nominee (pinjam nama WNI) → batal demi hukum (UUPA Pasal 26(2), UU 25/2007 Pasal 33, SEMA 10/2020), modal bisa hilang 100%.",
      "Menyewakan vila harian (Airbnb/Booking) di zona kuning/pertanian (LP2B), pakai KBLI 68111, atau tanpa SLF komersial → risiko penutupan Satpol PP & delisting OTA.",
      "Mencantumkan harga sewa/jual beli di akta dalam USD/EUR bukan IDR → melanggar UU Mata Uang 7/2011 Pasal 21 & 33.",
    ],
    sumberHukum: [
      "UU 5/1960 (UUPA) & UU 7/2011 (Mata Uang)",
      "PP 18/2021 Pasal 37 & 96 (80 thn & cutoff Girik)",
      "PP 16/2021 (PBG/SLF) & PP 34/2026 (Tata Ruang)",
      "KUHPerdata Pasal 1575–1576",
    ],
    kataKunci: ["properti", "property", "due diligence", "leasehold", "hak sewa", "hgb", "hak pakai", "nominee", "girik", "pbg", "slf", "imb"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "epo-tsp",
    rank: 11,
    code: "EPO/TSP",
    title: "EPO (Exit Permit Only) & TSP (Offshore EPO / ERP)",
    category: "visa",
    ringkasan:
      "Penutupan resmi KITAS/KITAP sebelum masa berlaku habis: EPO saat di Indonesia (wajib keluar <= 7 hari) atau TSP saat sudah di luar negeri.",
    estimasiWaktu: "SLA hukum 3 hari kerja sejak bayar PNBP · Operasional 3–5 hari kerja",
    skus: [
      { label: "EPO (Onshore)", category: "other_process", key: "EPO (Exit Permit Only)" },
      { label: "TSP / Offshore EPO (ERP)", category: "other_process", key: "ERP (Exit Re-entry Permit)" },
      { label: "Cancel RPTKA (jika E23)", category: "other_process", key: "Cancel RPTKA" },
    ],
    aturan2027: [
      "EPO onshore (Permenkumham 22/2023 Pasal 144(6)): WNA WAJIB meninggalkan Indonesia paling lambat 7 hari sejak EPO terbit.",
      "TSP offshore (Pasal 145): untuk pemegang ITAS/ITAP yang masih aktif di luar negeri; jika ITAS/ITAP sudah kedaluwarsa saat di luar negeri, Pasal 145(7) membebaskan kewajiban EPO/TSP.",
      "Jika WNA berstatus SPDN meninggalkan Indonesia selamanya, wajib melapor SPT Tahunan Bagian Tahun Pajak maks. 3 bulan setelah akhir masa pajak (PER-3/PJ/2026 Pasal 3(5)(a)(2) & 4(a)).",
    ],
    dokumenKlien: [
      "Paspor asli/scan & e-ITAS/e-ITAP aktif",
      "Surat permohonan/pelepasan dari sponsor (atau bukti putus kerja/divorce/tutup PT sesuai Pasal 144(5))",
      "Tiket pesawat keluar Indonesia dalam <= 7 hari (EPO) atau bukti cap keluar/boarding pass (TSP)",
    ],
    jebakanFatal: [
      "Mengajukan EPO sebelum tiket pulang siap lalu lewat 7 hari → langsung kena overstay Rp 1.000.000/hari.",
      "Melakukan EPO saat ingin pindah sponsor sambil mengejar KITAP → EPO memutus kesinambungan tinggal; pertimbangkan Bridging Visa.",
      "Lupa Cancel RPTKA pada Working KITAS E23 → perusahaan sponsor tetap tercatat menanggung TKA di Kemnaker.",
    ],
    sumberHukum: [
      "Permenkumham 22/2023 jo. 11/2024 Pasal 143–145",
      "PP 45/2024 Lampiran III.C.5 (PNBP Rp 100.000)",
      "PER-3/PJ/2026 Pasal 3(5)(a)(2), (6) & 4(a)",
    ],
    kataKunci: ["epo", "tsp", "erp", "exit permit", "tutup kitas", "cancel rptka", "keluar permanen"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "mutations-reset-molina",
    rank: 12,
    code: "MUTASI",
    title: "Mutasi Paspor, Mutasi Alamat (1/2 Kanim) & Reset Molina",
    category: "visa",
    ringkasan:
      "Pembaruan nomor paspor atau alamat domisili pada e-ITAS/e-ITAP, serta perbaikan akun/data tersangkut di sistem e-Visa (Reset Molina).",
    estimasiWaktu: "3–5 hari kerja (Mutasi Paspor / 1 Kanim) · 7–14 hari kerja (2 Kanim / Reset Molina)",
    skus: [
      { label: "Mutasi Paspor", category: "other_process", key: "Mutation Passport" },
      { label: "Mutasi Alamat (1 Kanim)", category: "other_process", key: "Mutation Address" },
      { label: "Mutasi Alamat (2 Kanim)", category: "other_process", key: "Mutation Address 2 Kanim" },
      { label: "Reset Molina", category: "other_process", key: "Reset Molina" },
    ],
    aturan2027: [
      "Setiap perubahan paspor (Pasal 199(2)(j)) atau alamat tinggal/sponsor (Pasal 199(2)(p)–(q)) wajib dilaporkan (UU 6/2011 Pasal 71(a)) dan menghasilkan e-ITAS/e-ITAP baru.",
      "ATURAN KRITIS (Pasal 143(1)(g)): jika paspor kedaluwarsa tanpa mutasi paspor pada ITAS/ITAP, izin tinggal berakhir demi hukum.",
      "Pelanggaran pelaporan Pasal 71 diancam denda hingga Kategori II — Rp 10.000.000 (UU 6/2011 Pasal 116 jo. UU 1/2026).",
    ],
    dokumenKlien: [
      "Paspor baru & paspor lama (untuk Mutasi Paspor) + e-ITAS/e-ITAP aktif",
      "Surat Keterangan Domisili / Banjar atau kontrak sewa baru (untuk Mutasi Alamat)",
      "Surat permohonan sponsor & tangkapan layar error e-Visa + bukti cap keluar/masuk (untuk Reset Molina)",
    ],
    jebakanFatal: [
      "Terbang keluar negeri dengan paspor baru sebelum Mutasi Paspor selesai → gagal di Autogate dan data tidak sinkron.",
      "Bepergian ke luar negeri saat berkas Mutasi Alamat 2 Kanim sedang diproses → memicu data menggantung di Molina.",
      "Lupa memperbarui SKTT Disdukcapil setelah Mutasi Alamat atau Mutasi Paspor.",
    ],
    sumberHukum: [
      "UU 6/2011 Pasal 71 & 116 jo. UU 1/2026",
      "Permenkumham 22/2023 Pasal 106(7), 122(6), 143(1)(g), 199",
      "PP 45/2024 Lampiran III.D",
    ],
    kataKunci: ["mutasi", "paspor baru", "pindah alamat", "2 kanim", "reset molina", "evisa error"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "bridging-visa",
    rank: 13,
    code: "BRIDGING",
    title: "Bridging Visa (Izin Tinggal Peralihan — 60 Hari Onshore)",
    category: "visa",
    ringkasan:
      "Izin tinggal jembatan 60 hari di dalam negeri (tidak dapat diperpanjang, hangus jika keluar Indonesia) untuk beralih ke KITAS tanpa visa run.",
    estimasiWaktu: "SLA hukum maks. 3 hari kerja sejak bayar PNBP · Ajukan min. 7–10 hari sebelum habis",
    skus: [
      { label: "Bridging Visa (60 hari)", category: "single_entry_visas", key: "Bridging Visa" },
    ],
    aturan2027: [
      "Hanya untuk pemegang ITK dari Visa Kunjungan saat Kedatangan (VOA/e-VOA B1), ITAS (KITAS), atau ITAP (KITAP) yang akan beralih status onshore (Permenkumham 11/2024 Pasal 94A(2)).",
      "Masa berlaku 60 hari, TIDAK dapat diperpanjang (Pasal 86A(1)), dan batal seketika jika WNA meninggalkan Indonesia.",
      "Pengajuan & pembayaran PNBP wajib tuntas paling lambat 3 hari sebelum izin tinggal lama berakhir (Pasal 94A(4)); bila tepat waktu, tidak kena overstay selama diproses (Pasal 94A(5)).",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bln (saran >= 18/30 bln jika langsung lanjut KITAS)",
      "ITK dari VOA/e-VOA B1, e-ITAS, atau e-ITAP aktif",
      "Surat permohonan & jaminan sponsor (materai Rp 10.000) + surat penjelasan tujuan alih status",
      "Pasfoto terbaru (dan surat pelepasan sponsor lama jika pindah sponsor KITAS)",
    ],
    jebakanFatal: [
      "Klien terbang keluar negeri selama 60 hari Bridging Visa → izin otomatis hangus dan harus mulai dari awal di luar negeri.",
      "Mengajukan kurang dari 3 hari sebelum izin lama kedaluwarsa → melanggar batas waktu wajib Pasal 94A(4) Permenkumham 11/2024 dan berisiko overstay.",
      "Mengajukan Bridging Visa dari A1 BVK atau C1/D12 → hanya ITK dari VOA/e-VOA B1, ITAS, dan ITAP yang termasuk daftar Pasal 94A(2) (untuk C1/C2 cek alih status langsung Pasal 167).",
    ],
    sumberHukum: [
      "Permenkumham 11/2024 Pasal 86A, 94A & 94B",
      "PP 45/2024 Lampiran III.C.1.d",
    ],
    kataKunci: ["bridging", "peralihan", "alih status", "tanpa visa run", "onshore", "60 hari"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "d1-d2-multiple",
    rank: 14,
    code: "D1/D2",
    title: "Visa Multiple Entry Wisata (D1) & Bisnis (D2) — 1, 2 & 5 Tahun",
    category: "visa",
    ringkasan:
      "Visa multi-masuk 1–5 tahun, maks. 60 hari per kedatangan (bisa diperpanjang hingga 180 hari per masuk). TIDAK bisa dikonversi ke KITAS.",
    estimasiWaktu: "5–10 hari kerja (offshore) · 7–10 hari kerja (perpanjangan + biometrik)",
    skus: [
      { label: "D1 Wisata (1 Thn)", category: "multiple_entry_visas", key: "D1 Tourism (1 Year)" },
      { label: "D1 Wisata (5 Thn)", category: "multiple_entry_visas", key: "D1 Tourism (5 Years)" },
      { label: "D2 Bisnis (1 Thn)", category: "multiple_entry_visas", key: "D2 Business (1 Year)" },
      { label: "D2 Bisnis (5 Thn)", category: "multiple_entry_visas", key: "D2 Business (5 Years)" },
    ],
    aturan2027: [
      "Berlaku 1, 2, atau 5 tahun; setiap masuk maks. 60 hari dan DAPAT diperpanjang hingga maks. 180 hari per kunjungan (Permenkumham 11/2024 Pasal 95(1)(b) & (3)).",
      "D1 (wisata/MICE peserta) & D2 (rapat/beli barang/tanda tangan kontrak/inspeksi) TIDAK DAPAT dikonversi onshore menjadi KITAS.",
      "D2 secara tegas melarang supervisi terus-menerus di lokasi usaha, penjualan barang/jasa, dan penerimaan gaji lokal.",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan (saran sesuai masa berlaku visa 1/2/5 tahun)",
      "Rekening koran 3 bulan terakhir saldo min. USD 2.000",
      "Pasfoto terbaru, CV, dan rencana perjalanan (itinerary)",
      "Surat undangan/korespondensi perusahaan atau instansi di Indonesia",
    ],
    jebakanFatal: [
      "Menjual D1/D2 kepada klien yang berniat pindah ke Investor/Working KITAS tanpa keluar negeri → D1/D2 tidak bisa konversi onshore.",
      "Mengelola operasional vila/restoran harian dengan D2 → melanggar larangan supervisi berkelanjutan & Pasal 122 UU 6/2011.",
      "Mengabaikan aturan pajak 183 hari karena merasa pakai visa multi-masuk → > 183 hari dalam 12 bulan tetap jadi SPDN.",
    ],
    sumberHukum: [
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95 & 97",
      "imigrasi.go.id/D1 & D2",
      "PP 45/2024 Lampiran III.B.2",
    ],
    kataKunci: ["d1", "d2", "multiple entry", "5 tahun", "bisnis", "wisata multi"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "sktt-lapor-lahir-skck",
    rank: 15,
    code: "SIPIL",
    title: "SKTT, Lapor Lahir Bayi WNA & SKCK Kepolisian",
    category: "compliance",
    ringkasan:
      "SKTT wajib dalam 14 hari sejak KITAS terbit; Lapor Lahir wajib lapor Dukcapil & Kanim (plus BPJS bayi <= 28 hari); SKCK kini elektronik via Polri Super App.",
    estimasiWaktu: "5–10 hari kerja (SKTT) · 3–7 hari kerja (Lapor Lahir / SKCK Polda)",
    skus: [
      { label: "SKTT (Disdukcapil)", category: "other_process", key: "SKTT" },
      { label: "Lapor Lahir (Tepat Waktu)", category: "other_process", key: "Lapor Lahir (Under)" },
      { label: "Lapor Lahir (Lewat Batas / BAP)", category: "other_process", key: "Lapor Lahir (Up)" },
      { label: "SKCK (Polri WNA)", category: "other_process", key: "SKCK" },
    ],
    aturan2027: [
      "SKTT (UU 24/2013 Pasal 20): wajib didaftarkan ke Disdukcapil dalam 14 hari sejak ITAS terbit (menghasilkan NIK 16 digit WNA; syarat kendaraan & bank).",
      "Lapor Lahir: 60 hari ke Disdukcapil (UU 24/2013 Pasal 27) & maks. 90 hari ke Kanim untuk ITAS bayi (Permenkumham 22/2023 Pasal 107(5) — Kanim Ngurah Rai menerapkan batas 60 hari). Jika orang tua peserta JKN, bayi wajib daftar BPJS Kesehatan maks. 28 hari sejak lahir agar langsung aktif tanpa masa tunggu (Perpres 117/2026 Pasal 14 & 43(6)).",
      "SKCK WNA (Perpol 1/2026, mencabut Perpol 6/2023): pengajuan elektronik via Polri Super App + syarat kepesertaan aktif BPJS Kesehatan bagi pekerja asing >= 6 bulan (Perpol 1/2026; cakupan TKA >= 6 bln ex Perpres 117/2026 Pasal 1(2)).",
    ],
    dokumenKlien: [
      "SKTT: Paspor, e-ITAS aktif, pasfoto, Surat Domisili/Banjar + KTP pemilik properti, surat sponsor",
      "Lapor Lahir: Surat lahir RS/Akta Lahir, paspor & KITAS kedua orang tua, akta nikah, paspor bayi (jika sudah terbit)",
      "SKCK: Paspor, KITAS/KITAP, surat sponsor, foto latar KUNING, bukti BPJS Kesehatan aktif (jika TKA >= 6 bln)",
    ],
    jebakanFatal: [
      "Terlambat Lapor Lahir > 60 hari (Ngurah Rai) / > 90 hari (Denpasar) → panggilan BAP, berlaku tarif keterlambatan (lihat daftar tarif live di samping), risiko denda Pasal 116 hingga Rp 10 juta.",
      "Mengira STM polisi menggantikan SKTT Disdukcapil → STM bukan SKTT dan tidak menerbitkan NIK 16 digit.",
      "Pengajuan SKCK pemegang E23 >= 6 bulan tanpa BPJS Kesehatan aktif → tertolak otomatis oleh cek interoperabilitas Polri–BPJS.",
    ],
    sumberHukum: [
      "UU 24/2013 Pasal 20 & 27",
      "Permenkumham 22/2023 Pasal 107, 108, 200",
      "Perpol 1/2026 & PP 76/2020",
      "Perpres 117/2026 Pasal 1(2), 14, 43(6)",
    ],
    kataKunci: ["sktt", "lapor lahir", "bayi", "skck", "polri", "nik", "stm", "bpjs 28 hari", "perpres 117"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "c18-c10-c22",
    rank: 16,
    code: "C18/C10/C22",
    title: "Visa Aktivitas Khusus: C18 Work Trial, C10 Speaker & C22 Magang",
    category: "visa",
    ringkasan:
      "Tiga visa single entry bersponsor: C18 uji kompetensi (90 hari, non-extend), C10 pembicara MICE (boleh terima honor), C22A/B magang (60–180 hari).",
    estimasiWaktu: "5–7 hari kerja (e-Visa offshore)",
    skus: [
      { label: "C18 Work Trial", category: "single_entry_visas", key: "C18 Work Trial" },
      { label: "C10 Speaker / Narasumber", category: "single_entry_visas", key: "C10 Speaker Visa" },
      { label: "C22A/B Internship (60 hari)", category: "single_entry_visas", key: "C22A&B Internship (60 Days)" },
      { label: "C22A/B Internship (180 hari)", category: "single_entry_visas", key: "C22A&B Internship (180 Days)" },
    ],
    aturan2027: [
      "C18 (Uji Kemampuan TKA): maks. 90 hari, TIDAK dapat diperpanjang, dilarang terima gaji/jual jasa; wajib surat undangan uji kompetensi perusahaan.",
      "C10 (Narasumber/Pembicara MICE): awal 60 hari, bisa diperpanjang hingga 180 hari & konversi ITAS; DIPERBOLEHKAN menerima honor/imbalan pembicara.",
      "C22A (Magang akademik) & C22B (Magang keterampilan): 60 atau 180 hari, dapat diperpanjang 180 hari per perpanjangan hingga keseluruhan izin tinggal maks. 12 bulan (Permenkumham 11/2024 Pasal 95(6)) & dapat konversi ITAS dengan sponsor sama; dilarang terima gaji lokal.",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan, pasfoto terbaru, rekening koran 3 bulan (>= USD 2.000 untuk C10)",
      "Surat permohonan & jaminan sponsor (wajib untuk semua C10/C18/C22)",
      "Khusus C18: surat undangan uji kemampuan; C10: undangan & agenda materi acara; C22: surat penerimaan magang (& surat kampus untuk C22A)",
    ],
    jebakanFatal: [
      "Memakai visa wisata C1 untuk pembicara seminar/retreat → C1 melarang pembicara; wajib C10.",
      "Memakai C18 atau C22 sebagai pengganti Working KITAS sambil menggaji klien → pelanggaran berat Pasal 122 UU 6/2011.",
      "Menjanjikan perpanjangan C18 → C18 tidak dapat diperpanjang (Pasal 95 Permenkumham 11/2024).",
    ],
    sumberHukum: [
      "Kepmen Imipas M.IP-08.GR.01.01/2025",
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95(3) & (6)",
      "imigrasi.go.id/C10, C18, C22A, C22B",
    ],
    kataKunci: ["c18", "c10", "c22", "c22a", "c22b", "work trial", "speaker", "pembicara", "magang", "internship"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "dissolving-company-npwp",
    rank: 17,
    code: "LIKUIDASI",
    title: "Penutupan & Likuidasi PT PMA/PMDN + Penghapusan NPWP",
    category: "compliance",
    ringkasan:
      "Tidak ada konsep 'PT beku' di Indonesia. Penutupan penuh wajib lewat 2 jalur terpisah: Likuidasi PT (AHU/OSS, 4–6 bln) + Hapus NPWP Badan (CoreTax, 6–12 bln).",
    estimasiWaktu: "4–6 bulan (Likuidasi AHU/OSS) + 6–12 bulan (Pemeriksaan & Hapus NPWP)",
    skus: [
      { label: "Dissolving Company (AHU + OSS)", category: "company_services", key: "Dissolving Company" },
      { label: "Tutup NPWP Badan (CoreTax)", category: "consultant_services", key: "Close PMA Company" },
    ],
    aturan2027: [
      "Likuidasi PT (UU 40/2007 Pasal 142–152): RUPS pembubaran + pengumuman koran & Berita Negara dalam 30 hari (Permenkum 24 & 25/2026) + masa tunggu kreditur 60 hari (+ 60 hari bila ada sisa aset) + RUPS final + cabut NIB & LKPM akhir.",
      "Hapus NPWP Badan (UU KUP Pasal 2(6)–(9), Formulir H di CoreTax): wajib pemeriksaan pajak, batas keputusan DJP maks. 12 bulan (6 bulan untuk PKP). Alternatif sementara: status WP Nonaktif (Formulir F, PER-7/PJ/2025).",
      "WAJIB PER-3/PJ/2026 Pasal 3(5)(b) & 4(b): PT yang bubar di tengah tahun wajib lapor SPT Tahunan Bagian Tahun Pajak (maks. 4 bulan); salah pilih Tahun Pajak penuh → dianggap tidak disampaikan & dihapus dari CoreTax (Pasal 3(6)), berisiko menghambat proses penghapusan NPWP.",
    ],
    dokumenKlien: [
      "Seluruh Akta PT, SK Kemenkum, NIB OSS, NPWP Badan, dan akun CoreTax Direktur/Likuidator",
      "Seluruh SPT bulanan/tahunan dan LKPM terdahulu (termasuk Nihil)",
      "Bukti penyelesaian seluruh KITAS sponsor (EPO/TSP) & pelepasan aset HGB/kendaraan sebelum hapus badan hukum",
    ],
    jebakanFatal: [
      "Hanya menutup AHU/OSS tapi membiarkan NPWP tetap aktif → denda SPT Nihil jalan terus otomatis (Rp 1 juta/tahun + Rp 100–500 ribu/bulan).",
      "Mengajukan SPT Tahun Pajak biasa saat PT bubar tengah tahun → dianggap tidak disampaikan & dihapus sistem (PER-3/PJ/2026 Pasal 3(6)).",
      "PT sudah terblokir SABH (lupa RUPS/BO) atau masih punya tanah HGB atas nama PT → wajib bereskan sebelum pencabutan badan hukum.",
    ],
    sumberHukum: [
      "UU 40/2007 Pasal 142–152",
      "Permenkum 24/2026 & 25/2026",
      "UU KUP Pasal 2(6)–(9) & PER-7/PJ/2025",
      "PER-3/PJ/2026 Pasal 3(5)(b), (6) & 4(b)",
    ],
    kataKunci: ["dissolving", "likuidasi", "tutup pt", "hapus npwp", "wp nonaktif", "formulir h", "bagian tahun pajak"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "c8-sports-c5-journalism",
    rank: 18,
    code: "C8 / C5",
    title: "Visa Olahraga (C8A/C8B) vs Visa Jurnalistik / Pers (C5)",
    category: "visa",
    ringkasan:
      "PERINGATAN KLASIFIKASI: C8A/C8B khusus acara olahraga non-komersial (atlet/ofisial). Jurnalistik/media WAJIB memakai kode C5 — jangan tertukar!",
    estimasiWaktu: "5 hari kerja resmi sejak bayar PNBP (C8A/C8B) · Lebih lama untuk C5 (izin pers/kementerian)",
    skus: [
      { label: "C8A / C8B Olahraga", category: "single_entry_visas", key: "C8A,B" },
    ],
    catatanHarga: "Untuk visa jurnalistik C5, cek koordinasi izin pers & penawaran khusus dengan tim legal.",
    aturan2027: [
      "Kepmen Imipas M.IP-08.GR.01.01/2025: C8A = Atlet Olahraga, C8B = Ofisial/Pelatih/Wasit untuk acara olahraga NON-KOMERSIAL.",
      "C5 = Visa Kunjungan Media dan Pers (jurnalistik/peliputan). JANGAN PERNAH memakai kode lama CRM 'visa_c8_journalism' untuk menerbitkan C8 bagi jurnalis.",
      "Alih status ITK ke ITAS mengikuti Pasal 167(1) & (3) Permenkumham 22/2023 jo. 11/2024 (pindah sponsor dimungkinkan dengan surat berakhirnya/pelepasan penjaminan).",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan, pasfoto terbaru, rekening koran 3 bulan",
      "Surat permohonan & jaminan sponsor di Indonesia",
      "C8A/C8B: Surat undangan & sponsor resmi penyelenggara kejuaraan/federasi olahraga",
      "C5: Surat tugas media/redaksi, rencana liputan, dan persetujuan instansi terkait",
    ],
    jebakanFatal: [
      "Menerbitkan C8A/C8B untuk jurnalis/kru film atau sebaliknya → penolakan di perbatasan & pelanggaran Pasal 122 UU 6/2011.",
      "Memakai C8A/C8B untuk pelatih komersial (surf/yoga/gym berbayar di Bali) → C8 hanya untuk event non-komersial; pelatih komersial wajib E23.",
      "Menjanjikan kode C5A (Content Creator) → belum aktif sebagai produk terbuka di e-Visa; cek klasifikasi sebelum kutip.",
    ],
    sumberHukum: [
      "Kepmen Imipas M.IP-08.GR.01.01/2025 (C5 vs C8A/C8B)",
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95, 167(1)&(3)",
      "imigrasi.go.id/C8A, C8B, C5",
    ],
    kataKunci: ["c8", "c8a", "c8b", "c5", "c5a", "olahraga", "sports", "jurnalistik", "media", "pers"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "c2-business",
    rank: 19,
    code: "C2",
    title: "Visa Bisnis Single Entry (C2 — 60 hingga 180 Hari)",
    category: "visa",
    ringkasan:
      "Visa bisnis sekali masuk 60 hari (dapat diperpanjang hingga 180 hari & dikonversi ke KITAS) untuk rapat, negosiasi, kontrak, dan pembelian barang.",
    estimasiWaktu: "5–7 hari kerja (e-Visa baru) · 7–10 hari kerja (perpanjangan + biometrik)",
    skus: [
      { label: "C2 Bisnis (60 hari)", category: "single_entry_visas", key: "C2 Business" },
    ],
    aturan2027: [
      "Single entry (hangus saat keluar Indonesia), jendela masuk 90 hari; tinggal awal 60 hari + perpanjangan hingga maks. 180 hari (Permenkumham 11/2024 Pasal 95(3)).",
      "Dapat dikonversi secara onshore menjadi KITAS (Pasal 167) — pilihan lebih aman daripada C1 untuk calon direktur/investor PT PMA.",
      "Boleh rapat, negosiasi, tanda tangan kontrak, dan inspeksi barang/pabrik; DILARANG menjual barang/jasa atau menerima gaji/upah lokal.",
    ],
    dokumenKlien: [
      "Paspor berlaku min. 6 bulan & pasfoto terbaru",
      "Rekening koran 3 bulan terakhir (saran >= USD 2.000)",
      "Surat keterangan / undangan / korespondensi bisnis dari perusahaan/instansi di Indonesia",
    ],
    jebakanFatal: [
      "Klien mengira C2 boleh dipakai bekerja harian di lokasi usaha/restoran → melanggar Pasal 122 UU 6/2011.",
      "Keluar negeri sebentar (mis. akhir pekan ke Singapura) → C2 single entry langsung hangus; jika sering bolak-balik pilih D2 atau D12.",
      "Lupa kesesuaian sponsor (One Sponsor Policy) bila berencana konversi onshore ke Working KITAS E23.",
    ],
    sumberHukum: [
      "imigrasi.go.id/C2",
      "Permenkumham 22/2023 jo. 11/2024 Pasal 95, 97, 167",
      "PP 45/2024 Lampiran III.B.1.d",
    ],
    kataKunci: ["c2", "business visa", "bisnis", "b211a bisnis", "negosiasi", "kontrak"],
    verifikasi: "2 Jan 2027",
  },
  {
    id: "slhs-sls-alcohol",
    rank: 20,
    code: "F&B / ALKOHOL",
    title: "SLHS (F&B), SLS (Vila/Hotel) & Izin Minuman Beralkohol (Gol. A/B/C)",
    category: "compliance",
    ringkasan:
      "Izin PB-UMKU wajib di OSS-RBA: SLHS untuk restoran/kafe/katering (Permenkes 11/2025), SLS untuk hotel/vila, dan SKPL + NPPBKC untuk alkohol.",
    estimasiWaktu: "3–6 minggu (uji lab KAN + inspeksi IKL + terbit OSS / Bea Cukai)",
    skus: [
      { label: "SLHS (Restoran / Kafe / F&B)", category: "company_services", key: "SLHS (Sertifikat Laik Higiene Sanitasi)" },
      { label: "SLS — Vila & Akomodasi Butik", category: "company_services", key: "SLS — Villa & Boutique Accommodation" },
      { label: "SLS — Hotel & Resor", category: "company_services", key: "SLS — Hotel & Resort" },
      { label: "Alkohol Golongan A (<= 5%)", category: "company_services", key: "Alcohol License — Golongan A" },
      { label: "Alkohol Golongan A + B + C", category: "company_services", key: "Alcohol License — Golongan A + B + C" },
    ],
    catatanHarga: "Di luar biaya uji laboratorium KAN (pass-through).",
    aturan2027: [
      "Permenkes 11/2025 (mencabut Permenkes 14/2021 & 17/2024): SLHS wajib untuk restoran (56101), katering (56210/56290), dan BARU mencakup Kafe/Coffee Shop (56303 — SLHS atau Label HSP); skor IKL min. 80. Jangan janjikan 'masa berlaku 3/5 tahun' tanpa cek tanggal di sertifikat OSS!",
      "SLS khusus akomodasi (hotel/vila KBLI 55101–55106); pemegang SLS dengan dapur di satu lokasi & manajemen sama tidak butuh SLHS terpisah (Permenkes 11/2025 hal. 514).",
      "Alkohol (Permendag 33/2025 jo. 35/2026 & PMK 66/2018 jo. 68/2023): wajib SKPL di OSS-RBA (bukan istilah lama SIUP-MB) + NPPBKC Bea Cukai untuk Gol. B (>5–20%) & C (>20–55%); perpanjangan NPPBKC paling cepat 2 bulan dan paling lambat sebelum berakhir.",
    ],
    dokumenKlien: [
      "NIB OSS-RBA dengan KBLI 2025 yang sesuai (F&B 56xxx atau akomodasi 55xxx)",
      "PBG/SLF, zonasi KKPR komersial/pariwisata, dan hasil uji lab air/makanan dari lab terakreditasi KAN",
      "Sertifikat penjamah makanan & nilai IKL >= 80 (untuk SLHS)",
      "Surat penunjukan/kontrak distributor resmi berizin (untuk SKPL & NPPBKC alkohol)",
    ],
    jebakanFatal: [
      "Menjual SLHS kepada vila sewa tanpa restoran publik → vila butuh SLS, bukan SLHS.",
      "Menjual alkohol Gol. B/C tanpa SKPL + NPPBKC Bea Cukai → penyitaan langsung seluruh stok oleh Satpol PP & Bea Cukai.",
      "Mengira coffee shop/kafe kecil bebas SLHS → sejak Permenkes 11/2025, KBLI 56303 wajib SLHS atau Label HSP.",
    ],
    sumberHukum: [
      "Permenkes 11/2025 Pasal 39 & Lampiran F.1",
      "PP 28/2024 Pasal 251–252 & PP 28/2025",
      "Permendag 33/2025 jo. 35/2026",
      "PMK 66/2018 jo. PMK 68/2023 (NPPBKC)",
    ],
    kataKunci: ["slhs", "sls", "alkohol", "skpl", "nppbkc", "siup-mb", "restoran", "kafe", "vila", "hotel", "56303"],
    verifikasi: "2 Jan 2027",
  },
];
