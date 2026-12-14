/**
 * JSON-LD Structured Data Components
 * For rich snippets in Google, Bing, and AI search
 *
 * IMPORTANT: Uses native <script> tags instead of Next.js Script component
 * to ensure JSON-LD is present in the static HTML for Googlebot and validators.
 */

import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { GOOGLE_RATING, GOOGLE_REVIEW_COUNT } from "@/lib/trust-figures";
import { WA_NUMBER } from "@/lib/whatsapp-utm";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

const SSOT_ADDRESS = {
  "@type": "PostalAddress",
  streetAddress: "Jalan Raya Anyar No. 2, Kerobokan, Kec. Kuta Utara",
  addressLocality: "Badung",
  addressRegion: "Bali",
  postalCode: "80361",
  addressCountry: "ID",
} as const;

const SSOT_PARENT_ORG = {
  "@type": "Organization",
  legalName: "CV BAYU SANTERO",
  foundingDate: "2006",
} as const;

const SSOT_SUB_ORGS = [
  {
    "@type": "Organization",
    legalName: "PT BALI NOL IMPRESARIAT",
    foundingDate: "2020",
  },
  {
    "@type": "Organization",
    legalName: "PT BALI NOL KONSULTAN",
    foundingDate: "2022",
  },
  {
    "@type": "Organization",
    legalName: "PT BAYU BALI NOL",
    foundingDate: "2025",
  },
] as const;

const SSOT_TELEPHONE = `+${WA_NUMBER}`;

const SSOT_CONTACT_POINTS = [
  {
    "@type": "ContactPoint",
    contactType: "customer support",
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    availableLanguage: ["en", "id", "it", "ru", "fr"],
  },
  {
    "@type": "ContactPoint",
    contactType: "general inquiries",
    email: "info@balizero.com",
  },
] as const;

// Organization schema - for brand presence
export function OrganizationJsonLd() {
  const schema = {
    "@context": "https://schema.org",
    "@type": "Organization",
    "@id": `${baseUrl}/#organization`,
    name: "Bali Zero",
    alternateName: "Bali Zero Team",
    url: `${baseUrl}/`,
    logo: `${baseUrl}/static/balizero-logo-clean.png`,
    foundingDate: "2006",
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    sameAs: [
      "https://www.linkedin.com/company/balizero",
      "https://www.instagram.com/balizero0",
      "https://www.facebook.com/balizero",
      `https://wa.me/${WA_NUMBER}`,
    ],
    parentOrganization: SSOT_PARENT_ORG,
    subOrganization: SSOT_SUB_ORGS,
    contactPoint: SSOT_CONTACT_POINTS,
    address: SSOT_ADDRESS,
    description:
      "Expert visa, immigration, company setup, and business consulting services in Bali, Indonesia.",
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
    url: `${baseUrl}/`,
    logo: `${baseUrl}/static/balizero-logo-clean.png`,
    image: `${baseUrl}/static/balizero-logo-clean.png`,
    foundingDate: "2006",
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    address: SSOT_ADDRESS,
    geo: {
      "@type": "GeoCoordinates",
      latitude: -8.4095,
      longitude: 115.1889,
    },
    openingHoursSpecification: [
      {
        "@type": "OpeningHoursSpecification",
        dayOfWeek: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        opens: "09:00",
        closes: "17:00",
      },
    ],
    parentOrganization: SSOT_PARENT_ORG,
    subOrganization: SSOT_SUB_ORGS,
    contactPoint: SSOT_CONTACT_POINTS,
    priceRange: "$$",
    areaServed: {
      "@type": "Country",
      name: "Indonesia",
    },
    serviceArea: {
      "@type": "Place",
      name: "Bali, Indonesia",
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

// Article schema - for blog posts
interface ArticleJsonLdProps {
  title: string;
  description: string;
  slug: string;
  category: string;
  publishedAt: string;
  updatedAt?: string;
  author?: {
    name: string;
    role?: string;
  };
  image?: string;
  tags?: string[];
  readingTime?: number;
}

export function ArticleJsonLd({
  title,
  description,
  slug,
  category,
  publishedAt,
  updatedAt,
  author,
  image,
  tags,
  readingTime,
}: Readonly<ArticleJsonLdProps>) {
  const articleUrl = `${baseUrl}/${category}/${slug}`;
  const imageUrl = image?.startsWith("http")
    ? image
    : `${baseUrl}${image || "/static/og-image.jpg"}`;

  const schema = {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: title,
    description: description,
    url: articleUrl,
    image: {
      "@type": "ImageObject",
      url: imageUrl,
      width: 1200,
      height: 630,
    },
    datePublished: publishedAt,
    dateModified: updatedAt || publishedAt,
    author: {
      "@type":
        author?.role === "AI Immigration Advisor" ? "Organization" : "Person",
      name: author?.name || "Bali Zero Editorial",
      url: baseUrl,
    },
    publisher: {
      "@type": "Organization",
      name: "Bali Zero",
      logo: {
        "@type": "ImageObject",
        url: `${baseUrl}/static/balizero-logo-clean.png`,
        width: 200,
        height: 200,
      },
    },
    mainEntityOfPage: {
      "@type": "WebPage",
      "@id": articleUrl,
    },
    keywords: tags?.join(", "),
    wordCount: readingTime ? readingTime * 200 : undefined, // Approximate
    articleSection: category,
    inLanguage: "en-US",
    copyrightHolder: { "@type": "Organization", name: "Bali Zero" },
    copyrightYear: new Date(publishedAt).getFullYear(),
    license: "https://balizero.com/terms",
  };

  return (
    <script
      id="article-jsonld"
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

// Service schema - for service pages
interface ServiceJsonLdProps {
  name: string;
  description: string;
  url: string;
  price?: string;
  provider?: string;
}

export function ServiceJsonLd({
  name,
  description,
  url,
  price,
  provider = "Bali Zero",
}: Readonly<ServiceJsonLdProps>) {
  const schema = {
    "@context": "https://schema.org",
    "@type": "Service",
    name: name,
    description: description,
    url: url.startsWith("http") ? url : `${baseUrl}${url}`,
    provider: {
      "@type": "Organization",
      name: provider,
      url: baseUrl,
    },
    areaServed: {
      "@type": "Country",
      name: "Indonesia",
    },
    offers: price
      ? {
          "@type": "Offer",
          price: price,
          priceCurrency: "IDR",
        }
      : undefined,
  };

  return (
    <script
      id="service-jsonld"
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
    address: {
      "@type": "PostalAddress",
      addressLocality: "Bali",
      addressCountry: "ID",
    },
  };

  return (
    <script
      id="aggregate-rating-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}
