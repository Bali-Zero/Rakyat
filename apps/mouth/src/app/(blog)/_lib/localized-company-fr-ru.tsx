import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getKbliCtaPrices } from "@/lib/bali-zero-prices";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { COMPANY_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type CompanyFrRuLocale = "fr" | "ru";

const ORIGIN = "https://balizero.com";

export const COMPANY_FR_RU_ALTERNATES = COMPANY_SERVICE_ALTERNATES;

interface LocalizedCompanyFrRuCopy {
  locale: CompanyFrRuLocale;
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
  ptPmaLabel: string;
  ptPmaSub: string;
  voLabel: string;
  voSub: string;
  ctaLabel: string;
  waMessage: string;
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

const COPY: Record<CompanyFrRuLocale, LocalizedCompanyFrRuCopy> = {
  fr: {
    locale: "fr",
    ogLocale: "fr_FR",
    metaTitle: "Créer une Société PT PMA à Bali | KBLI & OSS | Bali Zero",
    metaDescription:
      "Créez votre PT PMA à Bali avec une équipe agréée : vérification KBLI 2025, capital BKPM 7/2026, acte notarié, AHU, NPWP CoreTax et NIB OSS RBA.",
    eyebrow: "Bali Zero · Création de Société PT PMA (Français)",
    h1: "Créer une Société PT PMA à Bali et en Indonésie",
    directAnswer:
      "Créer une société à capitaux étrangers (PT PMA) à Bali requiert au moins deux actionnaires, un directeur et un commissaire, des codes KBLI 2025 vérifiés face aux restrictions nationales et provinciales de Bali, un acte notarié (Akta Pendirian), l'agrément du Ministère indonésien du Droit (Kementerian Hukum / AHU), un NPWP sur CoreTax et la licence OSS RBA (NIB et certificats PP 28/2025).",
    homeLabel: "Accueil Français",
    homeHref: "/fr",
    crumbLabel: "Créer une PT PMA à Bali",
    pricesHeading: "Tarifs Officiels de Constitution (Catalogue Bali Zero)",
    ptPmaLabel: "Constitution PT PMA Complète",
    ptPmaSub: "Acte notarié, décret AHU, NPWP société, NIB OSS RBA et paramétrage KBLI 2025",
    voLabel: "Domiciliation / Bureau Virtuel (Bali)",
    voSub: "Adresse commerciale pour la correspondance ; pour une PT PMA à Bali, son acceptation n'est pas tranchée et doit être vérifiée avec l'OSS et le DPMPTSP",
    ctaLabel: "Demander un Devis PT PMA sur WhatsApp →",
    waMessage: "Bonjour Bali Zero ! Je souhaite des informations pour créer une société PT PMA à Bali.",
    englishLinkLabel: "Guide complet en anglais (/services/company)",
    stepsHeading: "Procédure de Création en 5 Étapes",
    steps: [
      { title: "1. Audit KBLI 2025 et zonage Bali", detail: "Nous vérifions chaque code KBLI 2025 (BPS 7/2025) sur 3 niveaux : plafond étranger national (Perpres 10/2021 & 49/2021), restrictions sectorielles OSS applicables aux PT PMA à Bali et conformité foncière (KKPR / zonage RDTR)." },
      { title: "2. Réservation du nom, Acte Notarié & SK AHU", detail: "Notre notaire enregistré rédige l'Akta Pendirian (possible par procuration apostillée à distance) et obtient le décret du Ministère indonésien du Droit (Kementerian Hukum / AHU)." },
      { title: "3. NPWP société et activation DJP CoreTax", detail: "Enregistrement fiscal de la société et activation du compte PIC du directeur sur CoreTax pour facturer et déclarer légalement." },
      { title: "4. Licences OSS RBA (NIB & permis PP 28/2025)", detail: "Émission du NIB à 13 chiffres sur oss.go.id et traitement des Sertifikat Standar, KKPR ou licences sectorielles selon le niveau de risque." },
      { title: "5. Compte bancaire, permis opérationnels & LKPM", detail: "Accompagnement ouverture compte bancaire pro, permis opérationnels (SLHS, PBG/SLF), affiliation BPJS et déclarations trimestrielles LKPM." },
    ],
    tableHeading: "Comparer les Structures Juridiques pour Investisseurs Étrangers",
    tableCols: ["Structure", "Détention Étrangère", "Capital / Investissement", "Facturation & Investor KITAS"],
    tableRows: [
      ["PT PMA (Société Étrangère)", "Jusqu'à 100 % (selon KBLI 2025 et règles Bali)", "Règle générale : plan >10 Mds IDR par KBLI 5 chiffres/site (hors terrain/bâtiment sauf exceptions art. 26 Perka BKPM 7/2026) ; capital libéré min. 2,5 Mds IDR", "Facturation commerciale complète ; résidence Investor KITAS E28A (participation qualifiée 10 Mds IDR ; distinct de l'autorisation de travail opérationnel)"],
      ["PT PMDN (Société Locale)", "0 % directe (100 % citoyens indonésiens)", "Flexible selon taille d'entreprise", "Facturation locale ; NE sponsorise PAS l'Investor KITAS (prête-nom nul ex art. 33 UU 25/2007)"],
      ["KPPA (Bureau de Représentation)", "100 % société mère étrangère", "Aucun capital libéré en Indonésie", "Aucune facturation locale ; prospection et liaison uniquement"],
    ],
    mistakesHeading: "Erreurs Courantes à Éviter à Bali",
    mistakes: [
      "Signer un bail commercial avant de vérifier si le code KBLI 2025 est fermé aux PT PMA au niveau national (UMKM) ou restreint sur OSS à Bali.",
      "Penser que le seul NIB suffit pour les activités à risque Moyen-Élevé ou Élevé sous PP 28/2025 (Sertifikat Standar vérifié, SLHS ou PBG/SLF requis).",
      "Recourir à un prête-nom indonésien (nominee) : expressément nul en vertu de l'article 33 de la Loi sur l'Investissement 25/2007.",
      "Oublier la déclaration trimestrielle LKPM sur oss.go.id même avant le premier chiffre d'affaires.",
    ],
    leadsHeading: "Responsables du Pôle Corporate Bali Zero",
    leadsNote: "Vérifié janvier 2027 · Sources officielles : oss.go.id (PP 28/2025), Perka BKPM 7/2026 art. 26 (modifiant BKPM 5/2025), bps.go.id (BPS 7/2025).",
    faqHeading: "Questions Fréquentes sur la Création de PT PMA à Bali",
    faqs: [
      { q: "Quel est le capital minimum libéré et le plan d'investissement pour une PT PMA ?", a: "Selon le Règlement BKPM 5/2025 modifié par Perka BKPM 7/2026 art. 26, le capital libéré minimum (Modal Disetor) est généralement de 2,5 milliards IDR (bloqué au moins 12 mois sur le compte bancaire de la société selon l'art. 27(1), sauf acquisition d'actifs, construction ou équipements), et le plan d'investissement dépasse 10 milliards IDR par code KBLI à 5 chiffres et par site (hors terrain/bâtiment, sous réserve des exceptions sectorielles de l'art. 26)." },
      { q: "Un investisseur français peut-il créer une PT PMA à distance sans venir à Bali ?", a: "Oui, la constitution peut être signée par procuration (Power of Attorney) légalisée/apostillée avec passeports et justificatifs des actionnaires, avant l'ouverture du compte bancaire et le dépôt d'un éventuel Investor KITAS E28A." },
      { q: "Peut-on détenir un bien immobilier commercial ou un bail à travers une PT PMA ?", a: "Oui, une PT PMA peut détenir un titre HGB (Hak Guna Bangunan) ou un bail commercial (Hak Sewa) cohérent avec ses codes KBLI 2025 et le zonage KKPR/RDTR du terrain." },
      { q: "La PT PMA donne-t-elle accès à l'Investor KITAS (E28A) de 2 ans ?", a: "Oui, pour le droit de séjour investisseur de chaque actionnaire étranger détenant au moins 10 milliards IDR de participation qualifiée dans la PT PMA sponsor, sous réserve des obligations OSS, CoreTax et LKPM. La résidence investisseur E28A reste distincte de l'autorisation de travail opérationnel, encadrée par la Loi n° 27/2026 (RPTKA)." },
    ],
    guidesHeading: "Guides et Outils KBLI Complémentaires",
    guides: [
      { href: "/fr/kbli", label: "Guide KBLI 2025 en Français (1 559 codes + posture Bali)" },
      { href: "/kbli/2020-to-2025", label: "Table de correspondance KBLI 2020 → 2025 (55193 → 55203)" },
      { href: "/business/pt-pma-cost-calculator", label: "Calculateur de Coût & Capital PT PMA (Perka BKPM 7/2026)" },
      { href: "/fr/business/foreign-company-incorporation-steps", label: "Étapes de Création d'une PT PMA en Indonésie (Akta, AHU, NIB)" },
      { href: "/fr/business/pt-pma-capital-requirements", label: "Exigences de Capital PT PMA & Plan d'Investissement (BKPM 7/2026)" },
      { href: "/fr/services/visa", label: "Service Visa & Investor KITAS E28A" },
      { href: "/fr/services/tax", label: "Fiscalité PT PMA, CoreTax et LKPM" },
    ],
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle: "Открыть Компанию PT PMA на Бали | KBLI и OSS | Bali Zero",
    metaDescription:
      "Регистрация PT PMA на Бали с лицензированной командой: проверка KBLI 2025, капитал BKPM 7/2026, нотариальный акт, AHU, NPWP CoreTax и NIB OSS.",
    eyebrow: "Bali Zero · Регистрация компании PT PMA (Русский)",
    h1: "Открыть компанию PT PMA на Бали и в Индонезии",
    directAnswer:
      "Для регистрации компании с иностранным капиталом (PT PMA) на Бали требуются минимум два учредителя, директор и комиссар, проверенные коды KBLI 2025 с учётом национальных и провинциальных ограничений Бали, нотариальный устав (Akta Pendirian), одобрение Министерства права Индонезии (Kementerian Hukum / AHU), корпоративный NPWP в CoreTax и лицензия OSS RBA (NIB и сертификаты PP 28/2025).",
    homeLabel: "Главная (RU)",
    homeHref: "/ru",
    crumbLabel: "Регистрация PT PMA на Бали",
    pricesHeading: "Официальные тарифы регистрации (каталог Bali Zero)",
    ptPmaLabel: "Регистрация PT PMA под ключ",
    ptPmaSub: "Нотариальный акт, декрет AHU, корпоративный NPWP, NIB OSS RBA и настройка KBLI 2025",
    voLabel: "Виртуальный офис (юридический адрес на Бали)",
    voSub: "Коммерческий адрес для корреспонденции; для юридического адреса PT PMA на Бали принятие такого адреса не урегулировано и проверяется в OSS и DPMPTSP",
    ctaLabel: "Получить расчёт PT PMA в WhatsApp →",
    waMessage: "Здравствуйте, Bali Zero! Хочу проконсультироваться по открытию компании PT PMA на Бали.",
    englishLinkLabel: "Полная версия на английском (/services/company)",
    stepsHeading: "5 этапов открытия компании PT PMA",
    steps: [
      { title: "1. Проверка кодов KBLI 2025 и зонирования Бали", detail: "Проверяем каждый 5-значный код KBLI 2025 (BPS 7/2025) на 3 уровнях: федеральные квоты (Perpres 10/2021 и 49/2021), провинциальные отраслевые ограничения OSS для PT PMA на Бали и зонирование участка (KKPR / RDTR)." },
      { title: "2. Резервирование названия, устав у нотариуса и SK AHU", detail: "Аккредитованный нотариус оформляет Akta Pendirian и получает утверждение Министерства права Индонезии (SK Kementerian Hukum / AHU)." },
      { title: "3. Корпоративный NPWP и активация DJP CoreTax", detail: "Оформляем налоговый номер компании и настраиваем профиль директора (PIC) в системе DJP CoreTax для легальной отчётности." },
      { title: "4. Лицензирование OSS RBA (NIB и разрешения PP 28/2025)", detail: "Выпускаем 13-значный NIB через oss.go.id и сопровождаем получение Sertifikat Standar, KKPR или отраслевых лицензий по классу риска." },
      { title: "5. Банковский счёт, операционные лицензии и отчёты LKPM", detail: "Помощь с открытием корпоративного счёта, санитарными разрешениями (SLHS, PBG/SLF), регистрацией BPJS и квартальными отчётами LKPM." },
    ],
    tableHeading: "Сравнение форм ведения бизнеса для иностранцев",
    tableCols: ["Форма", "Иностранное владение", "Капитал / Инвестиции", "Выручка и Investor KITAS"],
    tableRows: [
      ["PT PMA (ООО с иностр. капиталом)", "До 100% (по KBLI 2025 и правилам Бали)", "Общее правило: план >10 млрд IDR на код KBLI/локацию (без земли и зданий, с отраслевыми исключениями ст. 26 Perka BKPM 7/2026); оплаченный капитал от 2,5 млрд IDR", "Полноценная коммерческая деятельность; ВНЖ Investor KITAS E28A (доля от 10 млрд IDR; отдельно от разрешения на операционную работу)"],
      ["PT PMDN (местная компания)", "0% прямое (100% граждане Индонезии)", "Гибкий по масштабу бизнеса", "Местная выручка; НЕ даёт Investor KITAS (номинальные соглашения ничтожны по ст. 33 Закона 25/2007)"],
      ["KPPA (Представительство)", "100% материнская компания", "Оплаченный капитал в Индонезии не требуется", "Без права коммерческой выручки; только маркетинг и координация"],
    ],
    mistakesHeading: "Частые ошибки при запуске бизнеса на Бали",
    mistakes: [
      "Подписывать аренду виллы или офиса до проверки, не закрыт ли код KBLI 2025 для PT PMA на федеральном уровне (UMKM) или ограничен в OSS на Бали.",
      "Считать, что одного NIB достаточно для деятельности со средним или высоким риском по PP 28/2025 (требуются Sertifikat Standar, SLHS или PBG/SLF).",
      "Использовать индонезийского номинала (nominee) для обхода требований PT PMA — такие соглашения ничтожны по ст. 33 Закона об инвестициях 25/2007.",
      "Пропускать обязательные ежеквартальные отчёты LKPM в OSS даже на преоперационной стадии без выручки.",
    ],
    leadsHeading: "Ответственные руководители корпоративного отдела Bali Zero",
    leadsNote: "Проверено в январе 2027 · Официальные источники: oss.go.id (PP 28/2025), Perka BKPM 7/2026 ст. 26 (изм. BKPM 5/2025), bps.go.id (BPS 7/2025).",
    faqHeading: "Частые вопросы об открытии PT PMA на Бали",
    faqs: [
      { q: "Каковы требования к оплаченному капиталу и инвестплану PT PMA?", a: "По Регламенту BKPM 5/2025 в редакции Perka BKPM 7/2026 ст. 26 минимальный оплаченный капитал (Modal Disetor) составляет 2,5 млрд IDR (заблокирован на банковском счёте компании минимум на 12 месяцев по ст. 27(1), за исключением приобретения основных средств, строительства или оборудования — это собственный капитал компании на её счёте в рамках указанных ограничений, а не плата агентству), а общий инвестиционный план превышает 10 млрд IDR на каждый 5-значный код KBLI на локацию (без учёта земли и здания, с предусмотренными ст. 26 отраслевыми исключениями)." },
      { q: "Можно ли владеть 100% PT PMA без местного партнёра?", a: "Да, в отраслях, открытых на 100% по Позитивному списку инвестиций (Perpres 10/2021 и 49/2021) и не подпадающих под ограничения OSS Бали. Требуются минимум два акционера (физических или юридических лица) и предварительная проверка KBLI 2025." },
      { q: "Даёт ли PT PMA право оформить инвесторский KITAS (E28A)?", a: "Да, иностранный акционер с квалифицированной долей от 10 млрд IDR в PT PMA может оформить 2-летний ВНЖ Investor KITAS E28A при соблюдении отчётности OSS, CoreTax и LKPM. Иммиграционный статус инвестора E28A отделён от разрешения на операционную работу, которое регулируется Законом № 27/2026 (RPTKA)." },
      { q: "Какие отчёты обязательны для новой PT PMA до начала выручки?", a: "Даже без коммерческой выручки PT PMA обязана сдавать квартальные инвестиционные отчёты LKPM на oss.go.id и налоговые декларации через DJP CoreTax." },
    ],
    guidesHeading: "Полезные руководства и инструменты KBLI",
    guides: [
      { href: "/ru/kbli", label: "Справочник KBLI 2025 на русском (1 559 кодов + правила Бали)" },
      { href: "/kbli/2020-to-2025", label: "Таблица перехода KBLI 2020 → 2025 (55193 → 55203)" },
      { href: "/business/pt-pma-cost-calculator", label: "Калькулятор стоимости и капитала PT PMA (Perka BKPM 7/2026)" },
      { href: "/ru/business/foreign-company-incorporation-steps", label: "Пошаговая регистрация PT PMA в Индонезии (Akta, AHU, NIB)" },
      { href: "/ru/business/pt-pma-capital-requirements", label: "Требования к капиталу и инвестплану PT PMA (BKPM 7/2026)" },
      { href: "/ru/services/visa", label: "Оформление виз и Investor KITAS E28A" },
      { href: "/ru/services/tax", label: "Налоговое сопровождение PT PMA, CoreTax и LKPM" },
    ],
  },
};

export function buildCompanyFrRuMetadata(locale: CompanyFrRuLocale): Metadata {
  const c = COPY[locale];
  const url = COMPANY_FR_RU_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...COMPANY_FR_RU_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedCompanyFrRuPage({ locale }: { locale: CompanyFrRuLocale }) {
  const c = COPY[locale];
  const pageUrl = COMPANY_FR_RU_ALTERNATES[locale];
  const prices = getKbliCtaPrices();
  const waHref = buildWhatsAppLink("kbli", c.waMessage);

  const serviceJsonLd = {
    "@context": "https://schema.org", "@type": "Service", name: c.h1, description: c.metaDescription, url: pageUrl, inLanguage: locale,
    areaServed: [{ "@type": "AdministrativeArea", name: "Bali" }, { "@type": "Country", name: "Indonesia" }],
    provider: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: ORIGIN },
  };
  const faqJsonLd = {
    "@context": "https://schema.org", "@type": "FAQPage",
    mainEntity: c.faqs.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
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
          <Link href="/services/company" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {(prices.ptPma || prices.virtualOffice) && (
        <section aria-labelledby="prices-heading" className="space-y-3">
          <h2 id="prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {prices.ptPma && (
              <div className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.ptPmaLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{prices.ptPma}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.ptPmaSub}</p>
              </div>
            )}
            {prices.virtualOffice && (
              <div className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.voLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{prices.virtualOffice}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.voSub}</p>
              </div>
            )}
          </div>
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
              {c.tableRows.map((row) => (
                <tr key={row[0]}>
                  <th scope="row" className="px-4 py-3 font-semibold">{row[0]}</th>
                  <td className="px-4 py-3">{row[1]}</td>
                  <td className="px-4 py-3">{row[2]}</td>
                  <td className="px-4 py-3">{row[3]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">{c.mistakesHeading}</h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">
          {c.mistakes.map((m) => (<li key={m}>{m}</li>))}
        </ul>
      </section>

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{locale === "fr" ? "Pôle Corporate & PT PMA Bali Zero" : "Корпоративный отдел PT PMA Bali Zero"}</Link> ({locale === "fr" ? "Direction & Conformité Corporate · Kerobokan, Bali" : "Управление и корпоративный комплаенс · Керобокан, Бали"})</p>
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
