import type { Metadata } from "next";
import Link from "next/link";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { PropertyDueDiligenceTool } from "./_components/PropertyDueDiligenceTool";

const PAGE_URL = "https://balizero.com/property/due-diligence-checklist";
const META_TITLE = "Bali Property Due-Diligence Checklist | Bali Zero";
const META_DESCRIPTION =
  "Run an independent 12-point Bali property & leasehold legal audit: BPN title, RDTR/LP2B zoning, PBG/SLF permits, road access, and PPAT clauses.";

export const metadata: Metadata = {
  title: { absolute: META_TITLE },
  description: META_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/property/due-diligence-checklist",
  },
  openGraph: {
    title: META_TITLE,
    description: META_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    type: "website",
    images: [{ url: "https://balizero.com/static/og-image.jpg", width: 1200, height: 630, alt: META_TITLE }],
  },
  twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: META_TITLE, description: META_DESCRIPTION },
};

const FAQS = [
  { question: "What must be checked before paying a booking deposit on a Bali villa or lease?", answer: "Never transfer a non-refundable deposit before verifying the original BPN land certificate (SHM, SHGB, or SHP), encumbrance clearance, official RDTR/LP2B zoning under Perda Bali 4/2026, notarized road access, and building permits (PBG and SLF under PP 16/2021)." },
  { question: "Are Indonesian nominee agreements legal for foreigners buying Hak Milik land?", answer: "No. Nominee structures attempting to hold freehold (Hak Milik) land for foreign nationals are prohibited and void by law under Agrarian Law UU 5/1960 Arts. 21(1) & 26(2) (the land falls to the State) and Perda Bali 4/2026; Investment Law UU 25/2007 Art. 33 separately prohibits and voids nominee agreements over PT company shares. Foreign buyers must use notarized Hak Sewa (leasehold), residential Hak Pakai, or HGB through a PT PMA." },
  { question: "What is the difference between IMB, PBG, and SLF in Bali?", answer: "Under Government Regulation PP 16/2021, the legacy IMB building permit was replaced by PBG (Persetujuan Bangunan Gedung) for construction approval and SLF (Sertifikat Laik Fungsi) for building occupancy fitness, both processed via the SIMBG government portal alongside KKPR zoning compliance." },
  { question: "Can a foreign-owned PT PMA hold land titles in Bali?", answer: "Yes. Under PP 18/2021 Art. 37, a PT PMA can hold Hak Guna Bangunan (HGB / Right to Build) for up to 80 years total on State or HPL land (30 years initial, 20 years extension, 30 years renewal, each stage subject to approval; on Hak Milik land, Art. 37(2) caps HGB at 30 years renewable by a new deed), provided its KBLI 2025 codes and spatial zoning match the intended commercial activity." },
] as const;

export default function PropertyDueDiligenceChecklistPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      { "@type": "WebApplication", name: "Bali Property & Leasehold Due-Diligence Checklist", url: PAGE_URL, applicationCategory: "BusinessApplication", operatingSystem: "Web", offers: { "@type": "Offer", price: "0", priceCurrency: "IDR" }, provider: { "@type": "Organization", name: "Bali Zero", url: "https://balizero.com" } },
      { "@type": "BreadcrumbList", itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: "https://balizero.com" },
        { "@type": "ListItem", position: 2, name: "Property", item: "https://balizero.com/property" },
        { "@type": "ListItem", position: 3, name: "Due Diligence Checklist", item: PAGE_URL },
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
          <Link href="/property" className="hover:underline">Property</Link><span>/</span>
          <span className="text-[#1a1a1a] font-medium">Due Diligence Checklist</span>
        </nav>
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-[#1a1a1a]">Bali Leasehold &amp; Property Legal Due-Diligence Checklist</h1>
        <p className="text-base leading-relaxed text-[#44403c]">
          Use this 12-point independent legal screening tool before paying a deposit on land or a villa in Bali. Select your acquisition structure (Hak Sewa leasehold, PT PMA HGB, or Hak Pakai) and zoning status to flag statutory deal-breakers under <strong>UU 5/1960</strong>, <strong>PP 18/2021</strong>, <strong>PP 16/2021 (PBG/SLF)</strong>, and <strong>Perda Bali 4/2026 (LP2B)</strong>.
        </p>
      </header>
      <PropertyDueDiligenceTool />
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
          <li><a href="https://peraturan.go.id/" target="_blank" rel="noopener noreferrer" className="underline">Peraturan.go.id — UU 5/1960 (UUPA Arts. 21(1) &amp; 26(2)), PP 18/2021 Art. 37 (HGB), UU 25/2007 Art. 33 (PT Shares)</a></li>
          <li><a href="https://jdih.baliprov.go.id/dokumen-hukum/b0de5129-0933-454f-91b7-8de70934b5d7" target="_blank" rel="noopener noreferrer" className="underline">JDIH Bali Province — Perda Bali 4/2026 (Protected Farmland / LP2B &amp; Nominee Land Prohibition)</a></li>
          <li><a href="https://tarubali.baliprov.go.id/sistem-informasi-lahan-pertanian-pangan-berkelanjutan-lp2b-provinsi-bali/" target="_blank" rel="noopener noreferrer" className="underline">Tarubali — Bali Province LP2B Protected Farmland Registry</a></li>
          <li><a href="https://simbg.pu.go.id/" target="_blank" rel="noopener noreferrer" className="underline">SIMBG Ministry of Public Works (simbg.pu.go.id) — PP 16/2021 PBG &amp; SLF</a></li>
          <li><a href="https://oss.go.id/" target="_blank" rel="noopener noreferrer" className="underline">OSS RBA Portal (oss.go.id) — KKPR Spatial Conformity &amp; KBLI 2025 Licensing</a></li>
        </ul>
        <p className="text-xs text-[#57534e]">
          Responsible desk: <Link href="/team" className="underline">Bali Zero Corporate &amp; Property Compliance Desk</Link> (Kerobokan, Bali). Bali Zero is an independent property due-diligence &amp; corporate advisory — not a law firm and not a real-estate brokerage; formal deeds are executed before an independent Indonesian PPAT/notary. Checked December 2026.
        </p>
        <div className="flex flex-wrap gap-3 pt-1 text-xs">
          <Link href="/services/property" className="underline font-medium">Independent Property Due-Diligence Service</Link>
          <Link href="/property/eligibility" className="underline font-medium">Bali Plot Zoning &amp; Buyer Eligibility Tool</Link>
          <Link href="/property/buying-property-bali-foreigners-guide" className="underline font-medium">Buying Property in Bali Guide</Link>
          <Link href="/property/land-certificates-indonesia-guide" className="underline font-medium">Indonesian Land Certificates (SHM/SHGB/SHP)</Link>
        </div>
      </section>
    </div>
  );
}
