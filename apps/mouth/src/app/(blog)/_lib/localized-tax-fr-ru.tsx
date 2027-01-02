import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { TAX_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type TaxFrRuLocale = "fr" | "ru";

const ORIGIN = "https://balizero.com";

export { TAX_SERVICE_ALTERNATES };

export const LIVE_TAX_FR_RU_SKUS = [
  { id: "npwp", category: "consultant_services", key: "NPWP Personal + Coretax Activation" },
  { id: "coretaxCo", category: "tax_accounting.standalone_services", key: "Coretax Activation — Company" },
  { id: "meeting", category: "tax_accounting.standalone_services", key: "Tax Meeting" },
  { id: "annualCompany", category: "tax_accounting.annual_standalone", key: "Annual Tax Company" },
] as const;

export const LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU = {
  category: "tax_accounting.standalone_services",
  key: "NPWP Personal + Coretax Activation (without KITAS)",
} as const;

type TaxSkuId = (typeof LIVE_TAX_FR_RU_SKUS)[number]["id"];

interface LocalizedTaxFrRuCopy {
  locale: TaxFrRuLocale;
  ogLocale: string;
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  h1: string;
  directAnswer: string;
  homeLabel: string;
  homeHref: string;
  crumbLabel: string;
  pricesHeading: string;
  pricesNote: string;
  skuLabels: Record<TaxSkuId, { label: string; sub: string }>;
  ctaLabel: string;
  englishLinkLabel: string;
  stepsHeading: string;
  steps: ReadonlyArray<{ title: string; detail: string }>;
  tableHeading: string;
  tableCols: readonly [string, string, string, string];
  tableRows: ReadonlyArray<readonly [string, string, string, string]>;
  mistakesHeading: string;
  mistakes: readonly string[];
  leadsHeading: string;
  leadsNote: string;
  faqHeading: string;
  faqs: ReadonlyArray<{ q: string; a: string }>;
  guidesHeading: string;
  guides: ReadonlyArray<{ href: string; label: string }>;
}

const COPY: Record<TaxFrRuLocale, LocalizedTaxFrRuCopy> = {
  fr: {
    locale: "fr",
    ogLocale: "fr_FR",
    metaTitle: "Impôts Expatrié Bali & PT PMA CoreTax | Bali Zero",
    metaDescription:
      "Fiscalité en Indonésie pour expatriés français et PT PMA à Bali : règle des 183 jours PER-23/PJ/2025, NPWP CoreTax, SPT, LKPM et convention DTA.",
    eyebrow: "Bali Zero · Desk Fiscal Indonésie & Convention DTA (Français)",
    h1: "Impôts à Bali pour Expatriés Français et Sociétés PT PMA",
    directAnswer:
      "L'équipe fiscale de Bali Zero gère côté indonésien l'immatriculation NPWP à 16 chiffres et l'activation DJP CoreTax, les déclarations mensuelles de retenues à la source et de TVA (PPN), les déclarations annuelles SPT personnelles (3 mois après la fin de l'année fiscale — 31 mars en année civile) et sociétés PT PMA (4 mois après la clôture de l'exercice — 30 avril en année civile, PER-3/PJ/2026 art. 4), les rapports trimestriels LKPM et les justificatifs de convention fiscale France–Indonésie (Form DGT / SKD SPDN ou SKD WPDN sous PMK 112/2025), en coordination avec votre conseil fiscal en France.",
    homeLabel: "Accueil Français",
    homeHref: "/fr",
    crumbLabel: "Fiscalité & CoreTax Bali",
    pricesHeading: "Tarifs Fiscaux Publics (Catalogue Live Bali Zero)",
    pricesNote:
      "Tarifs issus du catalogue officiel Bali Zero ; les forfaits mensuels de comptabilité PT PMA et LKPM trimestriels dépendent du volume mensuel de transactions.",
    skuLabels: {
      npwp: {
        label: "NPWP Personnel + CoreTax (avec KITAS)",
        sub: "Création du numéro fiscal indonésien à 16 chiffres et accès DJP pour titulaires KITAS",
      },
      coretaxCo: {
        label: "Activation CoreTax Société (PT PMA)",
        sub: "Paramétrage du rôle PIC du directeur et certificat électronique sur coretaxdjp.pajak.go.id",
      },
      meeting: {
        label: "Consultation Fiscale Dédiée (Tax Meeting)",
        sub: "Analyse SPDN/SPLN, convention France–Indonésie et obligations PT PMA",
      },
      annualCompany: {
        label: "SPT Annuelle Société PT PMA (Stand-alone)",
        sub: "Déclaration annuelle PPh Badan sur CoreTax (hors SPT personnelle du directeur)",
      },
    },
    ctaLabel: "Réserver une Consultation Fiscale sur WhatsApp →",
    englishLinkLabel: "Catalogue fiscal complet en anglais (/services/tax)",
    stepsHeading: "Gestion Fiscale en Indonésie en 4 Étapes",
    steps: [
      {
        title: "1. Audit de résidence fiscale (PER-23/PJ/2025) et CoreTax",
        detail:
          "Nous vérifions votre statut SPDN vs SPLN (>183 jours sur 12 mois glissants, domicile ou intention de résider), les critères de départage de la convention France–Indonésie et activons NPWP et PIC sur coretaxdjp.pajak.go.id.",
      },
      {
        title: "2. Retenues mensuelles et TVA (PPN)",
        detail:
          "Chaque mois nous classifions salaires (PPh 21), prestations/loyers/flux étrangers (PPh 23, 4(2), 26) et TVA (PPN si assujetti PKP) avec émission des codes de paiement officiels DJP.",
      },
      {
        title: "3. Dépôt CoreTax et rapports trimestriels LKPM",
        detail:
          "Transmission des déclarations mensuelles selon le calendrier officiel DJP (y compris déclarations à néant) et dépôt des rapports d'investissement LKPM sur oss.go.id.",
      },
      {
        title: "4. Déclarations annuelles SPT et dossier pour votre fiscaliste",
        detail:
          "Préparation de la SPT Personnelle (3 mois après la fin de l'année fiscale ; 31 mars en année civile) et de la SPT Société (4 mois après la clôture ; 30 avril en année civile) avec pièces justificatives exploitables par votre cabinet français.",
      },
    ],
    tableHeading: "Obligations Fiscales en Indonésie : Expatrié vs PT PMA",
    tableCols: ["Profil Fiscal", "Critère / Déclencheur", "Déclarations Principales", "Échéance Annuelle"],
    tableRows: [
      [
        "Résident Fiscal (SPDN)",
        "> 183 jours sur 12 mois, domicile ou intention de résider (PER-23/PJ/2025 ; règles DTA applicables)",
        "NPWP 16 chiffres + SPT Annuelle OP (revenus mondiaux & patrimoine) + SKD SPDN / SKD WPDN si requis",
        "3 mois après fin d'année fiscale (31 mars en année civile · coretaxdjp.pajak.go.id)",
      ],
      [
        "Non-Résident (SPLN)",
        "Ne remplit pas les critères SPDN ; revenus de source indonésienne",
        "Retenue à la source PPh 26 (taux réduit DTA uniquement sur Form DGT valide ex PMK 112/2025)",
        "Prélevée à la source",
      ],
      [
        "Société PT PMA",
        "Résidente fiscale en Indonésie dès l'immatriculation",
        "Retenues mensuelles PPh 21/23/4(2)/25/26, PPN (si PKP), SPT Annuelle Badan, LKPM trimestriel, BPJS",
        "4 mois après clôture d'exercice (30 avril en année civile · CoreTax + OSS)",
      ],
    ],
    mistakesHeading: "Erreurs Fiscales Courantes des Expatriés et Investisseurs",
    mistakes: [
      "Croire qu'un KITAS Remote Worker (E33G) ou Second Home dispense automatiquement du statut SPDN au-delà de 183 jours.",
      "Oublier les déclarations mensuelles ou annuelles à néant d'une PT PMA nouvelle, générant des pénalités DJP automatiques.",
      "Ne pas activer le rôle PIC du directeur étranger dans CoreTax, bloquant l'émission d'e-Faktur et le dépôt des SPT.",
      "Présumer qu'une PT PMA nouvelle est éligible au taux forfaitaire UMKM de 0,5 % (restreint par PP 20/2026 et les critères applicables aux sociétés).",
    ],
    leadsHeading: "Responsables du Desk Fiscal Bali Zero",
    leadsNote:
      "Vérifié en janvier 2027 · Sources officielles : DJP CoreTax (pajak.go.id), PER-23/PJ/2025, PER-3/PJ/2026 (délais SPT), PMK 112/2025 (Form DGT / SKD SPDN & SKD WPDN), PMK 131/2024 (PPN), PP 20/2026. Pour les obligations domestiques en France, nous coordonnons les justificatifs indonésiens avec votre conseil français.",
    faqHeading: "Questions Fréquentes sur les Impôts et CoreTax à Bali",
    faqs: [
      {
        q: "Quelles sont les dates limites des déclarations annuelles (SPT) en Indonésie ?",
        a: "Selon les art. 3–4 du PER-3/PJ/2026, la déclaration annuelle personnelle (SPT Tahunan OP) doit être déposée dans les 3 mois suivant la fin de l'année fiscale ou de la fraction d'année (Bagian Tahun Pajak — 31 mars en année civile), et celle des sociétés (SPT Tahunan Badan) dans les 4 mois suivant la clôture de l'exercice ou de la fraction d'année (30 avril en année civile). Une prolongation électronique jusqu'à 2 mois peut être demandée sur CoreTax avant l'échéance (art. 5–6). Les échéances mensuelles suivent le calendrier DJP par impôt.",
      },
      {
        q: "Détenir un KITAS rend-il automatiquement résident fiscal indonésien ?",
        a: "Non. La résidence fiscale (SPDN) découle de plus de 183 jours sur 12 mois glissants, d'un domicile ou d'une intention de résider en Indonésie (PER-23/PJ/2025), sous réserve des critères de départage de la convention fiscale bilatérale applicable.",
      },
      {
        q: "Comment appliquer la convention fiscale France–Indonésie ?",
        a: "Côté indonésien, l'application d'un taux réduit conventionnel exige la documentation PMK 112/2025 : Form DGT valide pour un non-résident (WPLN) ou certificat de résidence SKD SPDN / SKD WPDN émis sur CoreTax pour un résident fiscal indonésien.",
      },
      {
        q: "Quelle est la différence entre PPh 21, PPh 23 et PPh 26 ?",
        a: "PPh 21 porte sur les salaires et rémunérations du personnel, PPh 23 sur les prestations domestiques et redevances, et PPh 26 sur les paiements vers des bénéficiaires non-résidents (sauf réduction conventionnelle DTA).",
      },
    ],
    guidesHeading: "Guides Fiscaux et Outils CoreTax",
    guides: [
      { href: "/taxes/183-day-calculator", label: "Calculateur de Résidence Fiscale 183 Jours en Indonésie (PER-23/PJ/2025)" },
      { href: "/fr/taxes/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now", label: "Règles Fiscales en Indonésie 2026 pour Expatriés et Investisseurs" },
      { href: "/fr/taxes/worldwide-personal-tax-and-immigration-guide", label: "Fiscalité Personnelle Mondiale et Statut d'Immigration" },
      { href: "/fr/taxes/indonesias-vat-relief-scheme-what-the-12-increase-actually-costs-you", label: "TVA Indonésie (PPN) : Règles et Impact Réel pour les Entreprises" },
      { href: "/taxes/gap", label: "Diagnostic de Conformité Fiscale (Tax Gap Analysis)" },
    ],
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle: "Налоги на Бали и PT PMA CoreTax | Bali Zero",
    metaDescription:
      "Налоговое сопровождение иностранцев и PT PMA на Бали: правило 183 дней PER-23/PJ/2025, NPWP CoreTax, декларации SPT, LKPM и договоры СИДН.",
    eyebrow: "Bali Zero · Налоговый отдел Индонезии и CoreTax (Русский)",
    h1: "Налоги на Бали для иностранцев и компаний PT PMA",
    directAnswer:
      "Налоговая команда Bali Zero ведёт на стороне Индонезии регистрацию 16-значного NPWP и активацию DJP CoreTax, ежемесячную отчётность по удержаниям PPh и НДС (PPN), годовые декларации SPT для физлиц (в течение 3 месяцев после окончания налогового года — до 31 марта при календарном годе) и компаний PT PMA (в течение 4 месяцев после окончания финансового года — до 30 апреля при календарном годе, ст. 4 PER-3/PJ/2026), квартальные отчёты LKPM и оформление документов по соглашениям об избежании двойного налогообложения (Form DGT / SKD SPDN или SKD WPDN по PMK 112/2025).",
    homeLabel: "Главная на русском",
    homeHref: "/ru",
    crumbLabel: "Налоги и CoreTax на Бали",
    pricesHeading: "Официальные тарифы налогового отдела (каталог Bali Zero)",
    pricesNote:
      "Тарифы загружаются напрямую из актуального каталога Bali Zero; ежемесячные пакеты бухгалтерии PT PMA и квартальный LKPM рассчитываются по объёму операций.",
    skuLabels: {
      npwp: {
        label: "Личный NPWP + CoreTax (с KITAS)",
        sub: "Регистрация 16-значного налогового номера иностранца и доступ в портал DJP для владельцев KITAS",
      },
      coretaxCo: {
        label: "Активация CoreTax компании (PT PMA)",
        sub: "Настройка роли PIC директора и цифровой подписи на coretaxdjp.pajak.go.id",
      },
      meeting: {
        label: "Индивидуальная налоговая консультация (Tax Meeting)",
        sub: "Разбор статуса SPDN/SPLN, налоговых соглашений и обязательств PT PMA",
      },
      annualCompany: {
        label: "Годовая декларация PT PMA (Stand-alone SPT Badan)",
        sub: "Отдельная годовая корпоративная декларация через CoreTax (без личной SPT директора)",
      },
    },
    ctaLabel: "Записаться на налоговую консультацию в WhatsApp →",
    englishLinkLabel: "Полный налоговый каталог на английском (/services/tax)",
    stepsHeading: "Налоговое сопровождение в Индонезии в 4 шага",
    steps: [
      {
        title: "1. Аудит налогового резидентства (PER-23/PJ/2025) и CoreTax",
        detail:
          "Определяем статус SPDN или SPLN (>183 дней за скользящие 12 месяцев, постоянное проживание или намерение проживать), анализируем нормы СИДН и активируем NPWP и PIC на coretaxdjp.pajak.go.id.",
      },
      {
        title: "2. Ежемесячный расчёт удержаний и НДС (PPN)",
        detail:
          "Ежемесячно классифицируем зарплаты (PPh 21), услуги/аренду/выплаты нерезидентам (PPh 23, 4(2), 26) и НДС (PPN при статусе PKP) с выпуском официальных платёжных кодов DJP.",
      },
      {
        title: "3. Сдача отчётов CoreTax и квартальных LKPM",
        detail:
          "Подаём ежемесячные отчёты в установленные DJP сроки (включая нулевую отчётность) и сдаём инвестиционные отчёты LKPM через oss.go.id.",
      },
      {
        title: "4. Годовые декларации SPT и комплект документов",
        detail:
          "Готовим и подаём личную SPT (3 месяца после окончания налогового года; 31 марта при календарном годе) и корпоративную SPT Badan (4 месяца после окончания финансового года; 30 апреля при календарном годе) с электронными квитанциями для вашего зарубежного консультанта.",
      },
    ],
    tableHeading: "Налоговые обязательства в Индонезии: физлицо vs PT PMA",
    tableCols: ["Профиль", "Критерий / Основание", "Основные декларации", "Годовой срок"],
    tableRows: [
      [
        "Налоговый резидент (SPDN)",
        "> 183 дней за 12 месяцев, проживание или намерение проживать (PER-23/PJ/2025; с учётом СИДН)",
        "16-значный NPWP + годовая SPT OP (мировой доход и активы) + SKD SPDN / SKD WPDN при необходимости",
        "3 мес. после конца налогового года (31 марта при календарном · coretaxdjp.pajak.go.id)",
      ],
      [
        "Нерезидент (SPLN)",
        "Не подпадает под критерии SPDN; доход из источников в Индонезии",
        "Налог у источника PPh 26 (льготная ставка СИДН только при действующей Form DGT по PMK 112/2025)",
        "Удерживается при выплате",
      ],
      [
        "Компания PT PMA",
        "Налоговый резидент Индонезии с даты регистрации",
        "Ежемесячные PPh 21/23/4(2)/25/26, PPN (если PKP), годовая SPT Badan, квартальный LKPM, BPJS",
        "4 мес. после конца фин. года (30 апреля при календарном · CoreTax + OSS)",
      ],
    ],
    mistakesHeading: "Частые налоговые ошибки иностранцев и владельцев PT PMA",
    mistakes: [
      "Считать, что виза Remote Worker (E33G) или Second Home освобождает от статуса налогового резидента SPDN при пребывании свыше 183 дней.",
      "Пропускать ежемесячные или годовые нулевые отчёты новой PT PMA, накапливая автоматические штрафы DJP.",
      "Не активировать роль PIC иностранного директора в CoreTax, что блокирует выпуск e-Faktur и подачу SPT.",
      "Рассчитывать на льготный налог UMKM 0,5% для новой PT PMA (ограничено нормами PP 20/2026 и требованиями к юрлицам).",
    ],
    leadsHeading: "Ответственные специалисты налогового отдела Bali Zero",
    leadsNote:
      "Проверено в январе 2027 · Официальные источники: DJP CoreTax (pajak.go.id), PER-23/PJ/2025, PER-3/PJ/2026 (сроки SPT), PMK 112/2025 (Form DGT / SKD SPDN & SKD WPDN), PMK 131/2024 (PPN), PP 20/2026.",
    faqHeading: "Частые вопросы о налогах и CoreTax на Бали",
    faqs: [
      {
        q: "В какие сроки сдаются годовые налоговые декларации (SPT) в Индонезии?",
        a: "Согласно ст. 3–4 PER-3/PJ/2026 годовая декларация физического лица (SPT Tahunan OP) подаётся в течение 3 месяцев после окончания налогового года или неполного налогового года (Bagian Tahun Pajak — до 31 марта при календарном годе), а корпоративная декларация PT PMA (SPT Tahunan Badan) — в течение 4 месяцев после окончания финансового года или его части (до 30 апреля при календарном годе). До истечения срока доступно электронное продление через CoreTax до 2 месяцев (ст. 5–6). Ежемесячные сроки устанавливаются календарём DJP по каждому виду налога.",
      },
      {
        q: "Делает ли наличие КИТАС иностранца автоматически налоговым резидентом?",
        a: "Нет. Статус налогового резидента (SPDN) возникает при нахождении в Индонезии более 183 дней за скользящий 12-месячный период, наличии места жительства либо намерения проживать (PER-23/PJ/2025), с учётом правил tie-breaker применимого соглашения об избежании двойного налогообложения.",
      },
      {
        q: "Как применить соглашение об избежании двойного налогообложения (DTA / СИДН)?",
        a: "На стороне Индонезии льготные ставки соглашения требуют документации по PMK 112/2025: действующей Form DGT для нерезидента (WPLN) либо сертификата резидентства SKD SPDN / SKD WPDN через CoreTax для налогового резидента Индонезии.",
      },
      {
        q: "В чём разница между PPh 21, PPh 23 и PPh 26?",
        a: "PPh 21 — налог на зарплаты и вознаграждения сотрудников, PPh 23 — удержание по внутренним услугам и роялти, а PPh 26 — налог у источника при выплатах нерезидентам (если не применяется льготная ставка по DTA).",
      },
    ],
    guidesHeading: "Налоговые руководства и инструменты CoreTax",
    guides: [
      { href: "/taxes/183-day-calculator", label: "Калькулятор налогового резидентства 183 дней в Индонезии (PER-23/PJ/2025)" },
      { href: "/ru/taxes/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now", label: "Налоговые правила Индонезии 2026 для иностранцев и инвесторов" },
      { href: "/ru/taxes/worldwide-personal-tax-and-immigration-guide", label: "Глобальное налогообложение физлиц и иммиграционный статус" },
      { href: "/ru/taxes/indonesias-vat-relief-scheme-what-the-12-increase-actually-costs-you", label: "НДС (PPN) в Индонезии: правила и фактическая нагрузка на бизнес" },
      { href: "/taxes/gap", label: "Проверка налогового статуса (Tax Gap Analysis)" },
    ],
  },
};

export function buildLocalizedTaxFrRuMetadata(locale: TaxFrRuLocale): Metadata {
  const c = COPY[locale];
  const url = TAX_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...TAX_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website",
      siteName: "Bali Zero",
      locale: c.ogLocale,
      title: c.metaTitle,
      description: c.metaDescription,
      url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      creator: "@balizero",
      title: c.metaTitle,
      description: c.metaDescription,
    },
  };
}

export function LocalizedTaxFrRuPage({ locale }: { locale: TaxFrRuLocale }) {
  const c = COPY[locale];
  const pageUrl = TAX_SERVICE_ALTERNATES[locale];
  const withoutKitasPrice = getExactSnapshotPrice(
    LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU.category,
    LIVE_TAX_FR_RU_NPWP_WITHOUT_KITAS_SKU.key,
  );
  const livePrices = LIVE_TAX_FR_RU_SKUS.map((sku) => {
    const base = c.skuLabels[sku.id];
    const sub =
      sku.id === "npwp" && withoutKitasPrice
        ? locale === "fr"
          ? `${base.sub} (sans KITAS : ${withoutKitasPrice} au catalogue)`
          : `${base.sub} (без KITAS: ${withoutKitasPrice} по каталогу)`
        : base.sub;
    return {
      id: sku.id,
      price: getExactSnapshotPrice(sku.category, sku.key),
      label: base.label,
      sub,
    };
  }).filter((row): row is { id: TaxSkuId; price: string; label: string; sub: string } => Boolean(row.price));

  const waHref = buildWhatsAppLink(
    "tax",
    locale === "fr"
      ? "Bonjour Bali Zero ! Je souhaite une consultation fiscale pour expatrié ou PT PMA à Bali."
      : "Здравствуйте, Bali Zero! Нужна налоговая консультация для иностранца или PT PMA на Бали.",
  );

  const serviceJsonLd = {
    "@context": "https://schema.org",
    "@type": "Service",
    name: c.h1,
    description: c.metaDescription,
    url: pageUrl,
    inLanguage: locale,
    areaServed: [
      { "@type": "AdministrativeArea", name: "Bali" },
      { "@type": "Country", name: "Indonesia" },
    ],
    provider: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: ORIGIN },
  };
  const faqJsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: c.faqs.map((f) => ({
      "@type": "Question",
      name: f.q,
      acceptedAnswer: { "@type": "Answer", text: f.a },
    })),
  };

  return (
    <article lang={locale} className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale={locale} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(serviceJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: c.homeLabel, url: `${ORIGIN}${c.homeHref}` }, { name: c.crumbLabel, url: pageUrl }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">{c.eyebrow}</p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">{c.h1}</h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">{c.directAnswer}</p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <a href={waHref} target="_blank" rel="noopener noreferrer" className="rounded-xl bg-[#1a1a1a] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90">{c.ctaLabel}</a>
          <Link href="/services/tax" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {livePrices.length > 0 && (
        <section aria-labelledby="tax-prices-heading" className="space-y-3">
          <h2 id="tax-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {livePrices.map((item) => (
              <div key={item.id} className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{item.label}</p>
                <p className="mt-1 text-2xl font-extrabold">{item.price}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{item.sub}</p>
              </div>
            ))}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">{c.pricesNote}</p>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">{c.stepsHeading}</h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (
            <li key={s.title} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">{s.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">{c.tableHeading}</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                {c.tableCols.map((col) => (<th key={col} scope="col" className="px-4 py-3 font-semibold">{col}</th>))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {c.tableRows.map((r) => (
                <tr key={r[0]}>
                  <th scope="row" className="px-4 py-3 font-semibold">{r[0]}</th>
                  <td className="px-4 py-3">{r[1]}</td>
                  <td className="px-4 py-3">{r[2]}</td>
                  <td className="px-4 py-3">{r[3]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">{c.mistakesHeading}</h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">{c.mistakes.map((m) => (<li key={m}>{m}</li>))}</ul>
      </section>

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p>
          <Link href="/team" className="font-semibold underline underline-offset-4">
            {locale === "fr" ? "Pôle Fiscal & CoreTax Bali Zero" : "Налоговый и бухгалтерский отдел Bali Zero"}
          </Link>{" "}
          ({locale === "fr" ? "Fiscalité & Comptabilité · Kerobokan, Bali" : "Налоги и бухгалтерия · Керобокан, Бали"})
        </p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>

      <nav aria-label={c.guidesHeading} className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">
          {c.guides.map((g) => (<li key={g.href}><Link href={g.href} className="underline underline-offset-4">{g.label}</Link></li>))}
        </ul>
      </nav>
    </article>
  );
}
