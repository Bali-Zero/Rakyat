import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { VISA_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import { LIVE_VISA_SKUS } from "./localized-visa-service";

export type VisaFrRuLocale = "fr" | "ru";
export type VisaFrLocale = VisaFrRuLocale;

const ORIGIN = "https://balizero.com";

export { VISA_SERVICE_ALTERNATES };

type VisaSkuId = (typeof LIVE_VISA_SKUS)[number]["id"];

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
  waMessage: string;
  stepsHeading: string;
  steps: ReadonlyArray<{ title: string; detail: string }>;
  tableHeading: string;
  tableCols: readonly [string, string, string, string];
  tableRows: ReadonlyArray<readonly [string, string, string, string]>;
  e31Heading: string;
  e31Intro: string;
  e31Tiers: ReadonlyArray<{ code: string; title: string; rule: string }>;
  mistakesHeading: string;
  mistakes: readonly string[];
  leadsHeading: string;
  leadsTeamLabel: string;
  leadsRoleLabel: string;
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
    metaTitle: "Visa Bali et KITAS Indonésie | Agence Agréée | Bali Zero",
    metaDescription:
      "Visas Indonésie et KITAS à Bali : C1, D1/D2, Remote Worker E33G, Investor E28A, Working E23, Second Home E33, famille E31 et KITAP. Tarifs officiels.",
    eyebrow: "Bali Zero · Visas & Immigration Indonésie (Français)",
    h1: "Visa Bali et KITAS : Agence de Visas et Immigration en Indonésie",
    directAnswer:
      "Depuis notre bureau de Kerobokan (Bali), Bali Zero gère vos visas de visite en Indonésie (séries C et D), permis de séjour KITAS (Remote Worker E33G, Investor E28A, Working E23, Second Home E33, Retraite E33E/E33F, Famille E31), prolongations et KITAP. Chaque dossier est contrôlé sur les règles en vigueur de la Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) et de la Loi n° 27/2026 avant dépôt.",
    homeLabel: "Accueil (FR)",
    homeHref: "/fr",
    crumbLabel: "Visa Bali et KITAS",
    pricesHeading: "Tarifs Officiels Visas et KITAS (Catalogue Live Bali Zero)",
    pricesNote:
      "Montants lus en direct depuis le catalogue officiel Bali Zero en vigueur ; toute conversion onshore ou exigence documentaire spécifique est confirmée sur devis écrit.",
    skuLabels: {
      c1: {
        label: "C1 Tourisme (60 jours)",
        sub: "Prolongeable jusqu'à 180 jours ; aucun travail local autorisé",
      },
      d1: {
        label: "D1 Multi-Entrées (1 An)",
        sub: "Jusqu'à 60 jours par séjour ; entrées multiples sur 12 mois",
      },
      e33g: {
        label: "E33G Remote Worker (Offshore)",
        sub: "KITAS 1 an pour salarié d'un employeur étranger (revenu annuel USD 60 000+)",
      },
      e28a: {
        label: "E28A Investor KITAS 2 Ans (Offshore)",
        sub: "Actionnaire PT PMA détenant au moins 10 milliards IDR de parts qualifiées",
      },
      e23: {
        label: "E23 Working KITAS (Offshore)",
        sub: "Salarié étranger employé en Indonésie avec approbation RPTKA",
      },
      e33: {
        label: "E33 Second Home (5 Ans)",
        sub: "Résidence longue durée avec dépôt USD 130 000 ou bien immobilier éligible",
      },
    },
    ctaLabel: "Demander un Conseil Visa ou KITAS sur WhatsApp →",
    englishLinkLabel: "Catalogue complet en anglais (/services/visa)",
    waMessage:
      "Bonjour Bali Zero ! Je souhaite un conseil pour un visa ou KITAS à Bali.",
    stepsHeading: "Procédure de Demande en 4 Étapes",
    steps: [
      {
        title: "1. Vérification de l'indice visa, du passeport et de l'éligibilité",
        detail:
          "Nous confirmons l'indice officiel (Kepmen M.IP-08.GR.01.01/2025), la validité du passeport (au moins 6 mois, idéalement toute la durée du permis) et le choix offshore ou onshore.",
      },
      {
        title: "2. Audit documentaire, sponsor et cadre RPTKA (Loi n° 27/2026)",
        detail:
          "Notre équipe contrôle vos justificatifs bancaires, la lettre de sponsor PT PMA ou l'approbation RPTKA (obligatoire pour l'E23 Working KITAS) ainsi que les actes d'état civil avant toute soumission.",
      },
      {
        title: "3. Dépôt officiel sur evisa.imigrasi.go.id et règlement PNBP",
        detail:
          "Nous déposons la demande sur le portail officiel evisa.imigrasi.go.id et réglons les droits gouvernementaux PNBP jusqu'à l'émission de votre e-Visa ou e-ITAS.",
      },
      {
        title: "4. Biométrie, enregistrement SKTT et suivi des renouvellements",
        detail:
          "Après l'entrée ou la conversion, nous coordonnons la biométrie à l'immigration, l'attestation de domicile (SKTT) et les rappels d'échéance pour éviter toute pénalité d'overstay.",
      },
    ],
    tableHeading: "Comparatif des Principaux Visas et KITAS en Indonésie",
    tableCols: ["Catégorie", "Public Visé", "Sponsor & Cadre RPTKA", "Validité Typique"],
    tableRows: [
      [
        "C1 / C2 Visa de Visite",
        "Tourisme (C1) ou réunions/conférences d'affaires (C2), sans travail local",
        "Pas de garant local pour nationalités standard (invitation société pour C2) ; pas de RPTKA",
        "60 jours (prolongeable jusqu'à 180 jours)",
      ],
      [
        "D1 / D2 Multi-Entrées",
        "Voyageurs fréquents tourisme (D1) ou affaires (D2)",
        "Pas de garant local pour nationalités standard (invitation pour D2) ; pas de RPTKA",
        "1, 2 ou 5 ans (60 jours/séjour)",
      ],
      [
        "E33G Remote Worker KITAS",
        "Travailleurs à distance pour un employeur étranger (revenu annuel USD 60 000+)",
        "Sans garant local obligatoire ; pas de RPTKA ; aucun client ni travail local indonésien",
        "1 an (prolongeable)",
      ],
      [
        "E28A Investor KITAS",
        "Actionnaires PT PMA avec participation qualifiée de 10 milliards IDR",
        "PT PMA sponsor ; résidence investisseur distincte de l'emploi salarié opérationnel vérifié selon la Loi n° 27/2026 (RPTKA)",
        "2 ans (prolongeable)",
      ],
      [
        "E23 Working KITAS",
        "Salariés et spécialistes étrangers recrutés en Indonésie",
        "Employeur indonésien / PT PMA ; approbation RPTKA obligatoire (Loi n° 27/2026)",
        "Jusqu'à 1–2 ans (selon RPTKA)",
      ],
      [
        "E31 Famille (E31A / E31C / E31D / E31B-E31E)",
        "Conjoints de citoyens indonésiens (E31A), enfants éligibles liés à un mariage mixte (E31C/E31D) et autres dépendants",
        "Régime différencié selon 3 catégories légales (UU 6/2011 art. 52(f) & 61 ; UU 27/2026 art. 62(4) et 63)",
        "1–2 ans (prolongeable)",
      ],
      [
        "E33 / E33E / E33F Second Home & Retraite",
        "Résidents longue durée (E33) et retraités 55+ (E33E / E33F)",
        "Autonome (E33/E33E) ou sponsor (E33F) ; pas de RPTKA",
        "5 ans (E33/E33E) ou 1 an (E33F)",
      ],
    ],
    e31Heading: "KITAS Famille (Série E31) : Séjour vs Autorisation d'Emploi",
    e31Intro:
      "Le droit au séjour familial et le droit de travailler en Indonésie obéissent à trois régimes légaux distincts qu'il convient de vérifier séparément avant toute activité :",
    e31Tiers: [
      {
        code: "E31A — Conjoint étranger d'un citoyen indonésien (WNI)",
        title: "Résidence et droit d'activité familiale (UU 6/2011 art. 61)",
        rule: "Autorise la résidence sous la responsabilité du conjoint indonésien (Penanggung Jawab, UU 6/2011 art. 52(e)) ainsi que le travail ou une activité pour subvenir aux besoins de la famille (UU 6/2011 art. 61). L'exemption légale de RPTKA s'applique après 5 ans de mariage légalement enregistré (UU 27/2026 art. 62(4)).",
      },
      {
        code: "E31C / E31D — Enfant d'un mariage mixte légal (E31C) ou enfant du conjoint étranger marié à un WNI (E31D)",
        title: "Séjour (art. 52(f)) & activité familiale (art. 61 UU 6/2011) ; art. 63 UU 27/2026 réservé à E31C",
        rule: "Le séjour repose sur l'article 52(f) de la Loi n° 6/2011 et le droit d'exercer une activité pour les besoins de la famille sur l'article 61 pour E31C comme pour E31D. En revanche, la voie dédiée d'emploi local salarié via plan spécial d'emploi et approbation (UU 27/2026 art. 63) vise spécifiquement les enfants issus d'un mariage légal WNA–WNI (E31C) : le statut E31D seul n'ouvre pas automatiquement l'article 63 et exige de vérifier l'éligibilité légale ou d'obtenir une autorisation de travail distincte.",
      },
      {
        code: "E31B / E31E & autres personnes à charge (dépendants d'un titulaire étranger de KITAS sans lien conjugal WNI, ou parents)",
        title: "Séjour uniquement — pas d'autorisation de travail local",
        rule: "Ces permis confèrent exclusivement un droit de résidence familiale. Toute activité salariée ou professionnelle locale requiert un visa de travail et une autorisation d'emploi distincts (RPTKA / E23).",
      },
    ],
    mistakesHeading: "Erreurs Fréquentes à Éviter pour vos Visas et KITAS",
    mistakes: [
      "Utiliser d'anciens codes obsolètes (B211A, C312, C313), remplacés par la nomenclature Kepmen M.IP-08.GR.01.01/2025.",
      "Croire que le Remote Worker KITAS (E33G) autorise la facturation de clients indonésiens ou dispense de vérifier la résidence fiscale au-delà de 183 jours.",
      "Confondre les droits de séjour investisseur (E28A) ou dépendant (E31B/E31E) avec une autorisation générale de travail salarié sans vérification RPTKA (Loi n° 27/2026).",
      "Déposer un KITAS avec un passeport expirant avant la fin du séjour ou oublier la déclaration de changement d'adresse/passeport et l'Exit Permit Only (EPO) en cas de changement de sponsor.",
    ],
    leadsHeading: "Desk Immigration Responsable Bali Zero",
    leadsTeamLabel: "Bali Zero Immigration & Visa Desk",
    leadsRoleLabel: "Direction & Conformité Immigration · Kerobokan, Bali",
    leadsNote:
      "Vérifié en janvier 2027 · Sources officielles : evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), UU 6/2011 art. 52 & 61 (mod. UU 63/2024), Permenkumham 22/2023 (mod. 11/2024), Loi n° 27/2026 (RPTKA, art. 62–63), ngurahrai.imigrasi.go.id.",
    faqHeading: "Questions Fréquentes sur les Visas et KITAS à Bali",
    faqs: [
      {
        q: "Quel est le délai d'obtention d'un visa ou d'un KITAS en Indonésie ?",
        a: "Selon nos délais opérationnels sur dossier complet, la plupart des visas et KITAS des séries C, D et E prennent environ 7 à 10 jours ouvrés (le traitement officiel de l'e-Visa demande généralement environ 5 jours ouvrés après dépôt complet). Le Working KITAS (E23) et l'Impresariat nécessitent généralement 4 à 6 semaines en raison de l'approbation RPTKA.",
      },
      {
        q: "Quelle est la différence entre une demande offshore et onshore ?",
        a: "Offshore signifie déposer la demande depuis l'extérieur de l'Indonésie avant l'arrivée ; onshore signifie convertir votre statut sur place alors que vous détenez déjà un autre visa en Indonésie. Ce sont deux prestations distinctes au catalogue avec leurs propres tarifs et pièces justificatives.",
      },
      {
        q: "Faut-il un permis de travail (RPTKA) pour tous les KITAS, y compris Investor (E28A) et Famille (E31) ?",
        a: "Non, le cadre RPTKA (Loi n° 27/2026) dépend du permis et de l'activité. L'E23 Working KITAS exige toujours un RPTKA approuvé ; les visas E33G Remote Worker et E33/E33E/E33F n'autorisent pas d'emploi local indonésien. Pour l'Investor KITAS (E28A), la résidence investisseur reste distincte d'un emploi opérationnel salarié soumis à vérification RPTKA. Pour la série famille E31, trois régimes s'appliquent : conjoint de citoyen indonésien (E31A) avec droit d'activité familiale (UU 6/2011 art. 61) et exemption RPTKA après 5 ans de mariage légal (UU 27/2026 art. 62(4)) ; enfant d'un mariage mixte légal (E31C) ou enfant du conjoint étranger marié à un WNI (E31D) couvert en séjour par l'art. 52(f) et en activité familiale par l'art. 61 UU 6/2011 — la voie dédiée d'emploi local salarié sur plan spécial et approbation (UU 27/2026 art. 63) visant spécifiquement l'enfant issu d'un mariage légal WNA–WNI (E31C), tandis que le statut E31D seul n'ouvre pas automatiquement l'art. 63 et requiert une vérification ou autorisation de travail distincte ; autres dépendants d'un titulaire étranger de KITAS sans lien WNI (E31B/E31E ou parents) en séjour uniquement, tout emploi local exigeant un permis de travail distinct.",
      },
      {
        q: "Comment accéder à la résidence permanente (KITAP) depuis un KITAS ?",
        a: "Tous les KITAS ne donnent pas accès au KITAP. Après au moins 3 années consécutives depuis le premier KITAS, le passage est ouvert aux dirigeants de plus haut rang, ministres du culte, investisseurs détenant au moins 15 milliards IDR de parts et titulaires Second Home. Le regroupement familial n'impose pas le délai de 3 ans de KITAS, mais le conjoint d'un citoyen indonésien doit justifier de 2 ans de mariage légal. Une Déclaration d'intégration (Pernyataan Integrasi) et l'approbation discrétionnaire de l'immigration sont requises (Permenkumham 22/2023 art. 120, 173, 176 et 179, mod. 11/2024).",
      },
    ],
    guidesHeading: "Guides Visas, KITAS et Services Associés en Français",
    guides: [
      {
        href: "/fr/visas/e28a-investor-kitas-guide",
        label: "Guide Investor KITAS E28A (Conditions PT PMA et Droits)",
      },
      {
        href: "/fr/visas/e33g-remote-worker-visa-guide",
        label: "Guide Remote Worker KITAS E33G et Résidence Fiscale 183 Jours",
      },
      {
        href: "/fr/visas/e23-employee-kitas-guide",
        label: "Guide Working KITAS E23 et Procédure RPTKA",
      },
      {
        href: "/fr/visas/kitas-extension-renewal-guide",
        label: "Renouvellement et Prolongation de KITAS en Indonésie",
      },
      {
        href: "/fr/visas/tourist-visa-extension-indonesia-guide",
        label: "Prolongation Visa Touriste B1 e-VOA et C1 à Bali",
      },
      {
        href: "/fr/services/company",
        label: "Création de Société PT PMA & Licences KBLI 2025",
      },
      {
        href: "/fr/services/tax",
        label: "Fiscalité Expatrié, NPWP & CoreTax en Indonésie",
      },
    ],
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle: "Виза на Бали и KITAS в Индонезии | Агентство | Bali Zero",
    metaDescription:
      "Визы в Индонезию и KITAS на Бали: C1, D1/D2, Remote Worker E33G, Investor E28A, Working E23, Second Home E33, семья E31 и KITAP. Актуальные тарифы.",
    eyebrow: "Bali Zero · Визы и иммиграция в Индонезии (Русский)",
    h1: "Виза на Бали и KITAS: визовое и иммиграционное сопровождение в Индонезии",
    directAnswer:
      "Из офиса в Керобокане (Бали) команда Bali Zero оформляет гостевые визы в Индонезию (серии C и D), временный вид на жительство KITAS (Remote Worker E33G, Investor E28A, Working E23, Second Home E33, пенсионные E33E/E33F, семейные E31), продления и постоянный ВНЖ KITAP. Каждый пакет документов проверяется по действующим правилам Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) и Закона № 27/2026 до подачи.",
    homeLabel: "Главная (RU)",
    homeHref: "/ru",
    crumbLabel: "Виза на Бали и KITAS",
    pricesHeading: "Актуальные тарифы на визы и KITAS (живой прайс Bali Zero)",
    pricesNote:
      "Цены подгружаются напрямую из действующего официального каталога Bali Zero; конвертация статуса onshore и дополнительные документы подтверждаются в письменном расчёте.",
    skuLabels: {
      c1: {
        label: "C1 Туристическая виза (60 дней)",
        sub: "Продление до 180 дней; без права работы в Индонезии",
      },
      d1: {
        label: "D1 Мультивиза (1 год)",
        sub: "До 60 дней за каждый визит; многократный въезд в течение года",
      },
      e33g: {
        label: "E33G Remote Worker (Offshore)",
        sub: "KITAS на 1 год для удалённых сотрудников зарубежных компаний (доход от USD 60 000/год)",
      },
      e28a: {
        label: "E28A Investor KITAS 2 года (Offshore)",
        sub: "Для акционера PT PMA с квалифицированной долей от 10 млрд IDR",
      },
      e23: {
        label: "E23 Working KITAS (Offshore)",
        sub: "Рабочий KITAS для иностранного сотрудника при наличии одобрения RPTKA",
      },
      e33: {
        label: "E33 Second Home (5 лет)",
        sub: "Долгосрочное проживание с депозитом USD 130 000 или подходящей недвижимостью",
      },
    },
    ctaLabel: "Получить консультацию по визе или KITAS в WhatsApp →",
    englishLinkLabel: "Полный каталог на английском (/services/visa)",
    waMessage:
      "Здравствуйте, Bali Zero! Нужна консультация по визе или KITAS на Бали.",
    stepsHeading: "Порядок оформления визы и KITAS в 4 этапа",
    steps: [
      {
        title: "1. Проверка индекса визы, паспорта и оснований",
        detail:
          "Подбираем корректный индекс визы (Kepmen M.IP-08.GR.01.01/2025), проверяем срок действия паспорта (минимум 6 месяцев, желательно на весь срок разрешения) и определяем формат offshore или onshore.",
      },
      {
        title: "2. Проверка документов, спонсора и требований RPTKA (Закон № 27/2026)",
        detail:
          "Иммиграционная команда сверяет банковские выписки, гарантийное письмо PT PMA или одобрение RPTKA (обязательно для E23 Working KITAS) и акты гражданского состояния до подачи.",
      },
      {
        title: "3. Официальная подача на evisa.imigrasi.go.id и оплата PNBP",
        detail:
          "Подаём заявление через официальный портал evisa.imigrasi.go.id и сопровождаем оплату государственных сборов PNBP до выпуска e-Visa или e-ITAS.",
      },
      {
        title: "4. Биометрия, регистрация SKTT и контроль продлений",
        detail:
          "После въезда или смены статуса координируем биометрию в иммиграционном офисе, регистрацию по месту проживания (SKTT) и напоминания о продлении во избежание штрафов за overstay.",
      },
    ],
    tableHeading: "Сравнение основных виз и KITAS в Индонезии",
    tableCols: ["Категория", "Кому подходит", "Спонсор и правила RPTKA", "Обычный срок"],
    tableRows: [
      [
        "C1 / C2 Visit Visa",
        "Туризм (C1) или деловые встречи и конференции (C2) без локальной работы",
        "Без местного гаранта для стандартных гражданств (приглашение компании для C2); без RPTKA",
        "60 дней (продление до 180 дней)",
      ],
      [
        "D1 / D2 Multiple Entry",
        "Частые поездки с туристической (D1) или деловой (D2) целью",
        "Без местного гаранта для стандартных гражданств (приглашение для D2); без RPTKA",
        "1, 2 или 5 лет (до 60 дней за визит)",
      ],
      [
        "E33G Remote Worker KITAS",
        "Удалённые сотрудники зарубежных работодателей (доход от USD 60 000/год)",
        "Без обязательного местного спонсора; без RPTKA; локальные клиенты и работа в Индонезии запрещены",
        "1 год (с продлением)",
      ],
      [
        "E28A Investor KITAS",
        "Акционеры PT PMA с квалифицированной долей от 10 млрд IDR",
        "Спонсор PT PMA; статус инвестора для проживания отделён от операционной наймовой работы, проверяемой по Закону № 27/2026 (RPTKA)",
        "2 года (с продлением)",
      ],
      [
        "E23 Working KITAS",
        "Иностранные сотрудники и специалисты, нанятые в Индонезии",
        "Индонезийский работодатель / PT PMA; обязательное одобрение RPTKA (Закон № 27/2026)",
        "До 1–2 лет (по сроку RPTKA)",
      ],
      [
        "E31 Семейный KITAS (E31A / E31C / E31D / E31B-E31E)",
        "Супруги граждан Индонезии (E31A), подходящие дети смешанных браков (E31C/E31D) и иные иждивенцы",
        "Три отдельных правовых режима (UU 6/2011 ст. 52(f) и 61; UU 27/2026 ст. 62(4) и 63)",
        "1–2 года (с продлением)",
      ],
      [
        "E33 / E33E / E33F Second Home и пенсионные",
        "Долгосрочные резиденты (E33) и пенсионеры 55+ (E33E / E33F)",
        "Самостоятельно (E33/E33E) или со спонсором (E33F); без RPTKA",
        "5 лет (E33/E33E) или 1 год (E33F)",
      ],
    ],
    e31Heading: "Семейный KITAS (серия E31): проживание и право на работу",
    e31Intro:
      "Право на проживание по семейному KITAS и право на трудовую деятельность в Индонезии регулируются тремя разными законными режимами, которые необходимо различать до начала работы:",
    e31Tiers: [
      {
        code: "E31A — Иностранный супруг(а) гражданина Индонезии (WNI)",
        title: "Проживание и право на деятельность для семьи (UU 6/2011 ст. 61)",
        rule: "Даёт право на проживание под ответственностью индонезийского супруга (Penanggung Jawab, UU 6/2011 ст. 52(e)) и право на работу или ведение деятельности для обеспечения семьи (UU 6/2011 ст. 61). Законное освобождение от RPTKA применяется после 5 лет официально зарегистрированного брака (UU 27/2026 ст. 62(4)).",
      },
      {
        code: "E31C / E31D — Ребёнок из законного смешанного брака (E31C) или ребёнок иностранного супруга, состоящего в браке с WNI (E31D)",
        title: "Проживание (ст. 52(f)) и деятельность для семьи (ст. 61 UU 6/2011); ст. 63 UU 27/2026 — для E31C",
        rule: "Основание для проживания предусмотрено ст. 52(f) Закона № 6/2011, а право на деятельность для нужд семьи — ст. 61 как для E31C, так и для E31D. При этом специальная процедура локального трудоустройства по особому плану занятости и утверждению (UU 27/2026 ст. 63) относится именно к детям от законного брака WNA–WNI (E31C): сам по себе статус E31D не даёт автоматического права на ст. 63 и требует проверки правовых оснований или отдельного разрешения на работу.",
      },
      {
        code: "E31B / E31E и иные иждивенцы (зависимые члены семьи иностранного держателя KITAS без супружеской связи с WNI, либо родители)",
        title: "Только проживание — без разрешения на локальную работу",
        rule: "Эти разрешения предоставляют исключительно право семейного проживания. Любая локальная работа по найму или профессиональная деятельность требует отдельной рабочей визы и трудового разрешения (RPTKA / E23).",
      },
    ],
    mistakesHeading: "Частые ошибки при оформлении виз и KITAS в Индонезии",
    mistakes: [
      "Ориентироваться на устаревшие визовые коды (B211A, C312, C313), заменённые классификацией Kepmen M.IP-08.GR.01.01/2025.",
      "Считать, что Remote Worker KITAS (E33G) позволяет выставлять счета индонезийским клиентам или отменяет проверку налогового резидентства по правилу 183 дней.",
      "Путать право инвестора на проживание (E28A) или иждивенческий KITAS (E31B/E31E) с общим разрешением на наймовую работу без проверки RPTKA (Закон № 27/2026).",
      "Подавать на KITAS с паспортом, истекающим раньше срока разрешения, либо забывать об уведомлении о смене адреса/паспорта и оформлении Exit Permit Only (EPO) при смене спонсора.",
    ],
    leadsHeading: "Ответственный иммиграционный отдел Bali Zero",
    leadsTeamLabel: "Bali Zero Immigration & Visa Desk",
    leadsRoleLabel: "Иммиграционный комплаенс · Керобокан, Бали",
    leadsNote:
      "Проверено в январе 2027 г. · Официальные источники: evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), UU 6/2011 ст. 52 и 61 (ред. UU 63/2024), Permenkumham 22/2023 (ред. 11/2024), Закон № 27/2026 (RPTKA, ст. 62–63), ngurahrai.imigrasi.go.id.",
    faqHeading: "Частые вопросы о визах и KITAS на Бали",
    faqs: [
      {
        q: "Сколько времени занимает оформление визы или KITAS в Индонезии?",
        a: "По нашим операционным срокам при полном пакете документов большинство виз и KITAS серий C, D и E оформляются примерно за 7–10 рабочих дней (официальная проверка e-Visa обычно занимает около 5 рабочих дней после полной подачи). Для рабочего KITAS (E23) и Impresariat обычно требуется 4–6 недель с учётом утверждения RPTKA.",
      },
      {
        q: "В чём разница между подачей offshore и onshore?",
        a: "Offshore означает подачу заявления из-за пределов Индонезии до прилёта; onshore — смену статуса внутри Индонезии при наличии действующей визы. В каталоге это две разные услуги с отдельными тарифами и перечнем документов.",
      },
      {
        q: "Нужно ли разрешение на работу (RPTKA) для всех KITAS, включая Investor (E28A) и семейный (E31)?",
        a: "Нет, режим RPTKA (Закон № 27/2026) зависит от категории KITAS и характера деятельности. Для E23 Working KITAS утверждённый RPTKA обязателен всегда; E33G Remote Worker и E33/E33E/E33F не дают права на локальный найм в Индонезии. По Investor KITAS (E28A) статус проживания инвестора отделён от операционной наймовой работы, которая проверяется по правилам RPTKA. Для семейной серии E31 действуют три режима: супруг(а) гражданина Индонезии (E31A) имеет право на деятельность для семьи (UU 6/2011 ст. 61) и освобождение от RPTKA после 5 лет законного брака (UU 27/2026 ст. 62(4)); ребёнок от законного смешанного брака (E31C) или ребёнок иностранного супруга в браке с WNI (E31D) имеет проживание по ст. 52(f) и право на деятельность для семьи по ст. 61 UU 6/2011, при этом специальная процедура локального найма через особый план занятости и утверждение (UU 27/2026 ст. 63) относится именно к ребёнку от законного брака WNA–WNI (E31C), тогда как сам статус E31D автоматически ст. 63 не открывает и требует проверки оснований или отдельного разрешения на работу; иные иждивенцы иностранного держателя KITAS без связи с WNI (E31B/E31E или родители) имеют только право проживания, а любая локальная работа требует отдельного рабочего разрешения.",
      },
      {
        q: "Как перейти с KITAS на постоянный вид на жительство (KITAP)?",
        a: "Не каждый KITAS даёт право на KITAP. После минимум 3 последовательных лет с первого KITAS переход открыт высшим руководителям компаний, служителям культа, инвесторам с долей от 15 млрд IDR и держателям Second Home. Для воссоединения семьи трёхлетнее ожидание по KITAS не требуется, но супругу гражданина Индонезии необходимо минимум 2 года законного брака. Обязательны Заявление об интеграции (Pernyataan Integrasi) и одобрение иммиграционной службы (Permenkumham 22/2023 ст. 120, 173, 176 и 179, ред. 11/2024).",
      },
    ],
    guidesHeading: "Руководства по визам, KITAS и смежным услугам на русском",
    guides: [
      {
        href: "/ru/visas/e28a-investor-kitas-guide",
        label: "Руководство по Investor KITAS E28A (условия PT PMA и права)",
      },
      {
        href: "/ru/visas/e33g-remote-worker-visa-guide",
        label: "Руководство по Remote Worker KITAS E33G и правилу 183 дней",
      },
      {
        href: "/ru/visas/e23-employee-kitas-guide",
        label: "Руководство по Working KITAS E23 и процедуре RPTKA",
      },
      {
        href: "/ru/visas/kitas-extension-renewal-guide",
        label: "Продление и обновление KITAS в Индонезии",
      },
      {
        href: "/ru/visas/tourist-visa-extension-indonesia-guide",
        label: "Продление туристической визы B1 e-VOA и C1 на Бали",
      },
      {
        href: "/ru/services/company",
        label: "Открытие компании PT PMA и лицензии KBLI 2025",
      },
      {
        href: "/ru/services/tax",
        label: "Налоги экспатов, NPWP и отчётность CoreTax в Индонезии",
      },
    ],
  },
};

export function buildLocalizedVisaFrRuMetadata(
  locale: VisaFrRuLocale,
): Metadata {
  const c = COPY[locale];
  const url = VISA_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...VISA_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website",
      siteName: "Bali Zero",
      locale: c.ogLocale,
      title: c.metaTitle,
      description: c.metaDescription,
      url,
      images: [
        {
          url: "/static/og-image.jpg",
          width: 1200,
          height: 630,
          alt: c.metaTitle,
        },
      ],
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

export const buildLocalizedVisaFrMetadata = buildLocalizedVisaFrRuMetadata;

export function LocalizedVisaFrRuPage({
  locale,
}: {
  locale: VisaFrRuLocale;
}) {
  const c = COPY[locale];
  const pageUrl = VISA_SERVICE_ALTERNATES[locale];
  const livePrices = LIVE_VISA_SKUS.map((sku) => ({
    id: sku.id,
    price: getExactSnapshotPrice(sku.category, sku.key),
    ...c.skuLabels[sku.id],
  })).filter(
    (row): row is { id: VisaSkuId; price: string; label: string; sub: string } =>
      Boolean(row.price),
  );

  const waHref = buildWhatsAppLink("visa", c.waMessage);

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
    provider: {
      "@type": "Organization",
      name: "PT BAYU BALI NOL (trading as Bali Zero)",
      url: ORIGIN,
    },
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
    <article
      lang={locale}
      className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14 space-y-10"
    >
      <ContentLangSync locale={locale} />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(serviceJsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }}
      />
      <BreadcrumbJsonLd
        items={[
          { name: c.homeLabel, url: `${ORIGIN}${c.homeHref}` },
          { name: c.crumbLabel, url: pageUrl },
        ]}
      />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">
          {c.eyebrow}
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          {c.h1}
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">
          {c.directAnswer}
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <a
            href={waHref}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded-xl bg-[#1a1a1a] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90"
          >
            {c.ctaLabel}
          </a>
          <Link
            href="/services/visa"
            className="text-sm font-medium underline underline-offset-4"
          >
            {c.englishLinkLabel}
          </Link>
        </div>
      </header>

      {livePrices.length > 0 && (
        <section aria-labelledby="visa-prices-heading" className="space-y-3">
          <h2 id="visa-prices-heading" className="text-xl font-bold">
            {c.pricesHeading}
          </h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {livePrices.map((item) => (
              <div
                key={item.id}
                className="rounded-xl border border-[var(--border-default)] p-5"
              >
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  {item.label}
                </p>
                <p className="mt-1 text-2xl font-extrabold">{item.price}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">
                  {item.sub}
                </p>
              </div>
            ))}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            {c.pricesNote}
          </p>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">
          {c.stepsHeading}
        </h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (
            <li
              key={s.title}
              className="rounded-xl border border-[var(--border-default)] p-4"
            >
              <h3 className="text-base font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">
                {s.detail}
              </p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">
          {c.tableHeading}
        </h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                {c.tableCols.map((col) => (
                  <th key={col} scope="col" className="px-4 py-3 font-semibold">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {c.tableRows.map((r) => (
                <tr key={r[0]}>
                  <th scope="row" className="px-4 py-3 font-semibold">
                    {r[0]}
                  </th>
                  <td className="px-4 py-3">{r[1]}</td>
                  <td className="px-4 py-3">{r[2]}</td>
                  <td className="px-4 py-3">{r[3]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="e31-heading" className="space-y-3">
        <h2 id="e31-heading" className="text-xl font-bold">
          {c.e31Heading}
        </h2>
        <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
          {c.e31Intro}
        </p>
        <div className="space-y-2.5">
          {c.e31Tiers.map((tier) => (
            <div
              key={tier.code}
              className="rounded-xl border border-[var(--border-default)] p-4"
            >
              <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                {tier.code}
              </p>
              <h3 className="mt-1 text-base font-semibold">{tier.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">
                {tier.rule}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">
          {c.mistakesHeading}
        </h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">
          {c.mistakes.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      </section>

      <section
        aria-labelledby="leads-heading"
        className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm"
      >
        <h2 id="leads-heading" className="text-base font-bold">
          {c.leadsHeading}
        </h2>
        <p>
          <Link href="/team" className="font-semibold underline underline-offset-4">
            {c.leadsTeamLabel}
          </Link>{" "}
          ({c.leadsRoleLabel})
        </p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">
          {c.faqHeading}
        </h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (
            <div
              key={item.q}
              className="rounded-xl border border-[var(--border-default)] p-4"
            >
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                {item.a}
              </p>
            </div>
          ))}
        </div>
      </section>

      <nav
        aria-label={c.guidesHeading}
        className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm"
      >
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">
          {c.guides.map((g) => (
            <li key={g.href}>
              <Link href={g.href} className="underline underline-offset-4">
                {g.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </article>
  );
}

export const LocalizedVisaFrPage = LocalizedVisaFrRuPage;
