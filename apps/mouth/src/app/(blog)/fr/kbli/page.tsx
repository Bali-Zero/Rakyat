import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getSections } from "@/lib/kbli-data";
import {
  buildForeignOwnershipIndex,
  type BaliPostureTone,
} from "@/lib/kbli-foreign-index";
import { KBLI_HUB_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

export const revalidate = 3600;

const PAGE_URL = "https://balizero.com/fr/kbli";
const META_TITLE = "Codes KBLI 2025, Villa & Restaurant Bali | Bali Zero";
const PAGE_DESCRIPTION =
  "Vérifiez les codes KBLI 2025 (BPS 7/2025), le passage 55193 → 55203 pour villas et 56101 restaurants à Bali, quotas PT PMA et risques OSS PP 28/2025.";

export const metadata: Metadata = {
  title: { absolute: META_TITLE },
  description: PAGE_DESCRIPTION,
  alternates: {
    canonical: PAGE_URL,
    languages: { ...KBLI_HUB_ALTERNATES },
  },
  openGraph: {
    title: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    locale: "fr_FR",
    type: "website",
    images: [
      { url: "/static/og-image.jpg", width: 1200, height: 630, alt: META_TITLE },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: META_TITLE,
    description: PAGE_DESCRIPTION,
  },
};

function formatBaliPostureFr(
  tone: BaliPostureTone,
  rawPosture: string,
): string {
  if (/building area under 6,000 m²/i.test(rawPosture)) {
    return "Posture prudente Bali : fermé aux PT PMA (surface bâtie inférieure à 6 000 m²)";
  }
  const byTone: Record<BaliPostureTone, string> = {
    closed: "Posture prudente Bali : fermé aux PT PMA (vérifier le périmètre OSS)",
    caution: "Posture prudente Bali : vérifier la liste OSS et le zonage",
    open: "Posture prudente Bali : hors liste fermée — vérifier KKPR et zonage",
    unverified: "Non vérifié (vérifier OSS et zonage Bali)",
  };
  return byTone[tone];
}

function formatPmaCapFr(raw: string): string {
  if (raw === "Not verified") return "Non vérifié";
  if (raw === "0% (Closed to PMA)") return "0 % (Fermé aux PMA)";
  if (raw === "Special conditions") return "Conditions spéciales";
  if (raw === "Conditions apply") return "Sous conditions";
  return raw;
}

function formatRiskFr(raw: string): string {
  return raw === "Not classified" ? "Non classifié" : raw;
}

function buildFrenchFaqs(summary: {
  totalCodes: number;
  pmaVerifiedCount: number;
  pmaUnverifiedCount: number;
}) {
  return [
    {
      q: "Que change le passage KBLI 2020 (55193) vers KBLI 2025 (55203) pour les villas à Bali ?",
      a: "Avec le Règlement BPS n° 7/2025, l'ancien code KBLI 2020 55193 (Pondok Wisata) est transféré vers KBLI 2025 55203 (Aktivitas Vila). L'exploitation de villas est réservée dans toute l'Indonésie aux coopératives et aux micro, petites et moyennes entreprises locales (UMKM) selon le Perpres 10/2021 mod. 49/2021 (Annexe II, entrée 48) : quota étranger de 0 % pour les PT PMA. Les hôtels relèvent de codes distincts (55101–55103), avec leurs propres restrictions à Bali.",
    },
    {
      q: "Quel code KBLI 2025 utiliser pour ouvrir un restaurant à Bali en PT PMA ?",
      a: "Le code principal pour les restaurants est KBLI 56101 (Restoran), ouvert à 100 % en PT PMA : aux échelles petite, moyenne et grande le risque est Menengah Tinggi et exige NIB, Sertifikat Standar, certification sanitaire SLHS, zonage KKPR et éventuelles licences alcool (SKPL/NPBBKC). Les cafés (KBLI 56303) sont fermés aux nouvelles PT PMA à Bali selon la posture provinciale prudente.",
    },
    {
      q: "Quels sont le capital libéré et le plan d'investissement par code KBLI d'une PT PMA ?",
      a: "Selon Perka BKPM 7/2026 art. 26 (modifiant BKPM 5/2025), le capital libéré minimum (Modal Disetor) est de 2,5 milliards IDR (bloqué 12 mois sur le compte bancaire de la société sous l'art. 27(1), sauf actifs, construction ou équipements) et la règle générale prévoit un plan d'investissement supérieur à 10 milliards IDR par code KBLI 5 chiffres et par site (hors terrain/bâtiment, avec exceptions sectorielles légales dont F&B agrégé par KBLI à 2 chiffres par kabupaten/kota art. 26(3)(b) et 26(4), et hébergement incluant terrain et bâtiment art. 26(5)).",
    },
    {
      q: `Pourquoi ${summary.pmaUnverifiedCount.toLocaleString("fr-FR")} codes KBLI 2025 sur ${summary.totalCodes.toLocaleString("fr-FR")} sont-ils marqués NOT_VERIFIED ?`,
      a: `La nomenclature KBLI 2025 (BPS 7/2025) est postérieure au Perpres 10/2021 mod. 49/2021 basé sur KBLI 2020. Aujourd'hui ${summary.pmaVerifiedCount.toLocaleString("fr-FR")} codes disposent d'une base réglementaire vérifiée code par code, tandis que ${summary.pmaUnverifiedCount.toLocaleString("fr-FR")} restent NOT_VERIFIED jusqu'à confirmation officielle, sans jamais supposer 100 % ou 0 %.`,
    },
  ] as const;
}

export default function FrenchKbliHubPage() {
  const { summary, entries } = buildForeignOwnershipIndex();
  const sections = getSections().filter((s) => s.codeCount > 0);
  const faqs = buildFrenchFaqs(summary);

  const datasetJsonLd = {
    "@context": "https://schema.org",
    "@type": "Dataset",
    name: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    inLanguage: "fr",
    license: "https://creativecommons.org/licenses/by/4.0/",
    dateModified: summary.datasetLastModified,
    creator: {
      "@type": "Organization",
      name: "PT BAYU BALI NOL (trading as Bali Zero)",
      url: "https://balizero.com",
    },
    distribution: [
      {
        "@type": "DataDownload",
        encodingFormat: "application/json",
        contentUrl: "https://balizero.com/open-data/kbli-2025.json",
      },
      {
        "@type": "DataDownload",
        encodingFormat: "text/csv",
        contentUrl: "https://balizero.com/open-data/kbli-2025.csv",
      },
    ],
  };

  const faqJsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: faqs.map((item) => ({
      "@type": "Question",
      name: item.q,
      acceptedAnswer: { "@type": "Answer", text: item.a },
    })),
  };

  const kpis = [
    {
      label: "Codes KBLI 2025 Totaux",
      value: summary.totalCodes.toLocaleString("fr-FR"),
    },
    {
      label: "PMA Vérifiés",
      value: summary.pmaVerifiedCount.toLocaleString("fr-FR"),
    },
    {
      label: "Non Vérifiés",
      value: summary.pmaUnverifiedCount.toLocaleString("fr-FR"),
    },
    {
      label: "Fermés à Bali",
      value: summary.baliClosedCount.toLocaleString("fr-FR"),
    },
  ];

  return (
    <article
      lang="fr"
      className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14 space-y-10"
    >
      <ContentLangSync locale="fr" />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(datasetJsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }}
      />
      <BreadcrumbJsonLd
        items={[
          { name: "Accueil Français", url: "https://balizero.com/fr" },
          { name: "Codes KBLI 2025 & PT PMA", url: PAGE_URL },
        ]}
      />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">
          KBLI 2025 · Règlement BPS 7/2025 · Perpres 10/2021 mod. 49/2021 · PP
          28/2025
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          Codes KBLI 2025 à Bali : Villas (55193 → 55203), Restaurants (56101)
          et Quotas PT PMA
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">
          Consultez les{" "}
          <strong>
            {summary.totalCodes.toLocaleString("fr-FR")} codes KBLI 2025
          </strong>
          , la correspondance BPS 2020→2025 (dont{" "}
          <strong>55193 → 55203</strong> pour villas et{" "}
          <strong>56101</strong> restaurants), le plafond de détention étrangère
          PT PMA, le niveau de risque OSS RBA (PP 28/2025) et la posture
          réglementaire à Bali.
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <Link
            href="/kbli/foreign-ownership-index"
            className="rounded-xl bg-[#1a1a1a] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90"
          >
            Rechercher les {summary.totalCodes.toLocaleString("fr-FR")} codes
            (EN) →
          </Link>
          <Link
            href="/kbli/2020-to-2025"
            className="text-sm font-medium underline underline-offset-4"
          >
            Table KBLI 2020 → 2025 (55193 → 55203)
          </Link>
          <Link
            href="/business/pt-pma-cost-calculator"
            className="text-sm font-medium underline underline-offset-4"
          >
            Calculateur Capital PT PMA
          </Link>
          <Link
            href="/services/company"
            className="text-sm font-medium underline underline-offset-4"
          >
            Service PT PMA
          </Link>
        </div>
      </header>

      <section
        aria-label="Synthèse KBLI 2025"
        className="grid grid-cols-2 gap-3 sm:grid-cols-4"
      >
        {kpis.map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-xl border border-[var(--border-default)] p-4"
          >
            <p className="text-xs text-[var(--text-secondary)]">{kpi.label}</p>
            <p className="mt-1 text-2xl font-extrabold">{kpi.value}</p>
          </div>
        ))}
      </section>

      <section aria-labelledby="fr-kbli-table" className="space-y-3">
        <h2 id="fr-kbli-table" className="text-xl font-bold">
          50 Codes KBLI 2025 Clés pour Investisseurs à Bali
        </h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                <th scope="col" className="px-3 py-3 font-semibold">
                  Code
                </th>
                <th scope="col" className="px-3 py-3 font-semibold">
                  Classification (BPS 2025)
                </th>
                <th scope="col" className="px-3 py-3 font-semibold">
                  Statut PMA
                </th>
                <th scope="col" className="px-3 py-3 font-semibold">
                  Risque PP 28/2025
                </th>
                <th scope="col" className="px-3 py-3 font-semibold">
                  Posture Bali
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {entries.map((entry) => (
                <tr key={entry.code}>
                  <th
                    scope="row"
                    className="px-3 py-2.5 font-mono font-bold whitespace-nowrap"
                  >
                    <Link
                      href={`/kbli/${entry.code}`}
                      className="underline underline-offset-4"
                    >
                      {entry.code}
                    </Link>
                  </th>
                  <td className="px-3 py-2.5">
                    <div lang="en" className="font-medium">
                      {entry.titleEn}
                    </div>
                    <div
                      lang="id"
                      className="text-xs text-[var(--text-secondary)]"
                    >
                      {entry.titleId}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    {entry.pmaDisplayStatus} (
                    {formatPmaCapFr(entry.pmaMaxForeignDisplay)})
                  </td>
                  <td className="px-3 py-2.5">
                    {formatRiskFr(entry.riskTiers)}
                  </td>
                  <td className="px-3 py-2.5 text-xs">
                    {formatBaliPostureFr(entry.baliTone, entry.baliPosture)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="fr-sectors-heading" className="space-y-3">
        <h2 id="fr-sectors-heading" className="text-xl font-bold">
          Explorer les {sections.length} Secteurs Économiques KBLI 2025
        </h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {sections.map((s) => (
            <Link
              key={s.id}
              href={`/kbli/sectors/${s.id}`}
              className="rounded-xl border border-[var(--border-default)] p-3.5 text-sm hover:opacity-80"
            >
              <span className="font-mono font-bold">Secteur {s.id}</span> ·{" "}
              <span lang="en">{s.nameEn}</span>{" "}
              <span className="text-xs text-[var(--text-secondary)]">
                ({s.codeCount} codes)
              </span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="fr-faq-heading" className="space-y-4">
        <h2 id="fr-faq-heading" className="text-xl font-bold">
          Questions Fréquentes sur les Codes KBLI 2025 à Bali
        </h2>
        <div className="space-y-3">
          {faqs.map((item) => (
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
        aria-label="Sources officielles, guides KBLI et Open Data"
        className="rounded-xl border border-[var(--border-default)] p-5 text-sm space-y-2"
      >
        <p className="font-semibold">
          Sources Officielles, Desk Responsable &amp; Guides en Français
        </p>
        <p className="text-xs text-[var(--text-secondary)]">
          Sources :{" "}
          <a
            href="https://www.bps.go.id/"
            target="_blank"
            rel="noopener noreferrer"
            className="underline"
          >
            BPS (Règl. 7/2025)
          </a>{" "}
          ·{" "}
          <a
            href="https://oss.go.id/"
            target="_blank"
            rel="noopener noreferrer"
            className="underline"
          >
            OSS RBA (PP 28/2025)
          </a>{" "}
          ·{" "}
          <a
            href="https://peraturan.bpk.go.id/Download/426840/Perka%20BKPM%20No%207%20Tahun%202026.pdf"
            target="_blank"
            rel="noopener noreferrer"
            className="underline"
          >
            Perka BKPM 7/2026 art. 26
          </a>
          . Supervision :{" "}
          <Link href="/team" className="underline">
            Pôle Corporate &amp; Licences Bali Zero
          </Link>{" "}
          (Kerobokan, Bali).
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li>
            <Link
              href="/fr/business/bali-oss-restrictions-pma-kbli-before-lease"
              className="underline underline-offset-4"
            >
              Restrictions OSS KBLI à Bali avant de signer un bail
            </Link>
          </li>
          <li>
            <Link
              href="/fr/business/bali-pt-pma-incorporation-opening-day-timeline"
              className="underline underline-offset-4"
            >
              Calendrier de création d&apos;une PT PMA à Bali jusqu&apos;à
              l&apos;ouverture
            </Link>
          </li>
          <li>
            <a
              href="/open-data/kbli-2025.json"
              className="underline underline-offset-4"
            >
              Dataset JSON
            </a>{" "}
            ·{" "}
            <a
              href="/open-data/kbli-2025.csv"
              className="underline underline-offset-4"
            >
              CSV
            </a>{" "}
            ·{" "}
            <Link href="/fr" className="underline underline-offset-4">
              Accueil Bali Zero Français
            </Link>
          </li>
        </ul>
      </nav>
    </article>
  );
}
