import Link from "next/link";
import type { Metadata } from "next";
import {
  ArrowRight,
  Building2,
  Calculator,
  Compass,
  FileText,
  Home,
  MapPin,
  Phone,
  Mail,
} from "lucide-react";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import {
  SSOT_ADDRESS,
  SSOT_CONTACT_POINTS,
  SSOT_TELEPHONE,
} from "@/components/seo/ssot-organization";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import { RUMAH_CLASS, RUMAH_VARS } from "@/lib/theme/rumahVars";
import { LOCALE_HUB_FAQS } from "./locale-home-hub-faq";
import { LOCALE_HUB_MATRIX } from "./locale-home-hub-matrix";

export type HubLocale = "id" | "it" | "ru" | "fr";

const ORIGIN = "https://balizero.com";
const PRIMARY_EMAIL = SSOT_CONTACT_POINTS[0].email;
const OFFICE_LINE = `${SSOT_ADDRESS.streetAddress}, ${SSOT_ADDRESS.addressLocality}, ${SSOT_ADDRESS.addressRegion} ${SSOT_ADDRESS.postalCode}, Indonesia`;

export const LOCALE_HOME_ALTERNATES = {
  en: ORIGIN,
  id: `${ORIGIN}/id`,
  it: `${ORIGIN}/it`,
  ru: `${ORIGIN}/ru`,
  fr: `${ORIGIN}/fr`,
  "x-default": ORIGIN,
} as const;

export const LOCALE_HUB_HOME_LABEL: Record<HubLocale, string> = {
  id: "Beranda Indonesia",
  it: "Home Italia",
  ru: "Главная на русском",
  fr: "Accueil Français",
};

interface HubService {
  href: string;
  icon: "visa" | "company" | "tax" | "property" | "kbli";
  title: string;
  summary: string;
  cta: string;
}

interface HubGuideGroup {
  topic: string;
  links: ReadonlyArray<{ href: string; title: string }>;
}

interface HubContent {
  locale: HubLocale;
  ogLocale: string;
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  h1: string;
  lead: string;
  trustLine: string;
  primaryCta: string;
  secondaryCta: string;
  servicesHeading: string;
  servicesSub: string;
  services: ReadonlyArray<HubService>;
  guidesHeading: string;
  guidesSub: string;
  guideGroups: ReadonlyArray<HubGuideGroup>;
  contactHeading: string;
  contactBody: string;
  officeLabel: string;
  hoursLabel: string;
  hoursValue: string;
  whatsappLabel: string;
  contactPageLabel: string;
  englishHubLabel: string;
}

const HUBS: Record<HubLocale, HubContent> = {
  id: {
    locale: "id",
    ogLocale: "id_ID",
    metaTitle:
      "Bali Zero Indonesia | Jasa Visa, KITAS, PT PMA, Pajak & Properti Bali",
    metaDescription:
      "Konsultan visa, KITAS, pendirian PT PMA, KBLI 2025, kepatuhan pajak CoreTax, dan due diligence properti di Bali. Berakar sejak 2006 di Kerobokan.",
    eyebrow: "Bali Zero · Bahasa Indonesia",
    h1: "Konsultan Visa, KITAS, PT PMA, Pajak & Properti di Bali",
    lead: "Tim berlisensi di Kerobokan, Bali, menangani izin tinggal WNA (KITAS, Second Home E33, Remote Worker E33G), pendirian perusahaan PT PMA dan KBLI 2025 via OSS RBA, pelaporan pajak CoreTax/NPWP/SPT, serta pemeriksaan legal properti secara transparan.",
    trustLine:
      "Berakar pada CV Bayu Santero (berdiri 2006 di Kerobokan, Bali) · Beroperasi sebagai PT Bayu Bali Nol (Bali Zero).",
    primaryCta: "Konsultasi via WhatsApp",
    secondaryCta: "Lihat Semua Layanan",
    servicesHeading: "Layanan Utama di Bali & Indonesia",
    servicesSub:
      "Tarif resmi transparan, daftar dokumen jelas, dan pendampingan langsung oleh konsultan kami di Bali.",
    services: [
      {
        href: "/id/services/visa",
        icon: "visa",
        title: "Visa & KITAS Indonesia",
        summary:
          "Pengurusan KITAS Investor (E28A), KITAS Kerja (E23), Remote Worker (E33G), Second Home (E33/E33E/E33F), KITAS Keluarga, hingga perpanjangan dan KITAP.",
        cta: "Detail & Tarif Visa",
      },
      {
        href: "/id/services/company",
        icon: "company",
        title: "Pendirian PT PMA & Perizinan",
        summary:
          "Akta notaris, SK AHU, NIB OSS RBA sesuai PP 28/2025, pemetaan kode KBLI 2025, SLHS restoran, dan izin operasional di Bali.",
        cta: "Detail Pendirian PT PMA",
      },
      {
        href: "/id/services/tax",
        icon: "tax",
        title: "Pajak, NPWP & CoreTax",
        summary:
          "Registrasi NPWP pribadi & badan di CoreTax, pelaporan pajak bulanan, SPT Tahunan, laporan LKPM, serta pendaftaran BPJS.",
        cta: "Detail Layanan Pajak",
      },
      {
        href: "/id/services/property",
        icon: "property",
        title: "Due Diligence Properti Bali",
        summary:
          "Verifikasi sertifikat BPN (SHM, SHGB, SHP), cek zonasi RTRW, perjanjian sewa (Hak Sewa), serta izin bangunan PBG & SLF sebelum transaksi.",
        cta: "Detail Due Diligence",
      },
      {
        href: "/id/kbli",
        icon: "kbli",
        title: "Cek KBLI 2025 & PMA (1.559 Kode)",
        summary:
          "Periksa klasifikasi KBLI 2025, tingkat risiko OSS RBA, serta pembatasan kepemilikan asing dan aturan provinsi Bali dalam Bahasa Indonesia.",
        cta: "Cek KBLI 2025",
      },
      {
        href: "/kbli/foreign-ownership-index",
        icon: "kbli",
        title: "Indeks Kepemilikan Asing KBLI 2025",
        summary:
          "Cari seluruh 1.559 kode KBLI 2025 dan padanan BPS KBLI 2020 (mis. 55193 → 55203), batas PMA, risiko PP 28/2025, dan status Bali.",
        cta: "Buka Indeks PMA KBLI",
      },
    ],
    guidesHeading: "Panduan Pilihan Bahasa Indonesia",
    guidesSub:
      "Referensi regulasi terbaru untuk investor asing, ekspatriat, dan pelaku usaha di Bali.",
    guideGroups: [
      {
        topic: "Visa & KITAS",
        links: [
          {
            href: "/id/visas/e33g-remote-worker-visa-guide",
            title: "Panduan Visa Remote Worker E33G Indonesia",
          },
          {
            href: "/id/visas/investor-kitas-guide",
            title: "Investor KITAS (E28A): Syarat & Alur",
          },
          {
            href: "/id/visas/work-permit-costs",
            title: "Rincian Biaya Izin Kerja & KITAS Kerja",
          },
          {
            href: "/id/visas/kitas-extension-renewal-guide",
            title: "Perpanjangan KITAS: Jadwal, Dokumen & Proses",
          },
        ],
      },
      {
        topic: "PT PMA & KBLI 2025",
        links: [
          {
            href: "/id/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
            title: "Biaya Pendirian PT PMA, Modal & Anggaran Tahunan",
          },
          {
            href: "/id/business/is-nib-enough-bali-pma-risk-based-licensing-check",
            title: "Apakah NIB Cukup? Cek Perizinan Risiko PP 28/2025",
          },
          {
            href: "/id/business/bali-oss-restrictions-pma-kbli-before-lease",
            title: "Pembatasan KBLI PMA di Bali Sebelum Sewa Lokasi",
          },
        ],
      },
      {
        topic: "Pajak & CoreTax",
        links: [
          {
            href: "/id/taxes/coretax-npwp16-vs-npwp15-foreigners",
            title: "Migrasi NPWP 16 Digit & CoreTax untuk WNA",
          },
          {
            href: "/id/taxes/bphtb-property-transfer-tax",
            title: "Pajak BPHTB Properti: Tarif & Perhitungan",
          },
          {
            href: "/id/taxes/double-tax-agreement-claiming-benefits",
            title: "Cara Klaim Manfaat P3B (Tax Treaty) Indonesia",
          },
        ],
      },
      {
        topic: "Properti & Sertifikat Tanah",
        links: [
          {
            href: "/id/property/buying-property-bali-foreigners-guide",
            title: "Panduan Orang Asing Membeli Properti di Bali",
          },
          {
            href: "/id/property/land-certificates-indonesia-guide",
            title: "Sertifikat Tanah Indonesia: SHM, SHGB, SHP & SHSRS",
          },
          {
            href: "/id/property/leasehold-vs-freehold",
            title: "Perbandingan Hak Sewa (Leasehold) vs HGB/Freehold",
          },
        ],
      },
    ],
    contactHeading: "Hubungi Kantor Bali Zero di Kerobokan",
    contactBody:
      "Diskusikan kebutuhan visa, PT PMA, pajak, atau properti Anda langsung dengan konsultan kami sebelum mengambil keputusan legal.",
    officeLabel: "Kantor",
    hoursLabel: "Jam Operasional",
    hoursValue: "Senin–Jumat, 09:00–17:00 WITA (dengan janji temu)",
    whatsappLabel: "Chat WhatsApp Sekarang",
    contactPageLabel: "Halaman Kontak & Peta Kantor",
    englishHubLabel: "English Homepage",
  },
  it: {
    locale: "it",
    ogLocale: "it_IT",
    metaTitle:
      "Consulente Visti, KITAS, PT PMA e Immobili a Bali | Bali Zero",
    metaDescription:
      "Consulenza a Bali in italiano per visti e KITAS (E33G, Second Home E33, Investor E28A, Pensione), apertura società PT PMA, KBLI 2025, fisco e immobili.",
    eyebrow: "Bali Zero · Italiano",
    h1: "Consulente Visti, KITAS, Società PT PMA, Fisco e Immobili a Bali",
    lead: "Con sede a Kerobokan, Bali, il nostro team autorizzato segue privati e imprenditori in tutta la procedura indonesiana: visti e KITAS, costituzione societaria PT PMA con verifica KBLI 2025 su OSS RBA, conformità fiscale CoreTax e due diligence immobiliare indipendente.",
    trustLine:
      "Radici in CV Bayu Santero (fondata nel 2006 a Kerobokan, Bali) · Operativa come PT Bayu Bali Nol (Bali Zero).",
    primaryCta: "Scrivici su WhatsApp",
    secondaryCta: "Esplora i Servizi",
    servicesHeading: "Servizi Legali e Operativi a Bali",
    servicesSub:
      "Listino pubblico trasparente, verifica normativa prima di firmare contratti e supporto diretto dal nostro ufficio di Bali.",
    services: [
      {
        href: "/it/services/visa",
        icon: "visa",
        title: "Visti & KITAS Indonesia",
        summary:
          "Investor KITAS (E28A), Working KITAS (E23), Remote Worker (E33G), Second Home (E33) e percorsi pensionati (E33E/E33F), visti familiari e rinnovi.",
        cta: "Visti & Listino Ufficiale",
      },
      {
        href: "/it/services/company",
        icon: "company",
        title: "Aprire una Società PT PMA",
        summary:
          "Atto notarile, registrazione AHU, NIB e licenze OSS RBA (PP 28/2025), scelta codici KBLI 2025, licenza SLHS ristorazione e apertura operativa.",
        cta: "Costituzione PT PMA",
      },
      {
        href: "/it/services/tax",
        icon: "tax",
        title: "Fiscalità, NPWP & CoreTax",
        summary:
          "Registrazione NPWP personale e societario su CoreTax, dichiarazioni mensili, SPT annuale, report trimestrali LKPM e compliance BPJS.",
        cta: "Consulenza Fiscale",
      },
      {
        href: "/it/services/property",
        icon: "property",
        title: "Due Diligence Immobiliare",
        summary:
          "Verifica certificati BPN (SHM, SHGB, SHP), controllo zonizzazione RTRW, revisione contratti Hak Sewa (leasehold) e permessi PBG/SLF.",
        cta: "Audit Immobiliare",
      },
      {
        href: "/it/kbli",
        icon: "kbli",
        title: "Navigatore KBLI 2025 (1.559 Codici)",
        summary:
          "Verifica i codici attività KBLI 2025, i limiti di proprietà straniera e le restrizioni provinciali di Bali prima di firmare un affitto.",
        cta: "Apri Navigatore KBLI",
      },
      {
        href: "/kbli/foreign-ownership-index",
        icon: "kbli",
        title: "Indice Proprietà Straniera KBLI 2025",
        summary:
          "Cerca tutti i 1.559 codici KBLI 2025 e la tabella BPS KBLI 2020 (es. 55193 → 55203), i limiti PMA, i livelli di rischio PP 28/2025 e lo stato a Bali.",
        cta: "Apri Indice PMA KBLI",
      },
    ],
    guidesHeading: "Guide Essenziali in Italiano",
    guidesSub:
      "Approfondimenti verificati sulle norme indonesiane per vivere, lavorare o investire a Bali.",
    guideGroups: [
      {
        topic: "Visti & KITAS",
        links: [
          {
            href: "/visa/second-home/it",
            title: "Visto Second Home E33 Indonesia: Requisiti e Percorsi",
          },
          {
            href: "/it/visas/e33g-remote-worker-visa-guide",
            title:
              "Visto Remote Worker E33G: Requisiti, Costi e Regola 183 Giorni",
          },
          {
            href: "/it/visas/retirement-visa-indonesia",
            title: "Visto Pensione Indonesia: E33E (5 Anni) vs E33F (1 Anno)",
          },
          {
            href: "/it/visas/investor-kitas-guide",
            title: "Investor KITAS E28A: Quote PT PMA e Procedura",
          },
        ],
      },
      {
        topic: "PT PMA & Licenze KBLI",
        links: [
          {
            href: "/it/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
            title: "Aprire una PT PMA a Bali: Costi, Capitale e Budget",
          },
          {
            href: "/it/business/is-nib-enough-bali-pma-risk-based-licensing-check",
            title: "Basta la NIB a Bali? Licenze a Rischio PP 28/2025",
          },
          {
            href: "/it/business/bali-oss-restrictions-pma-kbli-before-lease",
            title: "Restrizioni OSS KBLI a Bali Prima di Affittare",
          },
        ],
      },
      {
        topic: "Tasse & Residenza Fiscale",
        links: [
          {
            href: "/it/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026",
            title: "Regola dei 183 Giorni e Residenza Fiscale in Indonesia",
          },
          {
            href: "/it/taxes/coretax-npwp16-vs-npwp15-foreigners",
            title: "NPWP a 16 Cifre e CoreTax per Stranieri",
          },
          {
            href: "/it/taxes/double-tax-agreement-claiming-benefits",
            title: "Convenzioni Contro le Doppie Imposizioni (P3B)",
          },
        ],
      },
      {
        topic: "Immobili & Terreni",
        links: [
          {
            href: "/it/property/buying-property-bali-foreigners-guide",
            title: "Comprare Casa o Villa a Bali da Stranieri",
          },
          {
            href: "/it/property/leasehold-vs-freehold",
            title: "Leasehold (Hak Sewa) vs HGB/Freehold in Indonesia",
          },
          {
            href: "/it/property/land-certificates-indonesia-guide",
            title: "Certificati Fondiari Indonesiani: SHM, SHGB, SHP",
          },
        ],
      },
    ],
    contactHeading: "Contatta il Nostro Ufficio a Kerobokan, Bali",
    contactBody:
      "Prima di firmare un contratto o richiedere un visto, confrontati con il team Bali Zero per verificare requisiti, tempistiche e conformità reale.",
    officeLabel: "Ufficio",
    hoursLabel: "Orari",
    hoursValue: "Lunedì–Venerdì, 09:00–17:00 WITA (su appuntamento)",
    whatsappLabel: "Contattaci su WhatsApp",
    contactPageLabel: "Pagina Contatti & Indicazioni",
    englishHubLabel: "English Homepage",
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle:
      "Bali Zero на русском | Визы, KITAS, PT PMA, Налоги и Недвижимость на Бали",
    metaDescription:
      "Лицензированная поддержка на Бали: оформление виз и KITAS, регистрация PT PMA и коды KBLI 2025, налоговый учёт в Индонезии и юридическая проверка недвижимости.",
    eyebrow: "Bali Zero · Русский",
    h1: "Визы, KITAS, компании PT PMA, налоги и недвижимость на Бали",
    lead: "Лицензированная команда в Керобокане (Бали) сопровождает иностранцев и инвесторов в Индонезии: оформление KITAS и виз, регистрация PT PMA с проверкой KBLI 2025 в системе OSS RBA, налоговая отчётность CoreTax и независимая юридическая проверка недвижимости.",
    trustLine:
      "История группы с 2006 года (CV Bayu Santero, Керобокан, Бали) · Действующее юридическое лицо: PT Bayu Bali Nol (Bali Zero).",
    primaryCta: "Написать в WhatsApp",
    secondaryCta: "Все услуги и тарифы",
    servicesHeading: "Ключевые услуги на Бали и в Индонезии",
    servicesSub:
      "Прозрачные опубликованные тарифы, проверка требований до подачи документов и работа через наш офис на Бали.",
    services: [
      {
        href: "/ru/services/visa",
        icon: "visa",
        title: "Визы и KITAS в Индонезии",
        summary:
          "Investor KITAS (E28A), Working KITAS (E23), Remote Worker (E33G), Second Home (E33/E33E/E33F), семейные визы, продление и KITAP.",
        cta: "Услуги и тарифы по визам",
      },
      {
        href: "/ru/services/company",
        icon: "company",
        title: "Открытие компании PT PMA",
        summary:
          "Нотариальный акт, регистрация AHU, получение NIB через OSS RBA (PP 28/2025), подбор кодов KBLI 2025 и операционные лицензии на Бали.",
        cta: "Регистрация PT PMA",
      },
      {
        href: "/ru/services/tax",
        icon: "tax",
        title: "Налоги, NPWP и CoreTax",
        summary:
          "Регистрация личного и корпоративного NPWP, ежемесячная отчётность, годовые декларации SPT, отчёты LKPM и BPJS.",
        cta: "Налоговое сопровождение",
      },
      {
        href: "/ru/services/property",
        icon: "property",
        title: "Юридическая проверка недвижимости",
        summary:
          "Проверка земельных сертификатов BPN (SHM, SHGB, SHP), зонирования RTRW, договоров аренды Hak Sewa и разрешений PBG/SLF.",
        cta: "Due Diligence недвижимости",
      },
      {
        href: "/ru/kbli",
        icon: "kbli",
        title: "Навигатор KBLI 2025 (1 559 кодов)",
        summary:
          "Проверка кодов деятельности KBLI 2025, лимитов иностранного владения и региональных ограничений Бали.",
        cta: "Открыть навигатор KBLI",
      },
      {
        href: "/kbli/foreign-ownership-index",
        icon: "kbli",
        title: "Индекс иностранного владения KBLI 2025",
        summary:
          "Поиск по всем 1 559 кодам KBLI 2025 и соответствиям BPS KBLI 2020 (например, 55193 → 55203), квотам PMA, рискам PP 28/2025 и статусу Бали.",
        cta: "Открыть индекс PMA KBLI",
      },
    ],
    guidesHeading: "Подробные руководства на русском языке",
    guidesSub:
      "Актуальные разборы индонезийских законов для переезда, запуска бизнеса и инвестиций на Бали.",
    guideGroups: [
      {
        topic: "Визы и KITAS",
        links: [
          {
            href: "/ru/visas/e33g-remote-worker-visa-guide",
            title: "Виза удалённого работника E33G в Индонезии",
          },
          {
            href: "/ru/visas/investor-kitas-guide",
            title: "Инвесторский KITAS (E28A): требования и этапы",
          },
          {
            href: "/ru/visas/kitas-extension-renewal-guide",
            title: "Продление KITAS: сроки, документы и порядок",
          },
          {
            href: "/ru/visas/tourist-visa-extension-indonesia-guide",
            title: "Продление туристической визы B1 и C1",
          },
        ],
      },
      {
        topic: "PT PMA и лицензии KBLI",
        links: [
          {
            href: "/ru/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
            title: "Открытие PT PMA на Бали: стоимость, капитал и бюджет",
          },
          {
            href: "/ru/business/is-nib-enough-bali-pma-risk-based-licensing-check",
            title:
              "Достаточно ли NIB? Риск-ориентированное лицензирование PP 28/2025",
          },
          {
            href: "/ru/business/bali-oss-restrictions-pma-kbli-before-lease",
            title: "Ограничения OSS KBLI на Бали до подписания аренды",
          },
        ],
      },
      {
        topic: "Налоги в Индонезии",
        links: [
          {
            href: "/ru/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026",
            title: "Правило 183 дней и налоговое резидентство в Индонезии",
          },
          {
            href: "/ru/taxes/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now",
            title: "Налоговые правила Индонезии для экспатов и инвесторов",
          },
          {
            href: "/ru/taxes/indonesia-keeps-kek-tax-holidays-but-globe-top-up-tax-looms",
            title:
              "Налоговые каникулы KEK и глобальный минимальный налог (GloBE)",
          },
        ],
      },
      {
        topic: "Недвижимость и земля",
        links: [
          {
            href: "/ru/property/buying-property-bali-foreigners-guide",
            title: "Покупка недвижимости на Бали иностранцем: законные формы",
          },
          {
            href: "/ru/property/leasehold-vs-freehold",
            title: "Leasehold (Hak Sewa) против HGB и Freehold",
          },
          {
            href: "/ru/property/land-certificates-indonesia-guide",
            title: "Земельные сертификаты Индонезии: SHM, SHGB, SHP",
          },
        ],
      },
    ],
    contactHeading: "Связаться с офисом Bali Zero в Керобокане",
    contactBody:
      "Получите предметную консультацию по визе, регистрации PT PMA, налогам или проверке объекта недвижимости до внесения депозита.",
    officeLabel: "Офис",
    hoursLabel: "Часы работы",
    hoursValue: "Понедельник–Пятница, 09:00–17:00 WITA (по записи)",
    whatsappLabel: "Связаться в WhatsApp",
    contactPageLabel: "Контакты и адрес офиса",
    englishHubLabel: "English Homepage",
  },
  fr: {
    locale: "fr",
    ogLocale: "fr_FR",
    metaTitle:
      "Bali Zero en français | Visas, KITAS, Société PT PMA, Fiscalité & Immobilier",
    metaDescription:
      "Cabinet licencié à Bali : visas et KITAS (E33G, Second Home E33, Investor E28A, Retraite), création PT PMA, KBLI 2025, fiscalité CoreTax et audit immobilier.",
    eyebrow: "Bali Zero · Français",
    h1: "Visas, KITAS, Société PT PMA, Fiscalité et Immobilier à Bali",
    lead: "Basée à Kerobokan (Bali), notre équipe licenciée accompagne les expatriés et investisseurs en Indonésie : permis de séjour KITAS et visas, création de société PT PMA et licences KBLI 2025 via OSS RBA, conformité fiscale CoreTax et due diligence immobilière indépendante.",
    trustLine:
      "Ancrage depuis 2006 (CV Bayu Santero à Kerobokan, Bali) · Entité opérationnelle : PT Bayu Bali Nol (Bali Zero).",
    primaryCta: "Écrire sur WhatsApp",
    secondaryCta: "Voir tous nos services",
    servicesHeading: "Nos services clés à Bali et en Indonésie",
    servicesSub:
      "Tarifs publics transparents, vérification réglementaire en amont et suivi direct depuis notre bureau à Bali.",
    services: [
      {
        href: "/fr/services/visa",
        icon: "visa",
        title: "Visas & KITAS Indonésie",
        summary:
          "Investor KITAS (E28A), Working KITAS (E23), Remote Worker (E33G), Second Home (E33), visa retraite (E33E/E33F), visas famille et renouvellements.",
        cta: "Tarifs & visas",
      },
      {
        href: "/fr/services/company",
        icon: "company",
        title: "Création de PT PMA & Licences",
        summary:
          "Acte notarié, immatriculation AHU, NIB OSS RBA (PP 28/2025), sélection des codes KBLI 2025, certificat SLHS et licences d'exploitation à Bali.",
        cta: "Créer une PT PMA",
      },
      {
        href: "/fr/services/tax",
        icon: "tax",
        title: "Fiscalité, NPWP & CoreTax",
        summary:
          "Immatriculation NPWP personnel et société sur CoreTax, déclarations mensuelles, SPT annuel, rapports trimestriels LKPM et BPJS.",
        cta: "Conformité fiscale",
      },
      {
        href: "/fr/services/property",
        icon: "property",
        title: "Due Diligence Immobilière",
        summary:
          "Vérification des certificats fonciers BPN (SHM, SHGB, SHP), contrôle de zonage RTRW, baux Hak Sewa (leasehold) et permis PBG/SLF.",
        cta: "Audit immobilier",
      },
      {
        href: "/fr/kbli",
        icon: "kbli",
        title: "Navigateur KBLI 2025 (1 559 codes)",
        summary:
          "Consultez les codes d'activité KBLI 2025, les plafonds de détention étrangère et les restrictions provinciales à Bali.",
        cta: "Ouvrir le navigateur KBLI",
      },
      {
        href: "/kbli/foreign-ownership-index",
        icon: "kbli",
        title: "Index Propriété Étrangère KBLI 2025",
        summary:
          "Recherchez parmi les 1 559 codes KBLI 2025 et la correspondance BPS KBLI 2020 (ex. 55193 → 55203), les plafonds PMA, le risque PP 28/2025 et le statut à Bali.",
        cta: "Ouvrir l'index PMA KBLI",
      },
    ],
    guidesHeading: "Guides de référence en français",
    guidesSub:
      "Analyses réglementaires actualisées pour s'installer, entreprendre ou investir en Indonésie.",
    guideGroups: [
      {
        topic: "Visas & KITAS",
        links: [
          {
            href: "/fr/visas/e33g-remote-worker-visa-guide",
            title: "Visa Remote Worker E33G : conditions, coût et fiscalité",
          },
          {
            href: "/fr/visas/retirement-visa-indonesia",
            title: "Visa Retraite en Indonésie : E33E vs E33F",
          },
          {
            href: "/fr/visas/investor-kitas-guide",
            title: "Investor KITAS (E28A) : capital PT PMA et démarches",
          },
          {
            href: "/fr/visas/tourist-visa-extension-indonesia-guide",
            title: "Prolongation du visa touristique B1 et C1",
          },
        ],
      },
      {
        topic: "PT PMA & Licences KBLI",
        links: [
          {
            href: "/fr/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
            title: "Créer une PT PMA à Bali : coûts, capital et budget",
          },
          {
            href: "/fr/business/is-nib-enough-bali-pma-risk-based-licensing-check",
            title: "Le NIB suffit-il à Bali ? Licences par risque PP 28/2025",
          },
          {
            href: "/fr/business/bali-oss-restrictions-pma-kbli-before-lease",
            title: "Restrictions OSS KBLI à Bali avant de signer un bail",
          },
        ],
      },
      {
        topic: "Fiscalité en Indonésie",
        links: [
          {
            href: "/fr/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026",
            title: "Règle des 183 jours et résidence fiscale en Indonésie",
          },
          {
            href: "/fr/taxes/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now",
            title:
              "Règles fiscales en Indonésie pour expatriés et investisseurs",
          },
          {
            href: "/fr/taxes/indonesia-keeps-kek-tax-holidays-but-globe-top-up-tax-looms",
            title: "Exonération fiscale KEK et impôt minimum mondial (GloBE)",
          },
        ],
      },
      {
        topic: "Immobilier & Foncier",
        links: [
          {
            href: "/fr/property/buying-property-bali-foreigners-guide",
            title: "Acheter une villa à Bali en tant qu'étranger",
          },
          {
            href: "/fr/property/leasehold-vs-freehold",
            title: "Leasehold (Hak Sewa) vs HGB/Freehold en Indonésie",
          },
          {
            href: "/fr/property/land-certificates-indonesia-guide",
            title: "Certificats fonciers indonésiens : SHM, SHGB, SHP",
          },
        ],
      },
    ],
    contactHeading: "Contacter le bureau Bali Zero à Kerobokan",
    contactBody:
      "Vérifiez vos options de visa, structure PT PMA, fiscalité ou statut foncier avec notre équipe avant tout engagement.",
    officeLabel: "Bureau",
    hoursLabel: "Horaires",
    hoursValue: "Lundi–Vendredi, 09h00–17h00 WITA (sur rendez-vous)",
    whatsappLabel: "Discuter sur WhatsApp",
    contactPageLabel: "Page contact & plan d'accès",
    englishHubLabel: "English Homepage",
  },
};

export function buildLocaleHubMetadata(locale: HubLocale): Metadata {
  const hub = HUBS[locale];
  const url = `${ORIGIN}/${locale}`;
  return {
    title: { absolute: hub.metaTitle },
    description: hub.metaDescription,
    alternates: {
      canonical: url,
      languages: { ...LOCALE_HOME_ALTERNATES },
    },
    openGraph: {
      type: "website",
      locale: hub.ogLocale,
      siteName: "Bali Zero",
      url,
      title: hub.metaTitle,
      description: hub.metaDescription,
      images: [
        {
          url: "/static/og-image.jpg",
          width: 1200,
          height: 630,
          alt: hub.metaTitle,
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      creator: "@balizero",
      title: hub.metaTitle,
      description: hub.metaDescription,
      images: ["/static/og-image.jpg"],
    },
  };
}

function ServiceIcon({ icon }: { icon: HubService["icon"] }) {
  const props = {
    className: "w-5 h-5",
    style: { color: "var(--r19-copper)" },
  };
  switch (icon) {
    case "visa":
      return <Compass {...props} />;
    case "company":
      return <Building2 {...props} />;
    case "tax":
      return <Calculator {...props} />;
    case "property":
      return <Home {...props} />;
    case "kbli":
      return <FileText {...props} />;
  }
}

export function LocaleHomeHub({ locale }: { locale: HubLocale }) {
  const hub = HUBS[locale];
  const faqSection = LOCALE_HUB_FAQS[locale];
  const matrixSection = LOCALE_HUB_MATRIX[locale];
  const pageUrl = `${ORIGIN}/${locale}`;
  const webPageJsonLd = {
    "@context": "https://schema.org",
    "@type": "WebPage",
    "@id": `${pageUrl}#webpage`,
    url: pageUrl,
    name: hub.metaTitle,
    description: hub.metaDescription,
    inLanguage: locale,
    isPartOf: { "@id": `${ORIGIN}/#website` },
    about: { "@id": `${ORIGIN}/#organization` },
  };
  const faqJsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    "@id": `${pageUrl}#faq`,
    inLanguage: locale,
    mainEntity: faqSection.items.map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: {
        "@type": "Answer",
        text: item.answer,
      },
    })),
  };

  return (
    <>
      <ContentLangSync locale={locale} />
      <BreadcrumbJsonLd
        items={[
          { name: "Bali Zero", url: ORIGIN },
          { name: LOCALE_HUB_HOME_LABEL[locale], url: pageUrl },
        ]}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(webPageJsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }}
      />
      <div
        lang={locale}
        className={`min-h-screen ${RUMAH_CLASS}`}
        style={{
          ...RUMAH_VARS,
          background: "var(--surface-base)",
          color: "var(--text-primary)",
        }}
      >
        <section style={{ borderBottom: "1px solid var(--border-subtle)" }}>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <p
              className="text-xs font-semibold uppercase tracking-[0.16em] mb-4"
              style={{ color: "var(--r19-copper)" }}
            >
              {hub.eyebrow}
            </p>
            <h1
              className="tracking-tight mb-5 max-w-3xl"
              style={{
                fontFamily: "var(--font-serif)",
                fontWeight: 500,
                fontSize: "clamp(30px, 4vw, 46px)",
                lineHeight: 1.12,
                color: "var(--text-primary)",
              }}
            >
              {hub.h1}
            </h1>
            <p
              className="text-base md:text-lg leading-relaxed max-w-3xl mb-4"
              style={{ color: "var(--text-secondary)" }}
            >
              {hub.lead}
            </p>
            <p
              className="text-sm mb-8"
              style={{ color: "var(--text-tertiary)" }}
            >
              {hub.trustLine}
            </p>
            <div className="flex flex-wrap gap-3">
              <a
                href={buildWhatsAppLink("home")}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg text-sm font-medium transition-opacity hover:opacity-90"
                style={{
                  background: "var(--r19-copper)",
                  color: "var(--r19-cta-ink, #fff)",
                }}
              >
                <Phone className="w-4 h-4" />
                {hub.primaryCta}
              </a>
              <Link
                href="/services"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg text-sm font-medium transition-colors"
                style={{
                  background: "var(--r19-surface)",
                  border: "1px solid var(--border-subtle)",
                  color: "var(--text-primary)",
                }}
              >
                {hub.secondaryCta}
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        </section>

        <section style={{ borderBottom: "1px solid var(--border-subtle)" }}>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <h2
              className="tracking-tight mb-2"
              style={{
                fontFamily: "var(--font-serif)",
                fontWeight: 500,
                fontSize: "clamp(24px, 2.6vw, 32px)",
                color: "var(--text-primary)",
              }}
            >
              {hub.servicesHeading}
            </h2>
            <p
              className="text-sm md:text-base mb-8 max-w-2xl"
              style={{ color: "var(--text-secondary)" }}
            >
              {hub.servicesSub}
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {hub.services.map((service) => (
                <Link
                  key={service.href}
                  href={service.href}
                  className="group flex flex-col justify-between rounded-xl p-6 transition-colors hover:border-[var(--r19-copper)]"
                  style={{
                    background: "var(--r19-surface)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div>
                    <div className="mb-4">
                      <ServiceIcon icon={service.icon} />
                    </div>
                    <h3
                      className="text-lg font-medium mb-2 group-hover:text-[var(--r19-copper)] transition-colors"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {service.title}
                    </h3>
                    <p
                      className="text-sm leading-relaxed mb-5"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {service.summary}
                    </p>
                  </div>
                  <span
                    className="inline-flex items-center gap-1.5 text-sm font-medium"
                    style={{ color: "var(--r19-copper)" }}
                  >
                    {service.cta}
                    <ArrowRight className="w-4 h-4" />
                  </span>
                </Link>
              ))}
            </div>
          </div>
        </section>

        <section style={{ borderBottom: "1px solid var(--border-subtle)" }}>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <h2
              className="tracking-tight mb-2"
              style={{
                fontFamily: "var(--font-serif)",
                fontWeight: 500,
                fontSize: "clamp(24px, 2.6vw, 32px)",
                color: "var(--text-primary)",
              }}
            >
              {hub.guidesHeading}
            </h2>
            <p
              className="text-sm md:text-base mb-8 max-w-2xl"
              style={{ color: "var(--text-secondary)" }}
            >
              {hub.guidesSub}
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {hub.guideGroups.map((group) => (
                <div
                  key={group.topic}
                  className="rounded-xl p-6"
                  style={{
                    background: "var(--r19-surface)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <h3
                    className="text-xs font-semibold uppercase tracking-[0.14em] mb-4"
                    style={{ color: "var(--r19-copper)" }}
                  >
                    {group.topic}
                  </h3>
                  <ul className="space-y-3">
                    {group.links.map((item) => (
                      <li key={item.href}>
                        <Link
                          href={item.href}
                          hrefLang={locale}
                          className="group inline-flex items-start gap-2 text-sm leading-snug hover:text-[var(--r19-copper)] transition-colors"
                          style={{ color: "var(--text-primary)" }}
                        >
                          <ArrowRight className="w-4 h-4 mt-0.5 shrink-0 opacity-60 group-hover:opacity-100" />
                          <span>{item.title}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section style={{ borderBottom: "1px solid var(--border-subtle)" }}>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <h2
              className="tracking-tight mb-2"
              style={{
                fontFamily: "var(--font-serif)",
                fontWeight: 500,
                fontSize: "clamp(24px, 2.6vw, 32px)",
                color: "var(--text-primary)",
              }}
            >
              {matrixSection.heading}
            </h2>
            <p
              className="text-sm md:text-base mb-8 max-w-3xl"
              style={{ color: "var(--text-secondary)" }}
            >
              {matrixSection.subheading}
            </p>
            <div
              className="overflow-x-auto rounded-xl"
              style={{
                background: "var(--r19-surface)",
                border: "1px solid var(--border-subtle)",
              }}
              data-locale-hub-matrix="true"
            >
              <table className="w-full min-w-[680px] border-collapse text-left text-sm">
                <thead>
                  <tr
                    style={{
                      borderBottom: "1px solid var(--border-subtle)",
                      color: "var(--r19-copper)",
                    }}
                  >
                    <th
                      scope="col"
                      className="px-5 py-3.5 text-xs font-semibold uppercase tracking-[0.12em]"
                    >
                      {matrixSection.colTopic}
                    </th>
                    <th
                      scope="col"
                      className="px-5 py-3.5 text-xs font-semibold uppercase tracking-[0.12em]"
                    >
                      {matrixSection.colRule}
                    </th>
                    <th
                      scope="col"
                      className="px-5 py-3.5 text-xs font-semibold uppercase tracking-[0.12em]"
                    >
                      {matrixSection.colLaw}
                    </th>
                    <th
                      scope="col"
                      className="px-5 py-3.5 text-xs font-semibold uppercase tracking-[0.12em]"
                    >
                      {matrixSection.colAction}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {matrixSection.rows.map((row) => (
                    <tr
                      key={row.topic}
                      style={{ borderBottom: "1px solid var(--border-subtle)" }}
                    >
                      <th
                        scope="row"
                        className="px-5 py-4 align-top font-medium"
                        style={{ color: "var(--text-primary)" }}
                      >
                        {row.topic}
                      </th>
                      <td
                        className="px-5 py-4 align-top leading-relaxed"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {row.keyRule}
                      </td>
                      <td
                        className="px-5 py-4 align-top text-xs leading-relaxed"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        <div>{row.primaryLaw}</div>
                        <a
                          href={row.sourceUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="underline underline-offset-4 hover:text-[var(--r19-copper)]"
                        >
                          {row.sourceLabel}
                        </a>
                      </td>
                      <td className="px-5 py-4 align-top whitespace-nowrap">
                        <Link
                          href={row.actionHref}
                          className="inline-flex items-center gap-1 font-medium hover:underline underline-offset-4"
                          style={{ color: "var(--r19-copper)" }}
                        >
                          {row.actionLabel}
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section style={{ borderBottom: "1px solid var(--border-subtle)" }}>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <h2
              className="tracking-tight mb-2"
              style={{
                fontFamily: "var(--font-serif)",
                fontWeight: 500,
                fontSize: "clamp(24px, 2.6vw, 32px)",
                color: "var(--text-primary)",
              }}
            >
              {faqSection.heading}
            </h2>
            <p
              className="text-sm md:text-base mb-8 max-w-3xl"
              style={{ color: "var(--text-secondary)" }}
            >
              {faqSection.subheading}
            </p>
            <div
              className="grid grid-cols-1 md:grid-cols-2 gap-6"
              data-locale-hub-faq="true"
            >
              {faqSection.items.map((item) => (
                <article
                  key={item.question}
                  className="rounded-xl p-6 flex flex-col justify-between gap-4"
                  style={{
                    background: "var(--r19-surface)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div>
                    <h3
                      data-faq-question="true"
                      className="text-base font-medium leading-snug mb-3"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {item.question}
                    </h3>
                    <p
                      data-faq-answer="true"
                      className="text-sm leading-relaxed"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {item.answer}
                    </p>
                  </div>
                  <Link
                    href={item.ctaHref}
                    className="inline-flex items-center gap-1.5 text-sm font-medium hover:underline underline-offset-4"
                    style={{ color: "var(--r19-copper)" }}
                  >
                    {item.ctaLabel}
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section>
          <div className="max-w-[1200px] mx-auto px-6 lg:px-8 py-12 lg:py-16">
            <div
              className="rounded-xl p-6 md:p-8 grid grid-cols-1 lg:grid-cols-3 gap-8 items-start"
              style={{
                background: "var(--r19-surface)",
                border: "1px solid var(--border-subtle)",
              }}
            >
              <div className="lg:col-span-2">
                <h2
                  className="tracking-tight mb-3"
                  style={{
                    fontFamily: "var(--font-serif)",
                    fontWeight: 500,
                    fontSize: "clamp(22px, 2.4vw, 28px)",
                    color: "var(--text-primary)",
                  }}
                >
                  {hub.contactHeading}
                </h2>
                <p
                  className="text-sm md:text-base leading-relaxed mb-6"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {hub.contactBody}
                </p>
                <div className="space-y-2 text-sm">
                  <p className="flex items-start gap-2">
                    <MapPin
                      className="w-4 h-4 mt-0.5 shrink-0"
                      style={{ color: "var(--r19-copper)" }}
                    />
                    <span>
                      <strong>{hub.officeLabel}:</strong> {OFFICE_LINE}
                    </span>
                  </p>
                  <p className="flex items-center gap-2">
                    <Mail
                      className="w-4 h-4 shrink-0"
                      style={{ color: "var(--r19-copper)" }}
                    />
                    <a
                      href={`mailto:${PRIMARY_EMAIL}`}
                      className="underline underline-offset-4 hover:text-[var(--r19-copper)]"
                    >
                      {PRIMARY_EMAIL}
                    </a>
                    <span aria-hidden="true">·</span>
                    <a
                      href={`tel:${SSOT_TELEPHONE}`}
                      className="underline underline-offset-4 hover:text-[var(--r19-copper)]"
                    >
                      {SSOT_TELEPHONE}
                    </a>
                  </p>
                  <p style={{ color: "var(--text-tertiary)" }}>
                    <strong>{hub.hoursLabel}:</strong> {hub.hoursValue}
                  </p>
                </div>
              </div>
              <div className="flex flex-col gap-3">
                <a
                  href={buildWhatsAppLink("home")}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-lg text-sm font-medium transition-opacity hover:opacity-90"
                  style={{
                    background: "var(--r19-copper)",
                    color: "var(--r19-cta-ink, #fff)",
                  }}
                >
                  <Phone className="w-4 h-4" />
                  {hub.whatsappLabel}
                </a>
                <Link
                  href="/contact"
                  className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-lg text-sm font-medium"
                  style={{
                    border: "1px solid var(--border-subtle)",
                    color: "var(--text-primary)",
                  }}
                >
                  {hub.contactPageLabel}
                </Link>
                <Link
                  href="/"
                  hrefLang="en"
                  className="text-center text-xs underline underline-offset-4 pt-2"
                  style={{ color: "var(--text-tertiary)" }}
                >
                  {hub.englishHubLabel}
                </Link>
              </div>
            </div>
          </div>
        </section>
      </div>
    </>
  );
}
