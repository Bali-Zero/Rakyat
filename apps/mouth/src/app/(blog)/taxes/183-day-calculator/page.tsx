import type { Metadata } from "next";
import Link from "next/link";
import { BreadcrumbJsonLd } from "@/components/seo";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { TaxResidencyCalculator } from "./_components/TaxResidencyCalculator";

export const revalidate = 3600;

const PAGE_URL = "https://balizero.com/taxes/183-day-calculator";
const PAGE_TITLE = "Indonesia 183-Day Tax Residency Calculator (UU PPh & PER-23/PJ/2025)";
const PAGE_DESCRIPTION =
  "Calculate your rolling 12-month Indonesia stay days against the >183-day SPDN threshold under UU PPh Pasal 2(3)(a), PMK 18/2021, and PER-23/PJ/2025.";

export const metadata: Metadata = {
  title: PAGE_TITLE,
  description: PAGE_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/taxes/183-day-calculator",
  },
  openGraph: {
    title: `${PAGE_TITLE} | Bali Zero`,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    type: "website",
    images: [{ url: "/static/og-image.jpg", width: 1024, height: 1024, alt: "Indonesia 183-Day Tax Residency Calculator — Bali Zero" }],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: `${PAGE_TITLE} | Bali Zero`,
    description: PAGE_DESCRIPTION,
  },
};

const FAQS = [
  {
    q: "Does Indonesia's 183-day rule reset on January 1 each calendar year?",
    a: "No. Under UU PPh Pasal 2 ayat (3) huruf a (as amended by UU 7/2021 HPP and UU 6/2023 Cipta Kerja), presence is counted across any rolling 12-month period starting from arrival — not a calendar year. Two separate stays split across December and January can cross Day 184 inside one 12-month window.",
  },
  {
    q: "Does exactly 183 days in Indonesia make me a domestic tax resident (SPDN)?",
    a: "No by physical presence alone. The statutory threshold is strictly more than 183 days (lebih dari 183 hari), meaning Day 184 triggers SPDN presence status. However, holding a KITAS/KITAP or maintaining a permanent home in Indonesia can still trigger SPDN under domicile or intention-to-reside criteria.",
  },
  {
    q: "Can a KITAS holder with fewer than 184 days still be an Indonesian tax resident?",
    a: "Yes. Under UU PPh Pasal 2(3)(a), PMK 18/PMK.03/2021, and PER-23/PJ/2025, an individual who resides or intends to reside in Indonesia — evidenced by a KITAS/KITAP, long-term residential lease, or center of vital interests — can qualify as SPDN even below 184 days unless a Double Tax Agreement (P3B) tie-breaker applies.",
  },
  {
    q: "How do Double Tax Agreements (P3B) and PMK 18/2021 affect foreign income?",
    a: "If you are dual-resident, an applicable Double Tax Agreement (P3B) tie-breaker can resolve treaty residency using a valid Certificate of Domicile (SKD / DGT). Separately, qualified foreign citizens with specific skills under PMK 18/PMK.03/2021 may elect Indonesian-source-only taxation for their first four years as SPDN subject to DJP approval.",
  },
] as const;

export default function TaxResidency183Page() {
  const webAppJsonLd = {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    name: PAGE_TITLE,
    url: PAGE_URL,
    applicationCategory: "FinanceApplication",
    operatingSystem: "Any",
    isAccessibleForFree: true,
    description: PAGE_DESCRIPTION,
    provider: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: "https://balizero.com" },
  };
  const faqJsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQS.map((item) => ({
      "@type": "Question",
      name: item.q,
      acceptedAnswer: { "@type": "Answer", text: item.a },
    })),
  };

  return (
    <article className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(webAppJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: "Home", url: "https://balizero.com" }, { name: "Taxes", url: "https://balizero.com/taxes" }, { name: "183-Day Tax Residency Calculator", url: PAGE_URL }]} />
      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--foreground-muted,var(--text-secondary))]">Indonesia Tax Desk · UU PPh Pasal 2(3)(a) &amp; PER-23/PJ/2025</p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">Indonesia 183-Day Tax Residency Calculator</h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">
          Under Indonesia&apos;s Income Tax Law (UU PPh Pasal 2 ayat 3 huruf a, amended by UU 7/2021 and UU 6/2023) and PER-23/PJ/2025, an individual becomes a domestic tax resident (SPDN) by staying <strong>more than 183 days</strong> (Day 184+) in any <strong>rolling 12-month period</strong>, or earlier by residing or intending to reside in Indonesia.
        </p>
      </header>
      <TaxResidencyCalculator />
      <section aria-labelledby="comparison-heading" className="space-y-3">
        <h2 id="comparison-heading" className="text-xl font-bold">SPDN vs SPLN vs PMK 18/2021 4-Year Territorial Regime</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)]"><th scope="col" className="px-4 py-3 font-semibold">Tax Status</th><th scope="col" className="px-4 py-3 font-semibold">Trigger</th><th scope="col" className="px-4 py-3 font-semibold">Scope &amp; Filing</th></tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              <tr><th scope="row" className="px-4 py-3 font-semibold">SPDN (Domestic Resident)</th><td className="px-4 py-3">&gt;183 days in any rolling 12 months, or domicile/intention in Indonesia</td><td className="px-4 py-3">Worldwide income (subject to P3B treaties); NPWP &amp; annual CoreTax SPT</td></tr>
              <tr><th scope="row" className="px-4 py-3 font-semibold">SPLN (Non-Resident)</th><td className="px-4 py-3">&le;183 days in any 12 months and no domicile/intention in Indonesia</td><td className="px-4 py-3">Indonesian-source income only (typically PPh 26 withholding or treaty rate)</td></tr>
              <tr><th scope="row" className="px-4 py-3 font-semibold">Qualified Expat (PMK 18/2021)</th><td className="px-4 py-3">SPDN with listed specific skills + approved DJP application</td><td className="px-4 py-3">Indonesian-source income only for the first 4 tax years as SPDN</td></tr>
            </tbody>
          </table>
        </div>
      </section>
      <section aria-labelledby="sources-leads-heading" className="rounded-xl border border-[var(--border)] p-5 space-y-2 text-sm">
        <h2 id="sources-leads-heading" className="text-base font-bold">Responsible Tax Desk &amp; Official Sources</h2>
        <p><Link href="/team" className="font-semibold underline underline-offset-4">Ari</Link> (Tax Responsible) · <Link href="/team" className="font-semibold underline underline-offset-4">Zainal Abidin</Link> (CEO &amp; Founder)</p>
        <p className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">
          Verified December 2026 · <a href="https://www.pajak.go.id/" target="_blank" rel="noopener noreferrer" className="underline">DJP CoreTax (pajak.go.id)</a> (PER-23/PJ/2025) · <a href="https://peraturan.go.id/" target="_blank" rel="noopener noreferrer" className="underline">peraturan.go.id</a> (UU PPh Pasal 2(3)(a), PMK 18/2021).
        </p>
      </section>
      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">Frequently Asked Questions</h2>
        <div className="space-y-3">
          {FAQS.map((item) => (<div key={item.q} className="rounded-xl border border-[var(--border)] p-4"><h3 className="text-base font-semibold">{item.q}</h3><p className="mt-1.5 text-sm leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">{item.a}</p></div>))}
        </div>
      </section>
      <nav aria-label="Related Indonesia Tax Guides" className="rounded-xl border border-[var(--border)] p-5 space-y-2 text-sm">
        <p className="font-semibold">Next Steps &amp; Official-Source Guides</p>
        <ul className="list-disc pl-5 space-y-1">
          <li><Link href="/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026" className="underline underline-offset-4">Indonesia&apos;s 183-Day Tax Residency Rule: What Expats Get Wrong (2026 Guide)</Link></li>
          <li><Link href="/taxes/double-tax-agreement-claiming-benefits" className="underline underline-offset-4">Double Tax Agreements (P3B) &amp; Claiming Treaty Benefits</Link></li>
          <li><Link href="/taxes/gap" className="underline underline-offset-4">PT PMA Tax Gap Analysis</Link> · <Link href="/services/tax" className="underline underline-offset-4">Bali Zero Tax &amp; CoreTax Advisory Desk</Link></li>
        </ul>
      </nav>
    </article>
  );
}
