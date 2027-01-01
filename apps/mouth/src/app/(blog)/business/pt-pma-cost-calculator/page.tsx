import type { Metadata } from "next";
import Link from "next/link";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { PtPmaCostCalculator } from "./_components/PtPmaCostCalculator";
import {
  formatIdr, getLivePtPmaFeeCatalog,
  STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR, STATUTORY_INVESTOR_KITAS_SHARES_IDR,
  STATUTORY_PAID_UP_CAPITAL_IDR,
} from "@/lib/business/pt-pma-cost-planner";

const PAGE_URL = "https://balizero.com/business/pt-pma-cost-calculator";
const META_TITLE = "PT PMA Setup Cost Calculator Indonesia | Bali Zero";
const META_DESCRIPTION = "Estimate PT PMA setup fees, Investor KITAS, monthly compliance, and BKPM paid-up capital lock-in rules in Indonesia with live Bali Zero pricing.";

export const metadata: Metadata = {
  title: { absolute: META_TITLE },
  description: META_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/business/pt-pma-cost-calculator",
  },
  openGraph: {
    title: META_TITLE, description: META_DESCRIPTION, url: PAGE_URL, siteName: "Bali Zero", type: "website",
    images: [{ url: "https://balizero.com/static/og-image.jpg", width: 1200, height: 630, alt: META_TITLE }],
  },
  twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: META_TITLE, description: META_DESCRIPTION },
};

const FAQS = [
  { question: "Is the IDR 2.5 billion PT PMA paid-up capital a setup fee?", answer: "No. Paid-up capital (Modal Disetor) of at least IDR 2.5 billion under Perka BKPM 7/2026 Art. 26(11) belongs to your PT PMA in the company's own bank account. Under Art. 27(1), it cannot be transferred out for at least 12 months except for purchasing capital assets, constructing buildings, or procuring machinery and equipment." },
  { question: "What is the PT PMA investment plan requirement per KBLI code?", answer: "The general rule under Perka BKPM 7/2026 Art. 26 (amending BKPM Regulation 5/2025) is an investment plan exceeding IDR 10 billion per 5-digit KBLI code per project location excluding land and building, with statutory sector exceptions for food and beverage, wholesale, construction, and specified property or accommodation activities." },
  { question: "Does PT PMA incorporation include an Investor KITAS (E28A)?", answer: "No, company incorporation and residency visas are separate filings. Once the PT PMA deed and OSS NIB are issued, qualifying foreign shareholders who hold at least IDR 10 billion each in paid-up shares of the sponsoring PT PMA can apply for a 2-year Investor KITAS (E28A) offshore or onshore." },
  { question: "What ongoing tax and LKPM filings apply in Year 1?", answer: "Every PT PMA must submit quarterly LKPM investment reports through oss.go.id and file corporate tax returns via DJP CoreTax. Monthly bundled packages start from Tier 0–50 (up to 50 transactions/month, including LKPM and Annual Tax report), while standalone quarterly LKPM and operational SPT Badan are quoted by company scope." },
] as const;

export default function PtPmaCostCalculatorPage() {
  const prices = getLivePtPmaFeeCatalog();
  const rows = [
    ["PT PMA Establishment", formatIdr(prices.ptPmaSetup), "One-time notary, AHU, OSS & agency service fee"],
    ["Virtual Office (1 year)", formatIdr(prices.virtualOffice), "Annual registered address provider (optional)"],
    ["Investor KITAS E28A (2 yrs)", `${formatIdr(prices.investorKitasOffshore)} (offshore) / ${formatIdr(prices.investorKitasOnshore)} (onshore)`, "Immigration visa & agency processing fee"],
    ["Monthly Tax Bundled (incl. LKPM & Annual)", `From ${formatIdr(prices.monthlyTaxBundledFloor)} / month`, "Bali Zero monthly compliance (Tier 0–50 floor)"],
    ["Standalone Quarterly LKPM / Operational SPT", "Contact for quote", "Confirmed by transaction volume and filing scope"],
    ["Paid-Up Capital (Modal Disetor)", `Min. ${formatIdr(STATUTORY_PAID_UP_CAPITAL_IDR)} (${formatIdr(STATUTORY_INVESTOR_KITAS_SHARES_IDR)}/holder for E28A)`, "Your PT PMA bank account (12-month lock-in, Art. 27(1))"],
    ["Investment Plan (Rencana Penanaman Modal)", `Over ${formatIdr(STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR)} / KBLI / location`, "Your PT PMA commitment (Art. 26 sector exceptions apply)"],
  ] as const;

  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      { "@type": "WebApplication", name: "Indonesia PT PMA Year-1 Cost & Capital Calculator", url: PAGE_URL, applicationCategory: "BusinessApplication", operatingSystem: "Web", offers: { "@type": "Offer", price: "0", priceCurrency: "IDR" }, provider: { "@type": "Organization", name: "Bali Zero", url: "https://balizero.com" } },
      { "@type": "BreadcrumbList", itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: "https://balizero.com" },
        { "@type": "ListItem", position: 2, name: "Business", item: "https://balizero.com/business" },
        { "@type": "ListItem", position: 3, name: "PT PMA Cost Calculator", item: PAGE_URL },
      ] },
      { "@type": "FAQPage", mainEntity: FAQS.map((f) => ({ "@type": "Question", name: f.question, acceptedAnswer: { "@type": "Answer", text: f.answer } })) },
    ],
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:py-14 space-y-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(jsonLd) }} />
      <header className="space-y-4">
        <nav aria-label="Breadcrumb" className="text-xs text-[#57534e] flex gap-2">
          <Link href="/" className="hover:underline">Home</Link><span>/</span>
          <Link href="/business" className="hover:underline">Business</Link><span>/</span>
          <span className="text-[#1a1a1a] font-medium">PT PMA Cost Calculator</span>
        </nav>
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-[#1a1a1a]">PT PMA Setup Cost &amp; Capital Calculator (Indonesia)</h1>
        <p className="text-base leading-relaxed text-[#44403c]">
          Setting up a foreign-owned PT PMA in Bali or Indonesia involves two separate numbers: <strong>service fees</strong> starting at <strong>{formatIdr(prices.ptPmaSetup)}</strong> for incorporation (live Bali Zero catalog), and <strong>statutory company paid-up capital</strong> of at least <strong>{formatIdr(STATUTORY_PAID_UP_CAPITAL_IDR)}</strong> under Perka BKPM 7/2026 Art. 26(11) — locked for 12 months under Art. 27(1) except for capital assets, buildings, or equipment (and <strong>{formatIdr(STATUTORY_INVESTOR_KITAS_SHARES_IDR)}</strong> per shareholder applying for an Investor KITAS E28A).
        </p>
      </header>
      <PtPmaCostCalculator />
      <section className="space-y-3">
        <h2 className="text-xl font-bold text-[#1a1a1a]">PT PMA Fees vs. Statutory Capital at a Glance</h2>
        <div className="overflow-x-auto rounded-xl border border-[#e5e2dc] bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-[#f5f3ee]"><tr><th className="px-4 py-2.5 font-semibold">Component</th><th className="px-4 py-2.5 font-semibold">Live Figure / Rule</th><th className="px-4 py-2.5 font-semibold">Who Keeps the Money?</th></tr></thead>
            <tbody className="divide-y divide-[#e5e2dc]">
              {rows.map(([c, fig, who]) => (<tr key={c}><td className="px-4 py-2.5 font-medium">{c}</td><td className="px-4 py-2.5">{fig}</td><td className="px-4 py-2.5">{who}</td></tr>))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="space-y-4">
        <h2 className="text-xl font-bold text-[#1a1a1a]">Frequently Asked Questions</h2>
        <div className="space-y-3">
          {FAQS.map((faq) => (
            <div key={faq.question} className="rounded-xl border border-[#e5e2dc] bg-white p-5 space-y-1.5">
              <h3 className="font-semibold text-[#1a1a1a]">{faq.question}</h3>
              <p className="text-sm leading-relaxed text-[#44403c]">{faq.answer}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="rounded-xl border border-[#e5e2dc] bg-[#faf8f4] p-5 space-y-3 text-sm">
        <h2 className="font-semibold text-[#1a1a1a]">Official Sources &amp; Responsible Desk</h2>
        <ul className="list-disc pl-5 space-y-1 text-[#44403c]">
          <li><a href="https://peraturan.bpk.go.id/Download/426840/Perka%20BKPM%20No%207%20Tahun%202026.pdf" target="_blank" rel="noopener noreferrer" className="underline">BPK JDIH — Perka BKPM No. 7 Tahun 2026 Art. 26 &amp; Art. 27(1) (amending BKPM Reg 5/2025)</a></li>
          <li><a href="https://oss.go.id/" target="_blank" rel="noopener noreferrer" className="underline">OSS RBA Portal (oss.go.id) — PP 28/2025 Risk-Based Licensing &amp; LKPM</a></li>
          <li><a href="https://www.bps.go.id/" target="_blank" rel="noopener noreferrer" className="underline">BPS Statistics Indonesia — BPS Regulation 7/2025 (KBLI 2025)</a></li>
          <li><a href="https://pajak.go.id/" target="_blank" rel="noopener noreferrer" className="underline">Directorate General of Taxes (pajak.go.id) — DJP CoreTax &amp; SPT Badan</a></li>
        </ul>
        <p className="text-xs text-[#57534e]">
          Responsible desk: <Link href="/team" className="underline">Adit (Director)</Link>, <Link href="/team" className="underline">Dian Purnomo (Corporate Manager)</Link>, and <Link href="/team" className="underline">Ari (Tax)</Link>. Pricing synced from live catalog; statutory rules checked December 2026.
        </p>
        <div className="flex flex-wrap gap-3 pt-1 text-xs">
          <Link href="/services/company" className="underline font-medium">PT PMA Setup Service</Link>
          <Link href="/kbli/foreign-ownership-index" className="underline font-medium">KBLI 2025 Foreign Ownership Index</Link>
          <Link href="/services/visa" className="underline font-medium">Investor KITAS E28A Service</Link>
          <Link href="/services/tax" className="underline font-medium">PT PMA Tax &amp; LKPM Service</Link>
        </div>
      </section>
    </div>
  );
}
