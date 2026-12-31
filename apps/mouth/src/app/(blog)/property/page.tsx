import type { Metadata } from "next";
import Link from "next/link";
import { BreadcrumbJsonLd } from "@/components/seo";
import { ServiceVideoBriefings } from "@/components/video/ServiceVideoBriefings";
import { CATEGORY_PILLARS } from "@/lib/blog/category-pillars";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export const revalidate = 3600;

export const metadata: Metadata = {
  title: "Property Services in Bali — Leasehold & HGB",
  description:
    "Expert property services in Bali. Leasehold advisory, PT PMA HGB & Hak Pakai structuring, investment analysis. Serving clients since 2020.",
  alternates: {
    canonical: "https://balizero.com/property",
  },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    title: "Property Services in Bali | Bali Zero",
    description:
      "Expert property advisory for foreigners in Bali. Leasehold, PT PMA HGB & Hak Pakai structuring, investment guidance with AI-powered zoning intelligence.",
    url: "https://balizero.com/property",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "Bali Zero Property Services — Leasehold, HGB & Hak Pakai",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: "Property Services in Bali | Bali Zero",
    description:
      "Expert property advisory for foreigners in Bali. Leasehold, PT PMA HGB & Hak Pakai structuring, investment guidance with AI-powered zoning intelligence.",
    images: ["/static/og-image.jpg"],
  },
};

const services = [
  {
    title: "Leasehold Advisory",
    icon: (
      <svg
        width="32"
        height="32"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
        <line x1="16" y1="13" x2="8" y2="13" />
        <line x1="16" y1="17" x2="8" y2="17" />
        <polyline points="10 9 9 9 8 9" />
      </svg>
    ),
    points: [
      "Contract review and negotiation",
      "Due diligence on land certificates (SHM, HGB)",
      "Lease extension and renewal strategies",
      "Notaris coordination and legalization",
    ],
  },
  {
    title: "PT PMA & HGB Structuring",
    icon: (
      <svg
        width="32"
        height="32"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
        <line x1="3" y1="9" x2="21" y2="9" />
        <line x1="9" y1="21" x2="9" y2="9" />
      </svg>
    ),
    points: [
      "PT PMA property holding structures",
      "HGB (30+20+30 yr) & Hak Pakai title structuring",
      "PKKPR spatial conformity & PBG/SLF building permits",
      "Tax optimization for property ownership",
    ],
  },
  {
    title: "Investment Analysis",
    icon: (
      <svg
        width="32"
        height="32"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <line x1="18" y1="20" x2="18" y2="10" />
        <line x1="12" y1="20" x2="12" y2="4" />
        <line x1="6" y1="20" x2="6" y2="14" />
      </svg>
    ),
    points: [
      "ROI projections for Bali property",
      "Zoning and land-use compliance check",
      "Market comparisons by area",
      "Exit strategy planning",
    ],
  },
];

export default function PropertyPage() {
  const pillar = CATEGORY_PILLARS.property;

  return (
    <>
      <BreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: pillar.label, url: "https://balizero.com/property" },
        ]}
      />
      <div className="mx-auto max-w-[1200px] bg-[var(--r19-paper)] px-4 sm:px-6 lg:px-8">
      {/* Hero */}
      <section className="py-16 text-center md:py-24">
        <div className="mb-6 inline-flex items-center gap-2 rounded-[8px] border border-[var(--r19-line)] bg-[var(--r19-surface)] px-4 py-1.5 font-sans text-[11px] uppercase tracking-[0.28em] text-[var(--r19-copper)]">
          <svg
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
            <polyline points="9 22 9 12 15 12 15 22" />
          </svg>
          Property Services
        </div>
        <h1 className="mb-6 font-serif text-3xl font-[500] tracking-tight text-[var(--r19-ink)] md:text-5xl">
          Property in Bali,{" "}
          <span className="text-[var(--r19-copper)]">done right</span>
        </h1>
        <p className="mx-auto mb-8 max-w-2xl font-sans text-lg leading-relaxed text-[var(--r19-muted)]">
          Navigate Indonesia&apos;s property regulations with expert guidance.
          From leasehold contracts to PT PMA structuring, we protect your
          investment at every step.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-4">
          <a
            href={buildWhatsAppLink("property")}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 rounded-[8px] bg-[var(--r19-copper)] px-6 py-3 font-sans font-medium text-[var(--r19-cta-ink)] transition-opacity hover:opacity-90"
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
              <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z" />
            </svg>
            Talk to an Expert
          </a>
          <Link
            href="https://prime.balizero.com"
            className="inline-flex items-center gap-2 rounded-[8px] border border-[var(--r19-line-strong)] px-6 py-3 font-sans font-medium text-[var(--r19-ink)] transition-colors hover:bg-[var(--r19-wash)]"
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
            </svg>
            Prime Zoning Maps
          </Link>
          <Link
            href="/property/eligibility"
            className="inline-flex items-center gap-2 rounded-[8px] border border-[var(--r19-line-strong)] px-6 py-3 font-sans font-medium text-[var(--r19-ink)] transition-colors hover:bg-[var(--r19-wash)]"
          >
            Free Property Check
          </Link>
        </div>
      </section>

      {/* Services */}
      <section className="pb-16 md:pb-24">
        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          {services.map((service) => (
            <div
              key={service.title}
              className="rounded-[8px] border border-[var(--r19-line)] bg-[var(--r19-surface)] p-6 transition-colors hover:bg-[var(--r19-wash)]"
            >
              <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-[8px] bg-[var(--r19-wash)] text-[var(--r19-copper)]">
                {service.icon}
              </div>
              <h3 className="mb-3 font-serif text-lg font-[500] text-[var(--r19-ink)]">
                {service.title}
              </h3>
              <ul className="space-y-2 font-sans">
                {service.points.map((point) => (
                  <li
                    key={point}
                    className="flex items-start gap-2 text-sm text-[var(--r19-muted)]"
                  >
                    <svg
                      className="mt-0.5 h-4 w-4 shrink-0 text-[var(--r19-copper)]"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <polyline points="20 6 9 17 4 12" />
                    </svg>
                    {point}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      {/* Zoning & Property Risk Desk Briefings */}
      <ServiceVideoBriefings
        slugs={["zoning-before-price", "nominee-hak-milik-trap", "nightly-sublease-slf-trap"]}
        variant="inline"
      />

      {/* Essential Property Guides & Service Desk */}
      <section className="pb-16 md:pb-24" data-property-pillars="true">
        <div className="rounded-[8px] border border-[var(--r19-line)] bg-[var(--r19-surface)] p-6 md:p-8">
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--r19-line)] pb-4">
            <h2 className="font-serif text-xl font-[500] text-[var(--r19-ink)] md:text-2xl">
              Essential Bali Property &amp; Land Guides
            </h2>
            <Link
              href={pillar.serviceDesk.href}
              className="inline-flex items-center gap-1.5 font-sans text-sm font-medium text-[var(--r19-copper)] underline underline-offset-4 transition-opacity hover:opacity-75"
            >
              {pillar.serviceDesk.label} →
            </Link>
          </div>
          <nav
            aria-label="Essential Bali Property guides"
            className="grid grid-cols-1 gap-3 sm:grid-cols-2"
          >
            {pillar.essentialGuides.map((guide) => (
              <Link
                key={guide.href}
                href={guide.href}
                className="rounded-[8px] border border-[var(--r19-line)] bg-[var(--r19-paper)] px-4 py-3 font-sans text-sm font-medium text-[var(--r19-ink)] transition-colors hover:bg-[var(--r19-wash)] hover:text-[var(--r19-copper)]"
              >
                {guide.label} →
              </Link>
            ))}
          </nav>
        </div>
      </section>

      {/* Prime Intelligence callout */}
      <section className="pb-16 md:pb-24">
        <div className="rounded-[8px] border border-[var(--r19-line)] bg-[var(--r19-wash)] p-8 text-center md:p-10">
          <h2 className="mb-3 font-serif text-xl font-[500] text-[var(--r19-ink)] md:text-2xl">
            Powered by Prime Intelligence
          </h2>
          <p className="mx-auto mb-6 max-w-lg font-sans text-sm text-[var(--r19-muted)]">
            Our 3D zoning maps let you verify land-use regulations before you
            invest. Check building restrictions, zoning classifications, and
            development potential for any location in Bali.
          </p>
          <Link
            href="https://prime.balizero.com"
            className="inline-flex items-center gap-2 font-sans text-sm font-medium text-[var(--r19-copper)] transition-opacity hover:opacity-75"
          >
            Explore Prime Maps
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M5 12h14" />
              <path d="m12 5 7 7-7 7" />
            </svg>
          </Link>
        </div>
      </section>

      {/* Bottom CTA */}
      <section className="pb-16 text-center md:pb-24">
        <h2 className="mb-3 font-serif text-2xl font-[500] text-[var(--r19-ink)]">
          Ready to invest in Bali?
        </h2>
        <p className="mb-6 font-sans text-sm text-[var(--r19-muted)]">
          Get a free 15-minute consultation with our property team.
        </p>
        <a
          href={buildWhatsAppLink("property")}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-2 rounded-[8px] bg-[var(--r19-copper)] px-8 py-3.5 font-sans text-lg font-medium text-[var(--r19-cta-ink)] transition-opacity hover:opacity-90"
        >
          Contact Us on WhatsApp
        </a>
      </section>
      </div>
    </>
  );
}
