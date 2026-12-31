import type { Metadata } from "next";
import Link from "next/link";
import { KBLIBreadcrumb } from "@/components/kbli/KBLIBreadcrumb";
import {
  KbliCrosswalkFinder,
  type KbliCrosswalkRow,
} from "@/components/kbli/KbliCrosswalkFinder";
import {
  buildAllForeignOwnershipEntries,
  TOP_50_FOREIGN_KBLI_CODES,
} from "@/lib/kbli-foreign-index";
import { getKbliDatasetLastModified } from "@/lib/kbli-data.server";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

const ORIGIN = "https://balizero.com";
const PAGE_URL = `${ORIGIN}/kbli/2020-to-2025`;
const PAGE_TITLE = "KBLI 2020 to KBLI 2025 Crosswalk (BPS 7/2025) | Bali Zero";
const PAGE_DESCRIPTION =
  "Convert legacy KBLI 2020 codes to KBLI 2025 (55193 to 55203 Villa, 70204 to 70202 Consulting, 62019 to 62199 Software) with Indonesia's BPS crosswalk.";

export const revalidate = 86400;

export const metadata: Metadata = {
  title: { absolute: PAGE_TITLE },
  description: PAGE_DESCRIPTION,
  alternates: { canonical: PAGE_URL },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    title: PAGE_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: PAGE_TITLE }],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: PAGE_TITLE,
    description: PAGE_DESCRIPTION,
  },
};

const FAQS = [
  {
    q: "What did KBLI 2020 code 55193 (Vila) become in KBLI 2025?",
    a: "Under BPS Regulation 7/2025, legacy KBLI 2020 code 55193 (Aktivitas Vila) maps to KBLI 2025 code 55203 (Aktivitas Vila). Check /kbli/55203 for national Perpres 49/2021 UMKM restrictions, PP 28/2025 risk tier, and Bali zoning requirements before signing a lease or PT PMA deed.",
  },
  {
    q: "What happened to KBLI 2020 consulting (70204) and software (62019) codes?",
    a: "In the official BPS 2020-to-2025 concordance, legacy 70204 maps into KBLI 2025 70202 (Aktivitas Konsultansi Manajemen dan Bisnis Industri) and 62019 maps into 62199 (Aktivitas Pemrograman Komputer Lainnya YTDL). Always check each 2025 code page for OSS RBA licensing scope.",
  },
  {
    q: "Why do some renumbered KBLI 2025 codes show NOT_VERIFIED for PT PMA foreign ownership?",
    a: "Indonesia's Positive Investment List (Perpres 10/2021 jo. 49/2021) was drafted on KBLI 2020 codes. Where a 2025 code split, merged, or renumbered without an official Perpres adjudication, Bali Zero marks foreign ownership NOT_VERIFIED instead of guessing 100% open.",
  },
  {
    q: "Do existing PT PMA companies need to check their NIB and Akta against KBLI 2025?",
    a: "Yes. When adding business lines, amending deeds (Akta Perubahan), or renewing risk-based permits on oss.go.id under PP 28/2025 and BPS Regulation 7/2025, verify whether any legacy KBLI 2020 code in your NIB was renumbered, split, or subject to Bali provincial OSS restrictions.",
  },
] as const;

export default function KbliCrosswalkPage() {
  const allEntries = buildAllForeignOwnershipEntries();
  const datasetDate = getKbliDatasetLastModified().toISOString().split("T")[0];
  const topSet = new Set<string>(TOP_50_FOREIGN_KBLI_CODES);

  const changedRows: KbliCrosswalkRow[] = allEntries
    .filter((e) => e.kbli2020Ancestors.some((old) => old !== e.code))
    .map((e) => ({
      code2025: e.code,
      codes2020: e.kbli2020Ancestors,
      titleEn: e.titleEn,
      titleId: e.titleId,
      pmaStatus: `${e.pmaDisplayStatus} (${e.pmaMaxForeignDisplay})`,
      baliPosture: e.baliPosture,
    }));

  const featuredTop = changedRows.filter((r) => topSet.has(r.code2025));
  const featuredRest = changedRows.filter((r) => !topSet.has(r.code2025)).slice(0, Math.max(0, 40 - featuredTop.length));
  const featuredRows = [...featuredTop, ...featuredRest];

  const jsonLd = [
    {
      "@context": "https://schema.org",
      "@type": "Dataset",
      name: "Indonesia KBLI 2020 to KBLI 2025 Crosswalk Table (BPS Regulation 7/2025)",
      description: `Official BPS concordance mapping ${changedRows.length} changed KBLI 2025 codes from their legacy KBLI 2020 ancestors, including 55193 to 55203 (Villa), 70204 to 70202, and 62019 to 62199.`,
      url: PAGE_URL,
      license: "https://creativecommons.org/licenses/by/4.0/",
      dateModified: datasetDate,
      creator: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: ORIGIN },
    },
    {
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: ORIGIN },
        { "@type": "ListItem", position: 2, name: "KBLI Navigator", item: `${ORIGIN}/kbli` },
        { "@type": "ListItem", position: 3, name: "KBLI 2020 to 2025 Crosswalk", item: PAGE_URL },
      ],
    },
    {
      "@context": "https://schema.org",
      "@type": "FAQPage",
      mainEntity: FAQS.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
    },
  ];

  return (
    <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      {jsonLd.map((block, i) => (
        <script key={i} type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(block) }} />
      ))}
      <KBLIBreadcrumb items={[{ label: "KBLI Navigator", href: "/kbli" }, { label: "2020 → 2025 Crosswalk" }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--foreground-muted,var(--text-secondary))]">
          BPS Regulation 7/2025 · Official Concordance ({datasetDate})
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          KBLI 2020 to KBLI 2025 Crosswalk &amp; Code Conversion Table
        </h1>
        <p className="max-w-3xl text-base leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">
          Indonesia replaced KBLI 2020 with KBLI 2025 under BPS Regulation 7/2025 (aligned with ISIC Rev. 5). Out of {allEntries.length.toLocaleString("en-US")} KBLI 2025 classifications, {changedRows.length.toLocaleString("en-US")} codes carry a different KBLI 2020 ancestor — including high-search investor transitions such as <strong>55193 → 55203</strong> (Aktivitas Vila), <strong>70204 → 70202</strong> (Management Consulting), and <strong>62019 → 62199</strong> (Computer Programming). Search any legacy 2020 code below to jump directly to its KBLI 2025 PMA and Bali licensing page.
        </p>
        <div className="flex flex-wrap gap-3 text-sm">
          <Link href="/kbli/foreign-ownership-index" className="font-semibold underline underline-offset-4">Foreign Ownership Index (1,559 codes)</Link>
          <Link href="/kbli" className="underline underline-offset-4">KBLI 2025 Navigator</Link>
          <Link href="/services/company" className="underline underline-offset-4">PT PMA Setup &amp; Licensing Desk</Link>
        </div>
      </header>

      <section aria-labelledby="crosswalk-table-heading">
        <h2 id="crosswalk-table-heading" className="sr-only">Searchable KBLI 2020 to KBLI 2025 Crosswalk Table</h2>
        <KbliCrosswalkFinder featuredRows={featuredRows} allRows={changedRows} />
      </section>

      <section aria-labelledby="crosswalk-faq-heading" className="space-y-4">
        <h2 id="crosswalk-faq-heading" className="text-xl font-bold">Frequently Asked Questions: KBLI 2020 → 2025 Migration</h2>
        <div className="space-y-3">
          {FAQS.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
