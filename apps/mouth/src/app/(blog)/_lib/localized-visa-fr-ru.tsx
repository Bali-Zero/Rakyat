import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { VISA_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import { LIVE_VISA_SKUS } from "./localized-visa-service";

export type VisaFrLocale = "fr";

const ORIGIN = "https://balizero.com";

export { VISA_SERVICE_ALTERNATES };

type VisaSkuId = (typeof LIVE_VISA_SKUS)[number]["id"];

interface LocalizedVisaFrCopy {
  locale: VisaFrLocale;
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

const COPY: Record<VisaFrLocale, LocalizedVisaFrCopy> = {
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
        "E31 Famille (E31A / E31C / E31B-E31E)",
        "Conjoints de citoyens indonésiens (E31A), enfants de mariages mixtes (E31C) et autres dépendants",
        "Régime différencié selon 3 catégories légales (UU 6/2011 art. 61 & UU 27/2026 art. 62(4) et 63)",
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
        rule: "Autorise la résidence sous la responsabilité du conjoint indonésien (Penanggung Jawab) ainsi que le travail ou une activité pour subvenir aux besoins de la famille (UU 6/2011 art. 61). L'exemption légale de RPTKA s'applique après 5 ans de mariage légalement enregistré (UU 27/2026 art. 62(4)).",
      },
      {
        code: "E31C — Enfant éligible d'un mariage mixte légal WNI–étranger",
        title: "Accès conditionnel à l'emploi local (UU 27/2026 art. 63)",
        rule: "Couvert par les articles 52(f) et 61 de la Loi n° 6/2011 pour le séjour ; l'exercice d'un emploi local suit une voie dédiée soumise à un plan spécial d'emploi et à une approbation conformément à l'article 63 de la Loi n° 27/2026.",
      },
      {
        code: "E31B / E31E & autres personnes à charge (dépendants d'un titulaire étranger de KITAS ou parents)",
        title: "Séjour uniquement — pas d'autorisation de travail local",
        rule: "Ces permis confèrent exclusivement un droit de résidence familiale. Toute activité salariée ou professionnelle locale requiert un visa de travail et une autorisation d'emploi distincts (RPTKA / E23).",
      },
    ],
    mistakesHeading: "Erreurs Fréquentes à Éviter pour vos Visas et KITAS",
    mistakes: [
      "Utiliser d'anciens codes obsolètes (B211A, C312, C313), remplacés par la nomenclature Kepmen M.IP-08.GR.01.01/2025.",
      "Croire que le Remote Worker KITAS (E33G) autorise la facturation de clients indonésiens ou dispense de vérifier la résidence fiscale au-delà de 183 jours.",
      "Confondre les droits de séjour investisseur (E28A) ou familial (E31B/E31E) avec une autorisation générale de travail salarié sans vérification RPTKA (Loi n° 27/2026).",
      "Déposer un KITAS avec un passeport expirant avant la fin du séjour ou oublier la déclaration de changement d'adresse/passeport et l'Exit Permit Only (EPO) en cas de changement de sponsor.",
    ],
    leadsHeading: "Desk Immigration Responsable Bali Zero",
    leadsTeamLabel: "Bali Zero Immigration & Visa Desk",
    leadsRoleLabel: "Direction & Conformité Immigration · Kerobokan, Bali",
    leadsNote:
      "Vérifié en janvier 2027 · Sources officielles : evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), UU 6/2011 (mod. UU 63/2024), Permenkumham 22/2023 (mod. 11/2024), Loi n° 27/2026 (RPTKA, art. 62–63), ngurahrai.imigrasi.go.id.",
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
        a: "Non, le cadre RPTKA (Loi n° 27/2026) dépend du permis et de l'activité. L'E23 Working KITAS exige toujours un RPTKA approuvé ; les visas E33G Remote Worker et E33/E33E/E33F n'autorisent pas d'emploi local indonésien. Pour l'Investor KITAS (E28A), la résidence investisseur reste distincte d'un emploi opérationnel salarié soumis à vérification RPTKA. Pour la série famille E31, trois régimes s'appliquent : conjoint de citoyen indonésien (E31A) avec droit d'activité familiale (UU 6/2011 art. 61) et exemption RPTKA après 5 ans de mariage légal (UU 27/2026 art. 62(4)) ; enfant éligible de mariage mixte légal (E31C, UU 6/2011 art. 52(f) et 61) avec accès conditionnel à l'emploi local via plan spécial et approbation dédiée (UU 27/2026 art. 63) ; autres dépendants (E31B/E31E ou parents) en séjour uniquement, tout emploi local exigeant un permis de travail distinct.",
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
};

export function buildLocalizedVisaFrMetadata(locale: VisaFrLocale): Metadata {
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

export function LocalizedVisaFrPage({ locale }: { locale: VisaFrLocale }) {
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
