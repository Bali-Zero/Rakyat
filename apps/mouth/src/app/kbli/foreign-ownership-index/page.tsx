import type { Metadata } from "next";
import { KBLIBreadcrumb } from "@/components/kbli/KBLIBreadcrumb";
import { ForeignOwnershipFinder } from "@/components/kbli/ForeignOwnershipFinder";
import {
  buildAllForeignOwnershipEntries,
  buildForeignOwnershipIndex,
  toFinderRow,
} from "@/lib/kbli-foreign-index";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { KBLI_HUB_ALTERNATES } from "@/lib/seo/hreflang-alternates";

const PAGE_URL = "https://balizero.com/kbli/foreign-ownership-index";
const OG_IMAGE_URL = "/static/og-image.jpg";
const PAGE_TITLE =
  "Indonesia KBLI 2025 & Bali Foreign Ownership Index (2026–2027)";

export async function generateMetadata(): Promise<Metadata> {
  const { summary } = buildForeignOwnershipIndex();
  const description = `Search all ${summary.totalCodes.toLocaleString("en-US")} KBLI 2025 codes & BPS 2020 crosswalk: PT PMA foreign-ownership basis (${summary.pmaVerifiedCount.toLocaleString("en-US")} verified, ${summary.pmaUnverifiedCount.toLocaleString("en-US")} NOT_VERIFIED), PP 28/2025 risk tiers, and Bali posture.`;

  return {
    title: PAGE_TITLE,
    description,
    alternates: {
      canonical: PAGE_URL,
      languages: { ...KBLI_HUB_ALTERNATES },
    },
    openGraph: {
      title: PAGE_TITLE,
      description,
      url: PAGE_URL,
      siteName: "Bali Zero",
      type: "website",
      images: [
        {
          url: OG_IMAGE_URL,
          width: 1200,
          height: 630,
          alt: "Indonesia KBLI 2025 & Bali Foreign Ownership Index — Bali Zero",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      site: "@balizero",
      creator: "@balizero",
      title: PAGE_TITLE,
      description,
    },
  };
}

function buildFaqs(summary: {
  totalCodes: number;
  pmaVerifiedCount: number;
  pmaUnverifiedCount: number;
}) {
  return [
    {
      question: "How do BKPM 5/2025 and 7/2026 treat Rp 2.5B paid-up capital vs >Rp 10B investment?",
      answer:
        "Under Permeninvest/BKPM 5/2025 and 7/2026, a PT PMA generally requires at least Rp 2.5 billion in paid-up capital at formation, while the >Rp 10 billion total investment commitment (excluding land and buildings unless sector rules specify otherwise) applies per 5-digit KBLI code per project location.",
    },
    {
      question: "Why does the Bali column show conservative Bali posture alongside national PMA status?",
      answer:
        "National PMA openness does not guarantee Bali OSS registrability. Alongside national Koperasi/UMKM reservations under Perpres 49/2021 Lampiran II (such as 55203 Villa Rental at 0% for PT PMA nationwide), Bali enforces an applied 18-sector provincial closure posture (with scope qualifiers such as building area under 6,000 m² on hotels) and KKPR land-zoning checks pending address-level OSS verification.",
    },
    {
      question: "How do PP 28/2025 risk tiers determine OSS licensing requirements?",
      answer:
        "PP 28/2025 assigns risk tiers per KBLI code and business scale (PT PMA operates at Usaha Besar scale): Rendah requires NIB, Menengah Rendah and Menengah Tinggi require NIB plus Sertifikat Standar, and Tinggi requires NIB plus full Izin. Multi-scale codes list every distinct tier rather than guessing one.",
    },
    {
      question: `Why are ${summary.pmaUnverifiedCount.toLocaleString("en-US")} of ${summary.totalCodes.toLocaleString("en-US")} KBLI 2025 codes marked NOT_VERIFIED?`,
      answer:
        `KBLI 2025 was issued after Perpres 10/2021 jo. 49/2021 (which used KBLI 2020 codes). Only ${summary.pmaVerifiedCount.toLocaleString("en-US")} of ${summary.totalCodes.toLocaleString("en-US")} codes currently carry a per-code official legal basis and source vintage; the remaining ${summary.pmaUnverifiedCount.toLocaleString("en-US")} codes await official crosswalk adjudication and are marked NOT_VERIFIED instead of fabricating a 100% open status.`,
    },
  ];
}

export default function ForeignOwnershipIndexPage() {
  const { summary, entries } = buildForeignOwnershipIndex();
  const allEntries = buildAllForeignOwnershipEntries();
  const featuredRows = entries.map(toFinderRow);
  const allRows = allEntries.map(toFinderRow);
  const topVerifiedCount = entries.filter((e) => e.pmaDisplayStatus !== "NOT_VERIFIED").length;
  const faqs = buildFaqs(summary);

  const jsonLdBlocks = [
    {
      "@context": "https://schema.org",
      "@type": "Dataset",
      name: "Indonesia KBLI 2025 & Bali Foreign Ownership Index (2026–2027)",
      description: `KBLI 2025 PT PMA foreign-ownership basis (${summary.pmaVerifiedCount.toLocaleString("en-US")} verified, ${summary.pmaUnverifiedCount.toLocaleString("en-US")} marked NOT_VERIFIED), PP 28/2025 risk tiers, and conservative Bali posture across ${summary.totalCodes.toLocaleString("en-US")} official Indonesian business classifications.`,
      url: PAGE_URL,
      license: "https://creativecommons.org/licenses/by/4.0/",
      dateModified: summary.datasetLastModified,
      creator: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: "https://balizero.com" },
      distribution: [
        { "@type": "DataDownload", encodingFormat: "application/json", contentUrl: "https://balizero.com/open-data/kbli-2025.json" },
        { "@type": "DataDownload", encodingFormat: "text/csv", contentUrl: "https://balizero.com/open-data/kbli-2025.csv" },
      ],
    },
    {
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: "https://balizero.com" },
        { "@type": "ListItem", position: 2, name: "KBLI Navigator", item: "https://balizero.com/kbli" },
        { "@type": "ListItem", position: 3, name: "Foreign Ownership Index", item: PAGE_URL },
      ],
    },
    {
      "@context": "https://schema.org",
      "@type": "FAQPage",
      mainEntity: faqs.map((item) => ({
        "@type": "Question",
        name: item.question,
        acceptedAnswer: { "@type": "Answer", text: item.answer },
      })),
    },
  ];

  const kpis = [
    { label: "Canonical KBLI 2025", value: summary.totalCodes.toLocaleString("en-US") },
    { label: "PMA Verified", value: summary.pmaVerifiedCount.toLocaleString("en-US") },
    { label: "Not Verified (Honest Gap)", value: summary.pmaUnverifiedCount.toLocaleString("en-US") },
    { label: "OSS-Scoped Codes", value: summary.ossScopedCount.toLocaleString("en-US") },
    { label: "Bali L4 Blocked", value: summary.baliClosedCount.toLocaleString("en-US") },
    { label: "Bali Caution / Scope", value: summary.baliRestrictedCount.toLocaleString("en-US") },
  ];

  return (
    <div className="space-y-10">
      {jsonLdBlocks.map((schema) => (
        <script key={schema["@type"]} type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }} />
      ))}
      <KBLIBreadcrumb items={[{ label: "Home", href: "/" }, { label: "KBLI Navigator", href: "/kbli" }, { label: "Foreign Ownership Index" }]} />
      <header className="rounded-2xl border border-[var(--kbli-border)] bg-[var(--kbli-ink)] p-6 sm:p-10 text-[#fffcf7]">
        <div className="h-1 w-20 rounded-full bg-[#D01033] mb-4" aria-hidden="true" />
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-[#fffcf7]">
          Indonesia KBLI 2025 &amp; Bali Foreign Ownership Index (2026–2027)
        </h1>
        <p className="mt-3 max-w-3xl text-sm sm:text-base text-[#eae3d8]">
          KBLI 2025 PT PMA basis ({summary.pmaVerifiedCount.toLocaleString("en-US")} verified with official legal basis and {summary.pmaUnverifiedCount.toLocaleString("en-US")} marked NOT_VERIFIED across {summary.totalCodes.toLocaleString("en-US")} codes; {topVerifiedCount} of {entries.length} featured codes verified), PP 28/2025 risk tiers, and conservative Bali posture. Dataset vintage: {summary.datasetLastModified}. Licensed under CC-BY 4.0 by PT BAYU BALI NOL (Bali Zero).
        </p>
        <div className="mt-5 flex flex-wrap gap-3 text-xs font-medium">
          <a href="/open-data/kbli-2025.json" className="rounded-lg border border-[#fffcf7]/30 px-3 py-2 hover:bg-[#fffcf7]/10">Download JSON (CC-BY 4.0)</a>
          <a href="/open-data/kbli-2025.csv" className="rounded-lg border border-[#fffcf7]/30 px-3 py-2 hover:bg-[#fffcf7]/10">Download CSV (CC-BY 4.0)</a>
          <a href="/llms-kbli.txt" className="rounded-lg border border-[#fffcf7]/30 px-3 py-2 hover:bg-[#fffcf7]/10">AI Corpus (/llms-kbli.txt)</a>
        </div>
      </header>
      <section aria-label="Canonical Dataset Summary" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-[var(--kbli-border)] bg-[var(--kbli-bg-card)] p-4">
            <div className="text-2xl font-bold text-[var(--kbli-text-primary)]">{kpi.value}</div>
            <div className="mt-1 text-xs text-[var(--kbli-text-muted)]">{kpi.label}</div>
          </div>
        ))}
      </section>
      <ForeignOwnershipFinder
        featuredEntries={featuredRows}
        allEntries={allRows}
      />
      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-2xl font-bold text-[var(--kbli-text-primary)]">Frequently Asked Questions</h2>
        <div className="grid gap-4 md:grid-cols-2">
          {faqs.map((item) => (
            <article key={item.question} className="rounded-xl border border-[var(--kbli-border)] bg-[var(--kbli-bg-card)] p-5">
              <h3 className="text-base font-semibold text-[var(--kbli-text-primary)]">{item.question}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--kbli-text-muted)]">{item.answer}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
