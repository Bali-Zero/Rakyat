import type { HubLocale } from "./locale-home-hub";

export interface HubFaqItem {
  question: string;
  answer: string;
  ctaHref: string;
  ctaLabel: string;
}

export interface HubFaqSection {
  heading: string;
  subheading: string;
  items: ReadonlyArray<HubFaqItem>;
}

export const LOCALE_HUB_FAQS: Record<HubLocale, HubFaqSection> = {
  id: {
    heading: "Pertanyaan Umum — Visa, PT PMA, Pajak & Properti di Bali",
    subheading:
      "Jawaban ringkas berbasis regulasi Indonesia terkini (UU 40/2007, PP 28/2025, Perka BKPM 7/2026, PER-23/PJ/2025, PMK 112/2025, dan UUPA 5/1960).",
    items: [
      {
        question:
          "Visa atau KITAS apa yang tepat untuk tinggal, bekerja, atau berinvestasi di Bali?",
        answer:
          "Untuk kunjungan singkat tersedia e-VOA (B1) atau visa kunjungan tunggal C1 Wisata (60 hari awal, dapat diperpanjang hingga total 180 hari, tanpa penjamin lokal untuk pemohon standar di evisa.imigrasi.go.id) serta C2 Bisnis (dengan undangan atau korespondensi usaha Indonesia). Untuk tinggal jangka panjang tersedia KITAS Investor (E28A melalui PT PMA), KITAS Kerja (E23 dengan RPTKA), Remote Worker (E33G), dan Second Home atau Pensiun (E33/E33E/E33F).",
        ctaHref: "/services/visa",
        ctaLabel: "Lihat layanan visa & KITAS",
      },
      {
        question:
          "Apa syarat utama mendirikan PT PMA dan memilih kode KBLI 2025 di Indonesia?",
        answer:
          "Berdasarkan UU 40/2007, PT PMA memerlukan minimal dua pemegang saham, satu Direktur, dan satu Komisaris. Sesuai Perka BKPM 7/2026 Pasal 26 ayat (5) dan ayat (11), nilai rencana investasi di atas Rp 10 miliar per kode KBLI 5 digit per lokasi proyek (di luar tanah dan bangunan, kecuali sektor tertentu pada Pasal 26 ayat 5 seperti properti, akomodasi, pertanian, dan akuakultur) dengan modal ditempatkan dan disetor minimal Rp 2,5 miliar. Perizinan berbasis risiko diproses melalui OSS RBA (PP 28/2025) dengan kode KBLI 2025 yang terbuka bagi PMA — perhatikan bahwa kode vila 55203 (eks 55193) dicadangkan untuk Koperasi/UMKM sehingga tidak tersedia bagi PT PMA — disertai pemeriksaan zonasi RDTR Bali.",
        ctaHref: "/kbli/foreign-ownership-index",
        ctaLabel: "Cek indeks kepemilikan asing KBLI 2025",
      },
      {
        question:
          "Kapan WNA menjadi subjek pajak dalam negeri Indonesia dan bagaimana pelaporan CoreTax?",
        answer:
          "Sesuai PER-23/PJ/2025, orang pribadi asing menjadi Subjek Pajak Dalam Negeri (SPDN) jika berada di Indonesia lebih dari 183 hari dalam jangka waktu 12 bulan atau bertempat tinggal dengan niat menetap. Wajib pajak terdaftar menggunakan NPWP 16 digit dan melaporkan kewajiban pajak melalui portal CoreTax DJP (coretaxdjp.pajak.go.id). Berdasarkan PMK 112/2025, subjek pajak luar negeri (WPLN) yang memenuhi syarat menggunakan Form DGT untuk manfaat P3B atas pemotongan pajak di Indonesia, sedangkan wajib pajak dalam negeri (SPDN) menggunakan Surat Keterangan Domisili (SKD SPDN) dari DJP untuk manfaat P3B di luar negeri.",
        ctaHref: "/services/tax",
        ctaLabel: "Lihat layanan pajak & CoreTax",
      },
      {
        question:
          "Bagaimana cara legal bagi orang asing memiliki atau menyewa properti di Bali?",
        answer:
          "Menurut UU Pokok Agraria (UUPA No. 5/1960), Hak Milik (SHM) hanya untuk Warga Negara Indonesia dan perjanjian nominee untuk kepemilikan tanah oleh WNA batal demi hukum. Jalur legal bagi WNA mencakup Hak Sewa (leasehold), Hak Pakai untuk hunian hingga 80 tahun sesuai PP 18/2021, atau Hak Guna Bangunan (HGB) atas nama PT PMA. Selalu lakukan uji tuntas independen terhadap sertifikat BPN, zonasi RDTR, serta izin bangunan PBG dan SLF sebelum menandatangani akta.",
        ctaHref: "/services/property",
        ctaLabel: "Lihat layanan due diligence properti",
      },
    ],
  },
  it: {
    heading: "Domande frequenti — Visti, PT PMA, Tasse e Immobili a Bali",
    subheading:
      "Risposte dirette basate sulle normative indonesiane vigenti (Legge 40/2007, PP 28/2025, Perka BKPM 7/2026, PER-23/PJ/2025, PMK 112/2025 e UUPA 5/1960).",
    items: [
      {
        question:
          "Quale visto o KITAS serve per vivere, lavorare da remoto o investire a Bali?",
        answer:
          "Per soggiorni brevi esistono l'e-VOA (B1) e i visti a ingresso singolo C1 Turismo (60 giorni iniziali, prorogabili fino a 180 giorni totali senza garante locale per i richiedenti standard su evisa.imigrasi.go.id) e C2 Affari (con invito o corrispondenza di un'entità indonesiana). Per soggiorni di lungo periodo si utilizzano il KITAS Investitore (E28A tramite PT PMA), il KITAS Lavoro (E23 con RPTKA), il visto Remote Worker (E33G) e i visti Second Home o Pensionamento (E33/E33E/E33F).",
        ctaHref: "/services/visa",
        ctaLabel: "Esplora i servizi visti e KITAS",
      },
      {
        question:
          "Quali sono i requisiti legali per aprire una società PT PMA a Bali nel 2026?",
        answer:
          "Ai sensi della Legge societaria 40/2007, una PT PMA richiede almeno due soci, un Direttore e un Commissario. Secondo Perka BKPM 7/2026 art. 26(5) e art. 26(11), il piano di investimento deve superare 10 miliardi di IDR per codice KBLI a 5 cifre e per sede (esclusi terreno ed edifici, salvo le eccezioni dell'art. 26(5) per immobiliare, ricettività, agricoltura e acquacoltura) con capitale sottoscritto e versato minimo di 2,5 miliardi di IDR. Le licenze basate sul rischio si ottengono su OSS RBA (PP 28/2025) con i codici KBLI 2025 aperti al capitale estero — il codice ville 55203 (ex 55193) è riservato a Koperasi/UMKM e non è utilizzabile da una PT PMA — insieme alla verifica urbanistica RDTR di Bali.",
        ctaHref: "/services/company",
        ctaLabel: "Scopri la costituzione PT PMA",
      },
      {
        question:
          "Quando un cittadino straniero diventa residente fiscale in Indonesia e come funziona CoreTax?",
        answer:
          "Secondo PER-23/PJ/2025, una persona fisica straniera diventa soggetto fiscale residente (SPDN) superando 183 giorni in un periodo di 12 mesi oppure risiedendo in Indonesia con intenzione di stabilirvisi. Registrazione NPWP a 16 cifre e dichiarazioni passano dal portale CoreTax della DJP (coretaxdjp.pajak.go.id). Ai sensi del PMK 112/2025, i non residenti idonei usano il Form DGT per chiedere i benefici del trattato (inclusa la convenzione Italia–Indonesia) sulle ritenute indonesiane, mentre i residenti fiscali indonesiani (SPDN) usano il certificato di domicilio fiscale della DJP (SKD SPDN) per farli valere all'estero.",
        ctaHref: "/services/tax",
        ctaLabel: "Consulta i servizi fiscali e CoreTax",
      },
      {
        question:
          "Come può uno straniero acquistare o prendere in affitto una villa a Bali in modo legale?",
        answer:
          "La Legge Agraria fondamentale (UUPA n. 5/1960) riserva la piena proprietà (Hak Milik) ai cittadini indonesiani; gli accordi nominee per aggirare il divieto sono nulli per legge. Le strutture legali per stranieri sono l'Hak Sewa (leasehold), l'Hak Pakai residenziale fino a 80 anni complessivi ai sensi del PP 18/2021, oppure l'Hak Guna Bangunan (HGB) intestato a una PT PMA. Prima di firmare è essenziale una due diligence indipendente su certificato BPN, zonizzazione RDTR e permessi edilizi PBG/SLF.",
        ctaHref: "/services/property",
        ctaLabel: "Richiedi due diligence immobiliare",
      },
    ],
  },
  ru: {
    heading: "Частые вопросы — визы, PT PMA, налоги и недвижимость на Бали",
    subheading:
      "Краткие ответы на основе действующих законов Индонезии (Закон 40/2007, PP 28/2025, Perka BKPM 7/2026, PER-23/PJ/2025, PMK 112/2025 и UUPA 5/1960).",
    items: [
      {
        question:
          "Какая виза или KITAS подходит для жизни, удалённой работы или инвестиций на Бали?",
        answer:
          "Для краткосрочных поездок используются e-VOA (B1) и однократные визы C1 Туризм (60 дней с продлением до 180 дней, без местного гаранта для стандартных заявителей на evisa.imigrasi.go.id) и C2 Бизнес (с приглашением или деловой перепиской от индонезийской компании). Для долгосрочного проживания оформляются KITAS инвестора (E28A через PT PMA), рабочий KITAS (E23 с RPTKA), виза удалённого работника (E33G) и программы Second Home или пенсионный KITAS (E33/E33E/E33F).",
        ctaHref: "/services/visa",
        ctaLabel: "Услуги по визам и KITAS",
      },
      {
        question:
          "Какие требования действуют для открытия компании PT PMA и выбора кода KBLI 2025 на Бали?",
        answer:
          "По Закону о компаниях 40/2007 для PT PMA требуются минимум два акционера, один директор и один комиссар. Согласно ст. 26(5) и ст. 26(11) Perka BKPM 7/2026, инвестиционный план превышает 10 млрд IDR на каждый 5-значный код KBLI и локацию (без учёта земли и зданий, кроме отраслевых исключений ст. 26(5) — недвижимость, размещение, сельское хозяйство и аквакультура), а минимальный оплаченный капитал составляет 2,5 млрд IDR. Лицензирование через OSS RBA (PP 28/2025) ведётся по кодам KBLI 2025, открытым для иностранного капитала (код вилл 55203, ранее 55193, зарезервирован за Koperasi/UMKM и недоступен для PT PMA), с проверкой зонирования RDTR на Бали.",
        ctaHref: "/kbli/foreign-ownership-index",
        ctaLabel: "Проверить коды KBLI 2025 для PT PMA",
      },
      {
        question:
          "Когда иностранец становится налоговым резидентом Индонезии и как работает CoreTax?",
        answer:
          "По регламенту PER-23/PJ/2025 иностранец признаётся налоговым резидентом Индонезии (SPDN) при пребывании более 183 дней за 12-месячный период либо при проживании с намерением остаться. Регистрация 16-значного NPWP и подача отчётности выполняются в системе CoreTax DJP (coretaxdjp.pajak.go.id). По правилам PMK 112/2025 имеющие право нерезиденты (WPLN) подают Form DGT для применения льгот по соглашению об избежании двойного налогообложения к индонезийским налогам у источника, тогда как налоговые резиденты Индонезии (SPDN) используют сертификат налогового резидентства DJP (SKD SPDN) за рубежом.",
        ctaHref: "/services/tax",
        ctaLabel: "Налоговое сопровождение и CoreTax",
      },
      {
        question:
          "Как иностранцу законно купить или арендовать виллу на Бали без рисков?",
        answer:
          "Согласно Земельному закону UUPA № 5/1960, право полной собственности (Hak Milik) доступно только гражданам Индонезии, а номинальные схемы (nominee) ничтожны по закону. Законные формы для иностранцев: долгосрочная аренда Hak Sewa (leasehold), право пользования Hak Pakai до 80 лет по PP 18/2021 или право застройки HGB на компанию PT PMA. Перед сделкой необходима независимая проверка сертификата BPN, зонирования RDTR и разрешений PBG/SLF.",
        ctaHref: "/services/property",
        ctaLabel: "Проверка недвижимости на Бали",
      },
    ],
  },
  fr: {
    heading: "Questions fréquentes — Visas, PT PMA, Impôts et Immobilier à Bali",
    subheading:
      "Réponses directes fondées sur les textes indonésiens en vigueur (Loi 40/2007, PP 28/2025, Perka BKPM 7/2026, PER-23/PJ/2025, PMK 112/2025 et UUPA 5/1960).",
    items: [
      {
        question:
          "Quel visa ou KITAS choisir pour vivre, télétravailler ou investir à Bali ?",
        answer:
          "Pour un séjour court, l'e-VOA (B1) et les visas à entrée unique C1 Tourisme (60 jours initiaux, prolongeables jusqu'à 180 jours, sans garant local pour les demandeurs standards sur evisa.imigrasi.go.id) ou C2 Affaires (avec invitation ou correspondance d'une entité indonésienne) s'appliquent. Pour un séjour longue durée, les voies principales sont le KITAS Investisseur (E28A via une PT PMA), le KITAS Travail (E23 avec RPTKA), le visa Travailleur à distance (E33G) et les visas Second Home ou Retraite (E33/E33E/E33F).",
        ctaHref: "/services/visa",
        ctaLabel: "Voir nos services visas et KITAS",
      },
      {
        question:
          "Quelles sont les conditions légales pour créer une société PT PMA à Bali en 2026 ?",
        answer:
          "En vertu de la Loi 40/2007, une PT PMA exige au moins deux actionnaires, un Directeur et un Commissaire. Selon les articles 26(5) et 26(11) du Perka BKPM 7/2026, le plan d'investissement dépasse 10 milliards IDR par code KBLI à 5 chiffres et par site (hors terrain et bâti, sous réserve des exceptions de l'art. 26(5) pour l'immobilier, l'hébergement, l'agriculture et l'aquaculture) avec un capital libéré minimal de 2,5 milliards IDR. Les licences fondées sur le risque sont délivrées sur OSS RBA (PP 28/2025) pour les codes KBLI 2025 ouverts au capital étranger — le code villas 55203 (ex-55193) étant réservé aux Koperasi/UMKM et fermé aux PT PMA — avec contrôle de zonage RDTR à Bali.",
        ctaHref: "/services/company",
        ctaLabel: "Découvrir la création de PT PMA",
      },
      {
        question:
          "Quand un expatrié devient-il résident fiscal indonésien et comment fonctionne CoreTax ?",
        answer:
          "Selon PER-23/PJ/2025, un étranger devient résident fiscal indonésien (SPDN) s'il séjourne plus de 183 jours sur une période de 12 mois ou réside en Indonésie avec l'intention de s'y établir. L'immatriculation NPWP à 16 chiffres et les déclarations s'effectuent sur le portail CoreTax de la DJP (coretaxdjp.pajak.go.id). En vertu du PMK 112/2025, les non-résidents éligibles (WPLN) utilisent le Form DGT pour bénéficier d'une convention fiscale (dont la convention France–Indonésie) sur les retenues à la source en Indonésie, tandis que les résidents fiscaux indonésiens (SPDN) utilisent le certificat de domicile fiscal de la DJP (SKD SPDN) à l'étranger.",
        ctaHref: "/services/tax",
        ctaLabel: "Voir nos services fiscaux et CoreTax",
      },
      {
        question:
          "Comment un étranger peut-il louer ou acquérir une villa à Bali en toute légalité ?",
        answer:
          "La Loi agraire fondamentale (UUPA n° 5/1960) réserve la pleine propriété (Hak Milik) aux citoyens indonésiens ; les montages par prête-nom (nominee) sont nuls de plein droit. Les cadres légaux accessibles aux étrangers sont le Hak Sewa (bail de longue durée / leasehold), le Hak Pakai résidentiel jusqu'à 80 ans au total sous PP 18/2021, ou le Hak Guna Bangunan (HGB) détenu par une PT PMA. Avant tout paiement, faites réaliser une due diligence indépendante du titre BPN, du zonage RDTR et des permis PBG/SLF.",
        ctaHref: "/services/property",
        ctaLabel: "Voir la due diligence immobilière",
      },
    ],
  },
};
