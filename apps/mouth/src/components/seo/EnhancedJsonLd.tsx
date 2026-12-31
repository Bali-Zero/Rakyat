/**
 * Enhanced JSON-LD Components for AI Search Optimization (SOTA Feb 2026)
 *
 * Implements:
 * - @graph composite schemas (Article + FAQ + Breadcrumb + Organization)
 * - Entity linking with sameAs/Wikidata QIDs
 * - SpeakableSpecification for voice search
 * - Passage-level optimization hints
 * - Citation-worthy structured data for GEO/AEO/LLMO
 *
 * Sources: schema.org, Google Search Central, llmstxt.org
 */

import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import type { FAQItem, EntityMention } from "@/lib/blog/types";
import {
  SSOT_ADDRESS,
  SSOT_DESCRIPTION,
  SSOT_FOUNDING_DATE,
  SSOT_LEGAL_NAME,
  SSOT_SAME_AS,
} from "./ssot-organization";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

// Bali Zero Organization schema (singleton, reused across all pages)
const BALI_ZERO_ORG = {
  "@type": "Organization",
  "@id": `${baseUrl}/#organization`,
  name: "Bali Zero",
  legalName: SSOT_LEGAL_NAME,
  url: `${baseUrl}/`,
  logo: {
    "@type": "ImageObject",
    url: `${baseUrl}/static/balizero-logo-clean.png`,
    width: 512,
    height: 512,
  },
  description: SSOT_DESCRIPTION,
  foundingDate: SSOT_FOUNDING_DATE,
  address: SSOT_ADDRESS,
  areaServed: {
    "@type": "Country",
    name: "Indonesia",
    sameAs: "https://www.wikidata.org/wiki/Q252",
  },
  knowsAbout: [
    "Indonesian immigration law",
    "PT PMA company formation",
    "KBLI 2025 business classification",
    "Indonesian tax compliance",
    "Property ownership for foreigners in Indonesia",
  ],
  sameAs: [...SSOT_SAME_AS],
};

function buildWebsiteSchema(inLanguage: string) {
  return {
    "@type": "WebSite",
    "@id": `${baseUrl}/#website`,
    url: baseUrl,
    name: "Bali Zero",
    publisher: { "@id": `${baseUrl}/#organization` },
    inLanguage,
  };
}

const NON_PERSON_AUTHOR_RE =
  /zantara|bali\s*zero|\b(?:team|tim|redazione|redaksi|editorial|desk|advisory|research|intelligence|agency|ministry|government|secretariat|news|post|times|magazine|journal|observer|klinik|law\s+(?:firm|office)|consultancy|report(?:ing)?|strategy|regulations?|analysis|survey|update|release|website|visa|immigration|expat|indonesia|bali|aktual|merdeka|kompas|detik(?:com)?|okezone|suara|bisnis|koranjuri|balebengong|taxindo|hukumonline|smartraveller|watershore|kemnaker|warta)\b|\.[a-z]{2,}\b|[:,/\d]|^[A-Z]{2,6}$/i;

const AI_ROLE_RE = /(?:^|[^\p{L}\p{N}_])(?:ai|ia|ии)(?:$|[^\p{L}\p{N}_])/iu;

export function resolveArticleAuthor(author?: {
  name: string;
  role?: string;
  isAI?: boolean;
}) {
  const name = author?.name?.trim();
  if (
    !name ||
    author?.isAI ||
    NON_PERSON_AUTHOR_RE.test(name) ||
    (author?.role && AI_ROLE_RE.test(author.role))
  ) {
    return { "@id": `${baseUrl}/#organization` };
  }
  return {
    "@type": "Person",
    name,
    ...(author?.role ? { jobTitle: author.role } : {}),
  };
}

/**
 * Map entity mentions to JSON-LD with sameAs linking
 */
function mapEntityToJsonLd(entity: EntityMention) {
  const mapped: Record<string, unknown> = {
    "@type": entity.type,
    name: entity.name,
  };
  if (entity.sameAs) {
    mapped.sameAs = entity.sameAs;
  }
  return mapped;
}

interface EnhancedArticleJsonLdProps {
  title: string;
  description: string;
  slug: string;
  canonicalUrl?: string;
  locale?: string;
  category: string;
  publishedAt: string;
  updatedAt?: string;
  author?: { name: string; role?: string; isAI?: boolean };
  image?: string;
  tags?: string[];
  readingTime?: number;
  answerSnippet?: string;
  entityMentions?: EntityMention[];
}

export function EnhancedArticleJsonLd(
  props: Readonly<EnhancedArticleJsonLdProps>,
) {
  return renderArticleJsonLd(props);
}

export function ArticleWithFAQJsonLd(
  props: Readonly<EnhancedArticleJsonLdProps & { faq: FAQItem[] }>,
) {
  return renderArticleJsonLd(props, props.faq);
}

function faqPage(articleUrl: string, faq: FAQItem[]) {
  return {
    "@type": "FAQPage",
    "@id": `${articleUrl}#faq`,
    isPartOf: { "@id": `${articleUrl}#article` },
    mainEntity: faq.map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: { "@type": "Answer", text: item.answer },
    })),
  };
}

function renderArticleJsonLd(
  props: Readonly<EnhancedArticleJsonLdProps>,
  faq?: FAQItem[],
) {
  const {
    title,
    description,
    slug,
    canonicalUrl,
    locale = "en-US",
    category,
    publishedAt,
    updatedAt,
    author,
    image,
    tags,
    readingTime,
    answerSnippet,
    entityMentions,
  } = props;
  const articleUrl = canonicalUrl ?? `${baseUrl}/${category}/${slug}`;
  const imageUrl = image?.startsWith("http")
    ? image
    : `${baseUrl}${image || "/static/og-image.jpg"}`;

  const aboutEntities = entityMentions
    ?.filter((e) => e.type !== "Organization" || e.name !== "Bali Zero")
    .slice(0, 5)
    .map(mapEntityToJsonLd);

  const allEntities = entityMentions?.map(mapEntityToJsonLd);

  const schema = {
    "@context": "https://schema.org",
    "@graph": [
      BALI_ZERO_ORG,
      buildWebsiteSchema(locale),
      {
        "@type": "WebPage",
        "@id": articleUrl,
        url: articleUrl,
        name: title,
        isPartOf: { "@id": `${baseUrl}/#website` },
        datePublished: publishedAt,
        dateModified: updatedAt || publishedAt,
        inLanguage: locale,
        breadcrumb: faq ? { "@id": `${baseUrl}/#breadcrumb` } : undefined,
      },
      {
        "@type": ["Article", "NewsArticle"],
        "@id": `${articleUrl}#article`,
        isPartOf: { "@id": `${baseUrl}/#website` },
        headline: title,
        description: answerSnippet || description,
        url: articleUrl,
        image: {
          "@type": "ImageObject",
          url: imageUrl,
          width: 1200,
          height: 630,
        },
        datePublished: publishedAt,
        dateModified: updatedAt || publishedAt,
        author: resolveArticleAuthor(author),
        publisher: { "@id": `${baseUrl}/#organization` },
        mainEntityOfPage: { "@id": articleUrl },
        keywords: tags?.join(", "),
        wordCount: readingTime ? readingTime * 200 : undefined,
        articleSection: category,
        inLanguage: locale,
        isAccessibleForFree: true,
        speakable: {
          "@type": "SpeakableSpecification",
          cssSelector: faq
            ? ["h1", "[data-ai-excerpt]", ".faq-answer"]
            : ["h1", "[data-ai-excerpt]"],
        },
        ...(aboutEntities?.length ? { about: aboutEntities } : {}),
        ...(allEntities?.length ? { mentions: allEntities } : {}),
      },
      ...(faq ? [faqPage(articleUrl, faq)] : []),
    ],
  };

  return (
    <script
      id={faq ? "article-faq-jsonld" : "enhanced-article-jsonld"}
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}
