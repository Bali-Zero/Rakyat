import type { HubLocale } from "./locale-home-hub";

export interface LocaleMatrixRow {
  topic: string;
  keyRule: string;
  primaryLaw: string;
  sourceLabel: string;
  sourceUrl: string;
  actionLabel: string;
  actionHref: string;
}

export interface LocaleMatrixSection {
  heading: string;
  subheading: string;
  colTopic: string;
  colRule: string;
  colLaw: string;
  colAction: string;
  rows: ReadonlyArray<LocaleMatrixRow>;
}

const OFFICIAL = {
  imigrasi: "https://evisa.imigrasi.go.id/",
  oss: "https://oss.go.id/",
  pajak: "https://www.pajak.go.id/",
  peraturan: "https://peraturan.go.id/",
} as const;

export const LOCALE_HUB_MATRIX: Record<HubLocale, LocaleMatrixSection> = {
  id: {
    heading: "Ringkasan Regulasi Kunci Indonesia 2026–2027",
    subheading:
      "Aturan hukum resmi yang paling menentukan keputusan visa, PT PMA, pajak, dan properti di Bali sebelum menandatangani kontrak.",
    colTopic: "Bidang",
    colRule: "Ketentuan Utama",
    colLaw: "Dasar Hukum Resmi",
    colAction: "Alat & Layanan",
    rows: [
      {
        topic: "Visa & KITAS (B1, C1/C2, E28A, E23, E33G, E33)",
        keyRule:
          "B1 e-VOA 30 hari (+1×30 hari); C1/C2 single-entry 60 hari (dapat diperpanjang 2×60 hari); KITAS (E28A Investor, E23 Kerja, E33G Remote Worker, E33 Second Home) diajukan via portal resmi e-Visa.",
        primaryLaw: "Permenkumham No. 22/2023 & No. 11/2024",
        sourceLabel: "evisa.imigrasi.go.id",
        sourceUrl: OFFICIAL.imigrasi,
        actionLabel: "Layanan Visa & KITAS",
        actionHref: "/services/visa",
      },
      {
        topic: "Pendirian PT PMA & KBLI 2025",
        keyRule:
          "Modal ditempatkan/disetor min. IDR 2,5 miliar per PT PMA (Pasal 26 ayat 11), terpisah dari rencana investasi >IDR 10 miliar di luar tanah & bangunan per KBLI 5 digit per lokasi (Pasal 26 ayat 2, pengecualian ayat 5, serta aturan KBLI 2 digit per kabupaten/kota untuk F&B Pasal 26 ayat 3 huruf b & ayat 4). Kode vila 55203 (eks 55193) dicadangkan untuk Koperasi/UMKM (tertutup bagi PT PMA); restoran 56101 terbuka 100% PMA.",
        primaryLaw: "BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025 · Perka BKPM 7/2026",
        sourceLabel: "oss.go.id",
        sourceUrl: OFFICIAL.oss,
        actionLabel: "Indeks PMA KBLI 2025",
        actionHref: "/kbli/foreign-ownership-index",
      },
      {
        topic: "Pajak WNA, CoreTax & P3B",
        keyRule:
          "SPDN berlaku jika tinggal >183 hari dalam 12 bulan berjalan atau berniat menetap (PER-23/PJ/2025). Tarif PPh Badan umum 22%; WPLN memakai Form DGT terpadu (PMK 112/2025), sedangkan SPDN memakai SKD SPDN.",
        primaryLaw: "PER-23/PJ/2025 · PMK 112/2025 · UU HPP 7/2021",
        sourceLabel: "pajak.go.id",
        sourceUrl: OFFICIAL.pajak,
        actionLabel: "Layanan Pajak & CoreTax",
        actionHref: "/services/tax",
      },
      {
        topic: "Properti & Sertifikat Tanah Bali",
        keyRule:
          "WNA dilarang memegang Hak Milik (SHM) maupun skema nominee (batal demi hukum, Pasal 26 ayat 2 UUPA). Jalur sah: Hak Sewa (leasehold), Hak Pakai pribadi, atau HGB melalui PT PMA (30+20+30 tahun di atas tanah Negara/HPL).",
        primaryLaw: "UU No. 5/1960 (UUPA) · PP No. 18/2021",
        sourceLabel: "peraturan.go.id",
        sourceUrl: OFFICIAL.peraturan,
        actionLabel: "Cek Kelayakan Properti",
        actionHref: "/property/eligibility",
      },
    ],
  },
  it: {
    heading: "Quadro Normativo Essenziale Indonesia 2026–2027",
    subheading:
      "Le quattro regole di legge che guidano visti, società PT PMA, fisco CoreTax e acquisto o affitto immobili a Bali prima di firmare.",
    colTopic: "Ambito",
    colRule: "Regola Chiave",
    colLaw: "Fonte Normativa",
    colAction: "Strumenti & Servizi",
    rows: [
      {
        topic: "Visti & KITAS (B1, C1/C2, E28A, E23, E33G, E33)",
        keyRule:
          "e-VOA B1 30 giorni (+1×30); visti C1/C2 ingresso singolo 60 giorni (estendibili 2×60); KITAS (Investor E28A, Lavoro E23, Remote Worker E33G, Second Home E33, Pensione E33E/E33F) tramite portale ufficiale e-Visa.",
        primaryLaw: "Permenkumham 22/2023 & 11/2024",
        sourceLabel: "evisa.imigrasi.go.id",
        sourceUrl: OFFICIAL.imigrasi,
        actionLabel: "Servizio Visti & KITAS",
        actionHref: "/services/visa",
      },
      {
        topic: "Società PT PMA & KBLI 2025",
        keyRule:
          "Capitale versato minimo IDR 2,5 mld per società (Art. 26(11)), distinto dal piano di investimento >IDR 10 mld esclusi terreno ed edifici per codice KBLI a 5 cifre e sede (Art. 26(2), eccezioni Art. 26(5) e regola a 2 cifre per kabupaten/kota nella ristorazione/F&B Art. 26(3)(b) e 26(4)). Attività villa 55203 (ex 55193) riservata a Koperasi/UMKM (chiusa a PT PMA); ristoranti 56101 aperti al 100% PMA.",
        primaryLaw: "BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025 · Perka BKPM 7/2026",
        sourceLabel: "oss.go.id",
        sourceUrl: OFFICIAL.oss,
        actionLabel: "Indice PMA KBLI 2025",
        actionHref: "/kbli/foreign-ownership-index",
      },
      {
        topic: "Fiscalità, CoreTax & Trattati P3B",
        keyRule:
          "Residenza fiscale (SPDN) oltre 183 giorni in 12 mesi mobili o con intenzione di risiedere (PER-23/PJ/2025). Imposta societaria ordinaria (PPh Badan) 22%; i non residenti (WPLN) presentano il Form DGT unico (PMK 112/2025), i residenti (SPDN) lo SKD SPDN.",
        primaryLaw: "PER-23/PJ/2025 · PMK 112/2025 · UU HPP 7/2021",
        sourceLabel: "pajak.go.id",
        sourceUrl: OFFICIAL.pajak,
        actionLabel: "Consulenza Fiscale",
        actionHref: "/services/tax",
      },
      {
        topic: "Immobili & Titoli Fondiari a Bali",
        keyRule:
          "Agli stranieri sono vietati Hak Milik (SHM) e intestazioni fiduciarie/nominee (nulli di diritto, Art. 26(2) UUPA). Percorsi leciti: Hak Sewa (leasehold), Hak Pakai personale o HGB tramite PT PMA (30+20+30 anni su suolo statale/HPL).",
        primaryLaw: "Legge 5/1960 (UUPA) · PP 18/2021",
        sourceLabel: "peraturan.go.id",
        sourceUrl: OFFICIAL.peraturan,
        actionLabel: "Verifica Idoneità Immobili",
        actionHref: "/property/eligibility",
      },
    ],
  },
  ru: {
    heading: "Ключевые правовые ориентиры Индонезии 2026–2027",
    subheading:
      "Официальные нормы по визам, компаниям PT PMA, налогам CoreTax и недвижимости на Бали для проверки до подписания договоров.",
    colTopic: "Направление",
    colRule: "Основное правило",
    colLaw: "Нормативная база",
    colAction: "Инструменты и услуги",
    rows: [
      {
        topic: "Визы и KITAS (B1, C1/C2, E28A, E23, E33G, E33)",
        keyRule:
          "e-VOA B1 — 30 дней (+1×30); однократные визы C1/C2 — 60 дней (2 продления по 60); ВНЖ KITAS (E28A инвестор, E23 рабочий, E33G удалённая работа, E33 Second Home) оформляются через портал e-Visa.",
        primaryLaw: "Permenkumham № 22/2023 и № 11/2024",
        sourceLabel: "evisa.imigrasi.go.id",
        sourceUrl: OFFICIAL.imigrasi,
        actionLabel: "Услуги по визам и KITAS",
        actionHref: "/services/visa",
      },
      {
        topic: "Регистрация PT PMA и KBLI 2025",
        keyRule:
          "Оплаченный капитал от IDR 2,5 млрд на компанию (ст. 26(11)), отдельно от инвестплана >IDR 10 млрд без учёта земли и зданий на каждый 5-значный код KBLI и локацию (ст. 26(2), исключения ст. 26(5) и правило 2-значного кода по kabupaten/kota для общепита ст. 26(3)(b) и 26(4)). Код вилл 55203 (ранее 55193) зарезервирован за Koperasi/UMKM (закрыт для PT PMA); рестораны 56101 открыты до 100% PMA.",
        primaryLaw: "BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025 · Perka BKPM 7/2026",
        sourceLabel: "oss.go.id",
        sourceUrl: OFFICIAL.oss,
        actionLabel: "Индекс PMA KBLI 2025",
        actionHref: "/kbli/foreign-ownership-index",
      },
      {
        topic: "Налоги, CoreTax и соглашения DTA",
        keyRule:
          "Статус налогового резидента (SPDN) возникает при пребывании >183 дней за скользящие 12 месяцев или намерении проживать (PER-23/PJ/2025). Базовый налог на прибыль — 22%; нерезиденты (WPLN) подают единую Form DGT (PMK 112/2025), резиденты — SKD SPDN.",
        primaryLaw: "PER-23/PJ/2025 · PMK 112/2025 · UU HPP 7/2021",
        sourceLabel: "pajak.go.id",
        sourceUrl: OFFICIAL.pajak,
        actionLabel: "Налоговое сопровождение",
        actionHref: "/services/tax",
      },
      {
        topic: "Недвижимость и земля на Бали",
        keyRule:
          "Иностранцам запрещено прямое Hak Milik (SHM) и номинальное владение (ничтожно по ст. 26(2) закона UUPA). Законные формы: долгосрочная аренда Hak Sewa, личный Hak Pakai или HGB через PT PMA (30+20+30 лет на госземле/HPL).",
        primaryLaw: "Закон № 5/1960 (UUPA) · PP № 18/2021",
        sourceLabel: "peraturan.go.id",
        sourceUrl: OFFICIAL.peraturan,
        actionLabel: "Проверка прав на недвижимость",
        actionHref: "/property/eligibility",
      },
    ],
  },
  fr: {
    heading: "Repères Réglementaires Clés en Indonésie 2026–2027",
    subheading:
      "Les règles officielles déterminantes pour les visas, sociétés PT PMA, obligations CoreTax et acquisitions immobilières à Bali.",
    colTopic: "Domaine",
    colRule: "Règle Principale",
    colLaw: "Base Légale Officielle",
    colAction: "Outils & Services",
    rows: [
      {
        topic: "Visas & KITAS (B1, C1/C2, E28A, E23, E33G, E33)",
        keyRule:
          "e-VOA B1 30 jours (+1×30) ; visas C1/C2 entrée simple 60 jours (prolongeables 2×60) ; permis KITAS (Investor E28A, Travail E23, Remote Worker E33G, Second Home E33, Retraite E33E/E33F) via le portail officiel e-Visa.",
        primaryLaw: "Permenkumham n° 22/2023 et n° 11/2024",
        sourceLabel: "evisa.imigrasi.go.id",
        sourceUrl: OFFICIAL.imigrasi,
        actionLabel: "Service Visas & KITAS",
        actionHref: "/services/visa",
      },
      {
        topic: "Création de PT PMA & KBLI 2025",
        keyRule:
          "Capital libéré minimum de 2,5 mds IDR par société (Art. 26(11)), distinct du plan d'investissement >10 mds IDR hors terrain et bâti par code KBLI à 5 chiffres et site (Art. 26(2), exceptions Art. 26(5) et règle à 2 chiffres par kabupaten/kota pour la restauration Art. 26(3)(b) et 26(4)). L'activité villa 55203 (ex-55193) est réservée aux Koperasi/UMKM (fermée aux PT PMA) ; la restauration 56101 est ouverte à 100 % PMA.",
        primaryLaw: "BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025 · Perka BKPM 7/2026",
        sourceLabel: "oss.go.id",
        sourceUrl: OFFICIAL.oss,
        actionLabel: "Index PMA KBLI 2025",
        actionHref: "/kbli/foreign-ownership-index",
      },
      {
        topic: "Fiscalité, CoreTax & Conventions P3B",
        keyRule:
          "Résidence fiscale (SPDN) au-delà de 183 jours sur 12 mois glissants ou en cas d'intention de résider (PER-23/PJ/2025). Impôt sur les sociétés de droit commun à 22 % ; les non-résidents (WPLN) déposent le Form DGT unifié (PMK 112/2025), les résidents (SPDN) le SKD SPDN.",
        primaryLaw: "PER-23/PJ/2025 · PMK 112/2025 · UU HPP 7/2021",
        sourceLabel: "pajak.go.id",
        sourceUrl: OFFICIAL.pajak,
        actionLabel: "Service Fiscal & CoreTax",
        actionHref: "/services/tax",
      },
      {
        topic: "Immobilier & Titres Fonciers à Bali",
        keyRule:
          "La pleine propriété Hak Milik (SHM) et les montages prête-noms (nominee) sont nuls de plein droit pour les étrangers (Art. 26(2) UUPA). Voies légales : bail de longue durée (Hak Sewa), Hak Pakai personnel ou HGB via PT PMA (30+20+30 ans sur foncier d'État/HPL).",
        primaryLaw: "Loi n° 5/1960 (UUPA) · PP n° 18/2021",
        sourceLabel: "peraturan.go.id",
        sourceUrl: OFFICIAL.peraturan,
        actionLabel: "Vérifier son Éligibilité Foncière",
        actionHref: "/property/eligibility",
      },
    ],
  },
};
