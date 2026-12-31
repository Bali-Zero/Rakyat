/**
 * JSON-LD Structured Data Components
 * For rich snippets in Google, Bing, and AI search
 *
 * IMPORTANT: Uses native <script> tags instead of Next.js Script component
 * to ensure JSON-LD is present in the static HTML for Googlebot and validators.
 */

import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { GOOGLE_RATING, GOOGLE_REVIEW_COUNT } from "@/lib/trust-figures";
import {
  SSOT_ADDRESS,
  SSOT_CONTACT_POINTS,
  SSOT_DESCRIPTION,
  SSOT_FOUNDING_DATE,
  SSOT_HAS_MAP,
  SSOT_LEGAL_NAME,
  SSOT_SAME_AS,
  SSOT_TELEPHONE,
} from "./ssot-organization";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

// Organization schema - for brand presence
export function OrganizationJsonLd() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "Organization",
    "@id": `${baseUrl}/#organization`,
    name: "Bali Zero",
    legalName: SSOT_LEGAL_NAME,
    alternateName: "Bali Zero Team",
    url: `${baseUrl}/`,
    logo: `${baseUrl}/static/balizero-logo-clean.png`,
    foundingDate: SSOT_FOUNDING_DATE,
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    sameAs: [...SSOT_SAME_AS],
    contactPoint: SSOT_CONTACT_POINTS,
    address: SSOT_ADDRESS,
    description: SSOT_DESCRIPTION,
  };

  return (
    <script
      id="organization-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

// Local Business schema - for local SEO
export function LocalBusinessJsonLd() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "ProfessionalService",
    "@id": `${baseUrl}/#organization`,
    name: "Bali Zero",
    legalName: SSOT_LEGAL_NAME,
    url: `${baseUrl}/`,
    logo: `${baseUrl}/static/balizero-logo-clean.png`,
    image: `${baseUrl}/static/balizero-logo-clean.png`,
    description: SSOT_DESCRIPTION,
    foundingDate: SSOT_FOUNDING_DATE,
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    address: SSOT_ADDRESS,
    openingHoursSpecification: [
      {
        "@type": "OpeningHoursSpecification",
        dayOfWeek: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        opens: "09:00",
        closes: "17:00",
      },
    ],
    contactPoint: SSOT_CONTACT_POINTS,
    sameAs: [...SSOT_SAME_AS],
    hasMap: SSOT_HAS_MAP,
    priceRange: "$$",
    areaServed: {
      "@type": "Country",
      name: "Indonesia",
    },
    serviceArea: {
      "@type": "Place",
      name: "Bali, Indonesia",
    },
    aggregateRating: {
      "@type": "AggregateRating",
      ratingValue: GOOGLE_RATING,
      bestRating: "5",
      worstRating: "1",
      ratingCount: String(GOOGLE_REVIEW_COUNT),
      reviewCount: String(GOOGLE_REVIEW_COUNT),
    },
  };

  return (
    <script
      id="localbusiness-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

// FAQ schema - for articles with FAQ sections
interface FAQItem {
  question: string;
  answer: string;
}

interface FAQJsonLdProps {
  items: FAQItem[];
}

export function FAQJsonLd({ items }: Readonly<FAQJsonLdProps>) {
  const schema = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: items.map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: {
        "@type": "Answer",
        text: item.answer,
      },
    })),
  };

  return (
    <script
      id="faq-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

// Breadcrumb schema - for navigation
interface BreadcrumbItem {
  name: string;
  url: string;
}

interface BreadcrumbJsonLdProps {
  items: BreadcrumbItem[];
}

export function BreadcrumbJsonLd({ items }: Readonly<BreadcrumbJsonLdProps>) {
  const schema = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    "@id": `${baseUrl}/#breadcrumb`,
    itemListElement: items.map((item, index) => ({
      "@type": "ListItem",
      position: index + 1,
      name: item.name,
      item: item.url.startsWith("http") ? item.url : `${baseUrl}${item.url}`,
    })),
  };

  return (
    <script
      id="breadcrumb-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

// WebSite schema with SearchAction - for sitelinks search
export function WebsiteJsonLd() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    "@id": `${baseUrl}/#website`,
    name: "Bali Zero",
    alternateName: "Bali Zero - Visa & Business Experts",
    url: baseUrl,
    publisher: { "@id": `${baseUrl}/#organization` },
    potentialAction: {
      "@type": "SearchAction",
      target: {
        "@type": "EntryPoint",
        urlTemplate: `${baseUrl}/kbli-explorer?q={search_term_string}`,
      },
      "query-input": "required name=search_term_string",
    },
  };

  return (
    <script
      id="website-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

// Google Reviews AggregateRating — for rich snippets with stars
export function AggregateRatingJsonLd() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "ProfessionalService",
    "@id": `${baseUrl}/#organization`,
    name: "Bali Zero",
    url: baseUrl,
    aggregateRating: {
      "@type": "AggregateRating",
      // Read off the same module the visible pages read, so the rich snippet
      // and the page cannot disagree. Before this these three fields were
      // hand-typed here and had drifted: the schema claimed a higher rating
      // from a larger count than the trust bar rendered beside it, in the
      // same HTTP response. Figures live in src/lib/trust-figures.ts.
      ratingValue: GOOGLE_RATING,
      // bestRating/worstRating are schema.org scale constants, not measured
      // figures: they stay literal on purpose.
      bestRating: "5",
      worstRating: "1",
      ratingCount: String(GOOGLE_REVIEW_COUNT),
      reviewCount: String(GOOGLE_REVIEW_COUNT),
    },
    priceRange: "$$",
    address: SSOT_ADDRESS,
  };

  return (
    <script
      id="aggregate-rating-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}
