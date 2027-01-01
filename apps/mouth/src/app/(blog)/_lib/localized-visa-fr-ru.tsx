import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { VISA_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type VisaFrRuLocale = "fr" | "ru";

const ORIGIN = "https://balizero.com";

export const VISA_FR_RU_ALTERNATES = VISA_SERVICE_ALTERNATES;

export const LIVE_VISA_FR_RU_SKUS = [
  { id: "c1", category: "single_entry_visas", key: "C1 Tourism" },
  { id: "d1", category: "multiple_entry_visas", key: "D1 Tourism (1 Year)" },
  { id: "e33g", category: "kitas_permits", key: "E33G Remote Worker (Offshore)" },
  { id: "e28a", category: "kitas_permits", key: "Investor KITAS 2 Years (Offshore)" },
  { id: "e23", category: "kitas_permits", key: "Working KITAS (Offshore)" },
  { id: "e33", category: "kitas_permits", key: "E33 Second Home (5 Years)" },
] as const;

type VisaSkuId = (typeof LIVE_VISA_FR_RU_SKUS)[number]["id"];

interface LocalizedVisaFrRuCopy {
  locale: VisaFrRuLocale;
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
  skuLabels: Record<VisaSkuId, { label: string; sub: string }>;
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

const COPY: Record<VisaFrRuLocale, LocalizedVisaFrRuCopy> = {
  fr: {
    locale: "fr",
    ogLocale: "fr_FR",
    metaTitle: "Visa Bali & KITAS Indonésie | Agence Agréée | Bali Zero",
    metaDescription:
      "Visas Indonésie et KITAS à Bali par une équipe agréée : C1, D1/D2, Remote Worker E33G, Investor E28A, Working E23, Second Home E33 et KITAP.",
    eyebrow: "Bali Zero · Visas & Immigration Indonésie (Français)",
    h1: "Visa Bali et KITAS en Indonésie : Agence d'Immigration Agréée",
    directAnswer:
      "Depuis notre bureau de Kerobokan, Bali Zero gère vos visas de séjour en Indonésie (séries C et D) et permis de résidence KITAS (E33G Remote Worker, E28A Investisseur, E23 Travail, E33 Second Home, E33E/E33F Retraite, E31 Famille), prolongations et KITAP. Chaque dossier est vérifié selon les règles en vigueur de la Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) avant dépôt.",
    homeLabel: "Accueil Français",
    homeHref: "/fr",
    crumbLabel: "Visa Bali & KITAS",
    pricesHeading: "Tarifs Officiels Visas et KITAS (Catalogue Live Bali Zero)",
    pricesNote: "Tarifs lus en direct depuis le catalogue officiel Bali Zero ; les conversions onshore ou options prioritaires sont confirmées par devis écrit.",
    skuLabels: {
      c1: { label: "C1 Tourisme (60 jours)", sub: "Prolongeable jusqu'à 180 jours ; aucune activité rémunérée locale" },
      d1: { label: "D1 Entrées Multiples (1 An)", sub: "Séjours jusqu'à 60 jours par entrée ; entrées multiples sur 1 an" },
      e33g: { label: "E33G Remote Worker (Offshore)", sub: "KITAS 1 an pour salariés à distance (revenu USD 60 000+/an)" },
      e28a: { label: "E28A Investor KITAS 2 Ans (Offshore)", sub: "Pour associés de PT PMA détenant au moins 10 mds IDR d'actions libérées" },
      e23: { label: "E23 Working KITAS (Offshore)", sub: "Pour salariés étrangers en Indonésie avec approbation RPTKA" },
      e33: { label: "E33 Second Home (5 Ans)", sub: "Résidence longue durée via dépôt bancaire ou bien immobilier éligible" },
    },
    ctaLabel: "Demander un Devis Visa / KITAS sur WhatsApp →",
    englishLinkLabel: "Catalogue complet en anglais (/services/visa)",
    stepsHeading: "Procédure de Demande en 4 Étapes",
    steps: [
      { title: "1. Choix de l'indice visa et vérification passeport", detail: "Nous confirmons l'indice exact (Kepmen M.IP-08.GR.01.01/2025), la validité du passeport (minimum 6 mois ; idéalement toute la durée du KITAS) et la voie offshore ou onshore." },
      { title: "2. Audit documentaire, garant et RPTKA", detail: "Notre équipe vérifie relevés bancaires, lettre de parrainage PT PMA ou approbation RPTKA (obligatoire pour le Working KITAS E23) et justificatifs d'état civil." },
      { title: "3. Dépôt sur evisa.imigrasi.go.id et taxes PNBP", detail: "Nous déposons le dossier sur le portail officiel evisa.imigrasi.go.id et réglons les droits gouvernementaux PNBP jusqu'à l'émission de votre e-Visa ou e-ITAS." },
      { title: "4. Biométrie, certificat SKTT et suivi des échéances", detail: "Après entrée ou conversion, nous coordonnons la biométrie à l'immigration, l'enregistrement de domicile (SKTT) et les rappels de renouvellement pour éviter tout overstay." },
    ],
    tableHeading: "Comparatif des Principaux Visas et KITAS en Indonésie",
    tableCols: ["Catégorie", "Profil Ciblé", "Garant & RPTKA", "Validité Typique"],
    tableRows: [
      ["C1 / C2 Visit Visa", "Tourisme (C1) ou réunions d'affaires (C2), sans travail local", "Sans garant local pour nationalités standards (invitation pour C2) ; pas de RPTKA", "60 jours (prolongeable jusqu'à 180 jours)"],
      ["D1 / D2 Multiple Entry", "Voyageurs fréquents tourisme (D1) ou affaires (D2)", "Sans garant local pour nationalités standards (invitation pour D2) ; pas de RPTKA", "1, 2 ou 5 ans (60 jours/séjour)"],
      ["E33G Remote Worker KITAS", "Télétravailleurs pour employeur hors Indonésie (revenu USD 60 000+/an)", "Aucun garant local obligatoire ; pas de RPTKA", "1 an (prolongeable)"],
      ["E28A Investor KITAS", "Associés PT PMA avec participation qualifiée de 10 mds IDR", "PT PMA garante (seuil d'immigration 10 mds IDR) ; autorisation de travail (RPTKA) évaluée séparément selon UU 27/2026 art. 62 et 310", "2 ans (prolongeable)"],
      ["E23 Working KITAS", "Salariés et experts étrangers embauchés en Indonésie", "Employeur / PT PMA ; RPTKA obligatoire", "1 à 2 ans (selon RPTKA)"],
      ["E33 / E33E / E33F Second Home & Senior", "Résidents longue durée et retraités (55 ans+ pour E33E/E33F)", "Autonome (E33/E33E) ou garant (E33F) ; pas de RPTKA", "5 ans (E33/E33E) ou 1 an (E33F)"],
    ],
    mistakesHeading: "Erreurs Fréquentes à Éviter pour un Visa à Bali",
    mistakes: [
      "Utiliser d'anciens codes obsolètes (B211A, C312, C313), remplacés par le décret Kepmen M.IP-08.GR.01.01/2025.",
      "Croire que le KITAS Remote Worker E33G autorise la facturation de clients indonésiens ou dispense du test de résidence fiscale des 183 jours.",
      "Déposer une demande de KITAS avec un passeport expirant avant la fin du permis ou disposant de moins de 6 mois de validité.",
      "Oublier la déclaration de changement d'adresse/passeport ou l'Exit Permit Only (EPO) lors d'un changement de garant ou départ définitif.",
    ],
    leadsHeading: "Responsables du Desk Immigration Bali Zero",
    leadsNote: "Vérifié en janvier 2027 · Sources officielles : evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), Permenkumham 22/2023 mod. 11/2024, UU 27/2026 art. 62 & 310 (jdih.kemnaker.go.id), ngurahrai.imigrasi.go.id.",
    faqHeading: "Questions Fréquentes sur les Visas et KITAS à Bali",
    faqs: [
      { q: "Quel est le délai moyen pour obtenir un visa ou un KITAS ?", a: "À titre indicatif en agence, la plupart des visas et KITAS des séries C, D et E sont délivrés en 7 à 10 jours ouvrés après dépôt complet (les délais réels dépendent de la Direktorat Jenderal Imigrasi). Le Working KITAS (E23) et l'Impresariat demandent généralement 4 à 6 semaines en raison de l'approbation RPTKA." },
      { q: "Quelle est la différence entre une demande offshore et onshore ?", a: "Offshore signifie déposer la demande hors d'Indonésie avant votre arrivée ; onshore signifie convertir votre statut sur place depuis un autre visa éligible. Les tarifs et délais diffèrent selon la procédure choisie." },
      { q: "Le permis de travail (RPTKA) est-il obligatoire pour tous les KITAS ?", a: "Non. Le RPTKA est exigé de l'employeur pour un Working KITAS (E23), tandis que Remote Worker (E33G) et retraite (E33E/E33F) relèvent d'autres régimes sans emploi local. Pour les permis famille (E31), les autres ayants droit ne bénéficient pas d'un droit d'emploi local, tandis que les conjoints de citoyens indonésiens éligibles (E31A) relèvent de règles distinctes en matière d'immigration et de travail (UU 6/2011 art. 61 ; UU 27/2026 art. 62(4) pour les mariages légaux d'au moins 5 ans). Pour l'Investor KITAS (E28A), la détention d'au moins 10 milliards IDR ouvre le titre de séjour investisseur mais reste distincte de l'autorisation de travail : la loi UU 27/2026 (en vigueur depuis le 28 octobre 2026, art. 62 et 310) n'inclut pas les directeurs/commissaires actionnaires dans la liste d'exemptions de l'art. 62(4), de sorte que toute fonction de direction ou opérationnelle doit être vérifiée selon la réglementation Kemnaker applicable avant d'écarter un RPTKA." },
      { q: "Comment accéder à la résidence permanente (KITAP) ?", a: "Le KITAP n'est pas ouvert à tous les KITAS. Après au moins 3 ans consécutifs de KITAS, il est accessible aux cadres dirigeants, ministres du culte, investisseurs détenant au moins 15 milliards IDR d'actions et titulaires Second Home. Pour un conjoint de citoyen indonésien, 2 ans de mariage suffisent (Permenkumham 22/2023 art. 120, 173, 176 et 179, mod. 11/2024)." },
    ],
    guidesHeading: "Guides Visas & KITAS en Français",
    guides: [
      { href: "/fr/visas/e33g-remote-worker-visa-guide", label: "Guide du Visa Remote Worker E33G (Digital Nomad KITAS)" },
      { href: "/fr/visas/e28a-investor-kitas-guide", label: "Guide Investor KITAS E28A (2 ans) pour Associés PT PMA" },
      { href: "/fr/visas/second-home-visa-indonesia", label: "Visa Second Home (E33) et Retraite en Indonésie" },
      { href: "/fr/visas/kitas-extension-renewal-guide", label: "Prolongation et Renouvellement de KITAS en Indonésie" },
      { href: "/fr/visas/tourist-visa-extension-indonesia-guide", label: "Prolongation du Visa Touriste C1 à Bali" },
      { href: "/fr/visas/passport-renewal-active-kitas-guide", label: "Renouvellement de Passeport avec un KITAS Actif" },
    ],
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle: "Виза на Бали и КИТАС | Оформление | Bali Zero",
    metaDescription:
      "Оформление виз в Индонезию и КИТАС на Бали: C1, D1/D2, Remote Worker E33G, Investor E28A, рабочий E23, Second Home E33 и KITAP. Официальные тарифы.",
    eyebrow: "Bali Zero · Визы и иммиграция в Индонезии (Русский)",
    h1: "Виза на Бали и оформление КИТАС в Индонезии",
    directAnswer:
      "Офис Bali Zero в Керобокане (Бали) оформляет туристические и деловые визы в Индонезию (серии C и D), виды на жительство КИТАС (E33G Remote Worker, E28A Investor, рабочий E23, E33 Second Home, пенсионные E33E/E33F, семейный E31), продления и ПМЖ KITAP. Каждый пакет документов проверяется по действующим нормам Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) до подачи.",
    homeLabel: "Главная на русском",
    homeHref: "/ru",
    crumbLabel: "Визы и КИТАС на Бали",
    pricesHeading: "Официальные тарифы на визы и КИТАС (актуальный прайс Bali Zero)",
    pricesNote: "Цены загружаются напрямую из актуального каталога Bali Zero; стоимость onshore-конвертации и дополнительных услуг подтверждается в смете.",
    skuLabels: {
      c1: { label: "C1 Туристическая виза (60 дней)", sub: "Продление до 180 дней; без права работы в Индонезии" },
      d1: { label: "D1 Мультивиза на 1 год", sub: "Многократный въезд, до 60 дней за одно пребывание" },
      e33g: { label: "E33G Remote Worker КИТАС (Offshore)", sub: "ВНЖ на 1 год для удалённых сотрудников (доход от USD 60 000/год)" },
      e28a: { label: "E28A Investor КИТАС на 2 года (Offshore)", sub: "Для акционеров PT PMA с долей от 10 млрд IDR" },
      e23: { label: "E23 Рабочий КИТАС (Offshore)", sub: "Для иностранных специалистов с разрешением RPTKA" },
      e33: { label: "E33 Second Home (5 лет)", sub: "Долгосрочный ВНЖ по депозиту или подходящей недвижимости" },
    },
    ctaLabel: "Получить расчёт визы или КИТАС в WhatsApp →",
    englishLinkLabel: "Полный каталог виз на английском (/services/visa)",
    stepsHeading: "Как проходит оформление в 4 шага",
    steps: [
      { title: "1. Подбор индекса визы и проверка паспорта", detail: "Подтверждаем актуальный код (Kepmen M.IP-08.GR.01.01/2025), срок действия паспорта (минимум 6 месяцев; желательно на весь срок КИТАС) и маршрут offshore или onshore." },
      { title: "2. Проверка документов, спонсора и RPTKA", detail: "Иммиграционный отдел проверяет банковские выписки, гарантийное письмо PT PMA или разрешение RPTKA (для рабочего КИТАС E23) до подачи." },
      { title: "3. Подача на evisa.imigrasi.go.id и оплата PNBP", detail: "Подаём заявление через официальный портал evisa.imigrasi.go.id и проводим госпошлину PNBP до выпуска e-Visa или e-ITAS." },
      { title: "4. Биометрия, регистрация SKTT и контроль сроков", detail: "После въезда или конвертации организуем биометрию в иммиграции, оформление справки о проживании (SKTT) и напоминания о продлении." },
    ],
    tableHeading: "Сравнение основных виз и КИТАС в Индонезии",
    tableCols: ["Категория", "Кому подходит", "Спонсор и RPTKA", "Срок действия"],
    tableRows: [
      ["C1 / C2 Visit Visa", "Туризм (C1) или деловые встречи (C2) без найма в Индонезии", "Без локального спонсора для стандартных паспортов (приглашение для C2); без RPTKA", "60 дней (продление до 180 дней)"],
      ["D1 / D2 Multiple Entry", "Частые поездки: туризм (D1) или бизнес (D2)", "Без локального спонсора для стандартных паспортов (приглашение для D2); без RPTKA", "1, 2 или 5 лет (до 60 дней/визит)"],
      ["E33G Remote Worker КИТАС", "Удалённые сотрудники зарубежных компаний (доход от USD 60 000/год)", "Местный спонсор не требуется; без RPTKA", "1 год (продлеваемый)"],
      ["E28A Investor КИТАС", "Акционеры PT PMA с оплаченной долей от 10 млрд IDR", "Спонсор — ваша PT PMA (иммиграционный порог 10 млрд IDR); необходимость RPTKA оценивается отдельно по Закону UU 27/2026 ст. 62 и 310", "2 года (продлеваемый)"],
      ["E23 Working КИТАС", "Иностранные сотрудники по найму в Индонезии", "Работодатель / PT PMA; RPTKA обязателен", "1–2 года (по сроку RPTKA)"],
      ["E33 / E33E / E33F Second Home и Senior", "Долгосрочные резиденты и пенсионеры (55+ для E33E/E33F)", "Самостоятельно (E33/E33E) или спонсор (E33F); без RPTKA", "5 лет (E33/E33E) или 1 год (E33F)"],
    ],
    mistakesHeading: "Частые ошибки при оформлении визы на Бали",
    mistakes: [
      "Ориентироваться на устаревшие коды B211A, C312 и C313, заменённые указом Kepmen M.IP-08.GR.01.01/2025.",
      "Считать, что Remote Worker E33G даёт право выставлять счета клиентам в Индонезии или освобождает от налогового правила 183 дней.",
      "Подавать на КИТАС с паспортом, срок которого истекает раньше срока ВНЖ или составляет менее 6 месяцев.",
      "Забывать уведомить иммиграцию о смене адреса/паспорта или оформить Exit Permit Only (EPO) при смене спонсора либо окончательном выезде.",
    ],
    leadsHeading: "Ответственные специалисты иммиграционного отдела Bali Zero",
    leadsNote: "Проверено в январе 2027 · Официальные источники: evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), Permenkumham 22/2023 ред. 11/2024, Закон UU 27/2026 ст. 62 и 310 (jdih.kemnaker.go.id), ngurahrai.imigrasi.go.id.",
    faqHeading: "Частые вопросы о визах и КИТАС на Бали",
    faqs: [
      { q: "Сколько времени занимает оформление визы или КИТАС?", a: "По ориентировочным срокам обработки через агентство большинство виз и КИТАС серий C, D и E выпускаются за 7–10 рабочих дней после подачи полного пакета документов (фактические сроки зависят от Direktorat Jenderal Imigrasi). Рабочий КИТАС (E23) и Impresariat обычно требуют 4–6 недель из-за согласования RPTKA." },
      { q: "В чём разница между подачей offshore и onshore?", a: "Offshore — подача заявления за пределами Индонезии до прилёта; onshore — конвертация статуса внутри Индонезии с другой подходящей визы. Это отдельные процедуры со своими тарифами и сроками." },
      { q: "Нужно ли разрешение на работу (RPTKA) для каждого КИТАС?", a: "Нет. RPTKA требуется компании-работодателю для рабочего КИТАС (E23), тогда как Remote Worker (E33G) и пенсионные визы (E33E/E33F) относятся к отдельным режимам без найма в Индонезии. По семейным разрешениям (E31) прочие иждивенцы не получают права на местное трудоустройство, тогда как для супругов граждан Индонезии (E31A) действуют отдельные иммиграционные и трудовые нормы (Закон UU 6/2011 ст. 61; Закон UU 27/2026 ст. 62(4) при законном браке от 5 лет). Для Investor КИТАС (E28A) иммиграционный порог доли от 10 млрд IDR не тождественен разрешению на работу: Закон UU 27/2026 (действует с 28 октября 2026 года, ст. 62 и 310) не включает акционеров-директоров и комиссаров в перечень исключений ст. 62(4), поэтому любые управленческие или операционные обязанности необходимо проверять по действующим разъяснениям Kemnaker перед тем, как рассчитывать на освобождение от RPTKA." },
      { q: "Кто может перейти с КИТАС на ПМЖ (KITAP)?", a: "Право на KITAP имеют не все категории КИТАС. После минимум 3 лет непрерывного КИТАС он доступен топ-менеджерам, религиозным деятелям, инвесторам с долей от 15 млрд IDR и держателям Second Home. Для супругов граждан Индонезии достаточно 2 лет брака (Permenkumham 22/2023 ст. 120, 173, 176 и 179, ред. 11/2024)." },
    ],
    guidesHeading: "Руководства по визам и КИТАС на русском",
    guides: [
      { href: "/ru/visas/e33g-remote-worker-visa-guide", label: "Руководство по визе Remote Worker E33G (Digital Nomad КИТАС)" },
      { href: "/ru/visas/e28a-investor-kitas-guide", label: "Инвесторский КИТАС E28A на 2 года через PT PMA" },
      { href: "/ru/visas/second-home-visa-indonesia", label: "Виза Second Home (E33) в Индонезии на 5 лет" },
      { href: "/ru/visas/kitas-extension-renewal-guide", label: "Продление и обновление КИТАС в Индонезии" },
      { href: "/ru/visas/tourist-visa-extension-indonesia-guide", label: "Продление туристической визы C1 на Бали" },
      { href: "/ru/visas/passport-renewal-active-kitas-guide", label: "Замена паспорта при действующем КИТАС" },
    ],
  },
};

export function buildLocalizedVisaFrRuMetadata(locale: VisaFrRuLocale): Metadata {
  const c = COPY[locale];
  const url = VISA_FR_RU_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...VISA_FR_RU_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedVisaFrRuPage({ locale }: { locale: VisaFrRuLocale }) {
  const c = COPY[locale];
  const pageUrl = VISA_FR_RU_ALTERNATES[locale];
  const livePrices = LIVE_VISA_FR_RU_SKUS.map((sku) => ({
    id: sku.id, price: getExactSnapshotPrice(sku.category, sku.key), ...c.skuLabels[sku.id],
  })).filter((row): row is { id: VisaSkuId; price: string; label: string; sub: string } => Boolean(row.price));

  const waHref = buildWhatsAppLink("visa", locale === "fr" ? "Bonjour Bali Zero ! Je souhaite un devis pour un visa ou KITAS à Bali." : "Здравствуйте, Bali Zero! Нужна консультация по визе или КИТАС на Бали.");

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
          <Link href="/services/visa" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {livePrices.length > 0 && (
        <section aria-labelledby="visa-prices-heading" className="space-y-3">
          <h2 id="visa-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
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
                <tr key={r[0]}><th scope="row" className="px-4 py-3 font-semibold">{r[0]}</th><td className="px-4 py-3">{r[1]}</td><td className="px-4 py-3">{r[2]}</td><td className="px-4 py-3">{r[3]}</td></tr>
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
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{locale === "fr" ? "Pôle Immigration & Visa Bali Zero" : "Иммиграционный и визовый отдел Bali Zero"}</Link> ({locale === "fr" ? "Direction & Conformité Corporate · Kerobokan, Bali" : "Управление и корпоративный комплаенс · Керобокан, Бали"})</p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (<div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4"><h3 className="text-base font-semibold">{item.q}</h3><p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p></div>))}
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
