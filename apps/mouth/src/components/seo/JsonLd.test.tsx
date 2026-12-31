import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GOOGLE_RATING, GOOGLE_REVIEW_COUNT } from "@/lib/trust-figures";
import { WA_NUMBER } from "@/lib/whatsapp-utm";
import {
  AggregateRatingJsonLd,
  LocalBusinessJsonLd,
  OrganizationJsonLd,
} from "./JsonLd";
import {
  ArticleWithFAQJsonLd,
  EnhancedArticleJsonLd,
  resolveArticleAuthor,
} from "./EnhancedJsonLd";
import { sanitizeArticleAuthor } from "@/lib/blog/sanitize-article";
import {
  SSOT_ADDRESS,
  SSOT_FOUNDING_DATE,
  SSOT_HAS_MAP,
  SSOT_SAME_AS,
} from "./ssot-organization";

/**
 * AggregateRatingJsonLd is rendered from the ROOT layout
 * (apps/mouth/src/app/layout.tsx:254), so this block ships on every page —
 * including pages that show no review figure at all.
 *
 * It used to carry its own hand-typed rating and count. Measured live on
 * 2026-08-14 at age:0 / x-vercel-cache: MISS, https://balizero.com/ served —
 * in ONE response — a trust bar rendered from trust-figures.ts beside a
 * JSON-LD block claiming a higher rating from a larger count. Same page, two
 * different claims, and the schema one is the claim Google reads.
 *
 * These tests assert against the imported constants, never against the
 * figures written out. A test that re-types the number is another copy of
 * the defect wearing a green tick — and the guards in
 * src/lib/trust-figures.test.ts enforce that on this file too: an earlier
 * draft of this very comment quoted the figures and was correctly rejected.
 *
 * Declared limit: this proves the schema and the module agree. It cannot
 * prove either is CURRENT — the Google listing is external and nothing in
 * this repo re-reads it. MEASURED_ON in trust-figures.ts is what makes that
 * staleness visible.
 */

/** Extract the JSON-LD payload the component embeds in its <script> tag.
 *
 * String ops, not a regex on HTML: CodeQL's js/bad-tag-filter flags a
 * hand-rolled `<script>...</script>` regex as unsound. Same approach as
 * apps/mouth/src/components/kbli/KBLIStructuredData.test.tsx.
 */
function aggregateRatingSchema(): Record<string, unknown> {
  const html = renderToStaticMarkup(<AggregateRatingJsonLd />);
  const openTag = html.indexOf("<script");
  const start = html.indexOf(">", openTag) + 1;
  const end = html.lastIndexOf("</script>");
  expect(openTag).toBeGreaterThanOrEqual(0);
  expect(start).toBeGreaterThan(0);
  expect(end).toBeGreaterThanOrEqual(0);
  return JSON.parse(html.slice(start, end));
}

function ratingBlock(): Record<string, unknown> {
  const rating = aggregateRatingSchema().aggregateRating;
  // Guard the premise: if the shape moved, every assertion below would pass
  // vacuously against `undefined`.
  expect(rating, "schema has no aggregateRating block").toBeTypeOf("object");
  return rating as Record<string, unknown>;
}

describe("AggregateRatingJsonLd reads its figures from trust-figures", () => {
  it("guilt: ratingValue is the module's rating, not a second copy", () => {
    expect(ratingBlock().ratingValue).toBe(GOOGLE_RATING);
  });

  it("guilt: ratingCount and reviewCount are the module's count", () => {
    const rating = ratingBlock();
    expect(rating.ratingCount).toBe(String(GOOGLE_REVIEW_COUNT));
    expect(rating.reviewCount).toBe(String(GOOGLE_REVIEW_COUNT));
  });

  it("guilt: schema.org wants strings, so the count is converted, not coerced", () => {
    const rating = ratingBlock();
    expect(typeof rating.ratingCount).toBe("string");
    expect(typeof rating.reviewCount).toBe("string");
    expect(typeof rating.ratingValue).toBe("string");
  });

  it("innocence: the scale constants are untouched", () => {
    // bestRating/worstRating describe schema.org's 1-5 scale. They are not
    // measurements and must NOT follow the Google figures.
    const rating = ratingBlock();
    expect(rating.bestRating).toBe("5");
    expect(rating.worstRating).toBe("1");
    expect(rating["@type"]).toBe("AggregateRating");
  });

  it("innocence: the surrounding schema is unchanged", () => {
    const schema = aggregateRatingSchema();
    expect(schema["@context"]).toBe("https://schema.org");
    expect(schema["@type"]).toBe("ProfessionalService");
    expect(schema.name).toBe("Bali Zero");
    expect(schema.priceRange).toBe("$$");
    expect(schema.address).toEqual({
      "@type": "PostalAddress",
      streetAddress: "Jalan Raya Anyar No. 2, Kerobokan, Kec. Kuta Utara",
      addressLocality: "Badung",
      addressRegion: "Bali",
      postalCode: "80361",
      addressCountry: "ID",
    });
    expect(typeof schema.url).toBe("string");
    expect(typeof schema["@id"]).toBe("string");
  });
});

function parseJsonLd(element: React.JSX.Element): Record<string, unknown> {
  const html = renderToStaticMarkup(element);
  const openTag = html.indexOf("<script");
  const start = html.indexOf(">", openTag) + 1;
  const end = html.lastIndexOf("</script>");
  return JSON.parse(html.slice(start, end));
}

describe("Article JSON-LD", () => {
  const article = {
    title: "Test",
    description: "Test",
    slug: "test",
    category: "business",
    canonicalUrl: "https://example.test/it/test",
    locale: "it-IT",
    publishedAt: "2026-01-01",
  };

  it("only adds the FAQ node, breadcrumb and answer selector for the FAQ variant", () => {
    const plain = <EnhancedArticleJsonLd {...article} />;
    const withFaq = <ArticleWithFAQJsonLd {...article} faq={[]} />;
    expect(renderToStaticMarkup(plain)).toContain(
      'id="enhanced-article-jsonld"',
    );
    expect(renderToStaticMarkup(withFaq)).toContain('id="article-faq-jsonld"');

    const graph = parseJsonLd(plain)["@graph"] as Record<string, unknown>[];
    const faqGraph = parseJsonLd(withFaq)["@graph"] as typeof graph;
    expect(graph).toHaveLength(4);
    expect(graph[2]).not.toHaveProperty("breadcrumb");
    expect(graph[3].speakable).toMatchObject({
      cssSelector: ["h1", "[data-ai-excerpt]"],
    });
    expect(faqGraph).toHaveLength(5);
    expect(faqGraph[2]).toHaveProperty("breadcrumb.@id");
    expect(faqGraph[3].speakable).toMatchObject({
      cssSelector: ["h1", "[data-ai-excerpt]", ".faq-answer"],
    });
    expect(faqGraph[4]).toEqual({
      "@type": "FAQPage",
      "@id": `${article.canonicalUrl}#faq`,
      isPartOf: { "@id": `${article.canonicalUrl}#article` },
      mainEntity: [],
    });
  });
});

describe("OrganizationJsonLd & LocalBusinessJsonLd emit the SSOT corporate identity and NAP", () => {
  it("LocalBusinessJsonLd carries the verified NAP, hours, email, legalName, and heritage description", () => {
    const schema = parseJsonLd(<LocalBusinessJsonLd />);
    expect(schema["@type"]).toBe("ProfessionalService");
    expect(schema.legalName).toBe("PT Bayu Bali Nol");
    expect(schema.foundingDate).toBe(SSOT_FOUNDING_DATE);
    expect(schema.telephone).toBe(`+${WA_NUMBER}`);
    expect(schema.email).toBe("zantara@balizero.com");
    expect(schema.geo).toBeUndefined();
    expect(schema.parentOrganization).toBeUndefined();
    expect(schema.subOrganization).toBeUndefined();
    expect(String(schema.description)).toContain("CV Bayu Santero");
    expect(String(schema.description)).toContain("PT Bayu Bali Nol");
    expect(schema.address).toEqual(SSOT_ADDRESS);
    expect(schema.openingHoursSpecification).toEqual([
      {
        "@type": "OpeningHoursSpecification",
        dayOfWeek: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
        opens: "09:00",
        closes: "17:00",
      },
    ]);
  });

  it("OrganizationJsonLd aligns with the same SSOT legalName, heritage description, address, and contact points", () => {
    const schema = parseJsonLd(<OrganizationJsonLd />);
    expect(schema.foundingDate).toBe("2006");
    expect(schema.legalName).toBe("PT Bayu Bali Nol");
    expect(schema.email).toBe("zantara@balizero.com");
    expect(schema.telephone).toBe(`+${WA_NUMBER}`);
    expect(schema.parentOrganization).toBeUndefined();
    expect(schema.subOrganization).toBeUndefined();
    expect(String(schema.description)).toContain("CV Bayu Santero");
    expect(schema.contactPoint).toEqual([
      {
        "@type": "ContactPoint",
        contactType: "customer support",
        telephone: `+${WA_NUMBER}`,
        email: "zantara@balizero.com",
        availableLanguage: ["English", "Indonesian"],
      },
      {
        "@type": "ContactPoint",
        contactType: "general inquiries",
        email: "info@balizero.com",
      },
    ]);
  });

  it("EnhancedArticleJsonLd publisher emits the same SSOT foundingDate and address on #organization", () => {
    const schema = parseJsonLd(
      <EnhancedArticleJsonLd
        title="Test"
        description="Test"
        slug="test"
        category="visas"
        publishedAt="2026-12-14"
        author={{ name: "Bali Zero" }}
      />,
    );
    const graph = schema["@graph"] as Record<string, unknown>[];
    const org = graph.find((node) => node["@type"] === "Organization");
    expect(org?.foundingDate).toBe(SSOT_FOUNDING_DATE);
    expect(org?.address).toEqual(SSOT_ADDRESS);
    expect(org?.sameAs).toEqual([...SSOT_SAME_AS]);
  });

  it("OrganizationJsonLd and LocalBusinessJsonLd emit verified SSOT sameAs, hasMap, and zero dead 404 LinkedIn links", () => {
    const orgSchema = parseJsonLd(<OrganizationJsonLd />);
    const localSchema = parseJsonLd(<LocalBusinessJsonLd />);

    expect(orgSchema.sameAs).toEqual([...SSOT_SAME_AS]);
    expect(localSchema.sameAs).toEqual([...SSOT_SAME_AS]);
    expect(localSchema.hasMap).toBe(SSOT_HAS_MAP);

    for (const schema of [orgSchema, localSchema]) {
      expect(schema.sameAs).not.toContain(
        "https://www.linkedin.com/company/balizero",
      );
    }
  });

  it("LocalBusinessJsonLd carries unified aggregateRating so root layout emits one ProfessionalService", () => {
    const localSchema = parseJsonLd(<LocalBusinessJsonLd />);
    const rating = localSchema.aggregateRating as
      Record<string, unknown> | undefined;
    expect(rating).toBeDefined();
    expect(rating?.ratingValue).toBe(GOOGLE_RATING);
    expect(rating?.ratingCount).toBe(String(GOOGLE_REVIEW_COUNT));
  });

  it("BZ-004: EnhancedArticleJsonLd omits fabricated lastReviewed/reviewedBy, drops dangling #breadcrumb, sets locale inLanguage, and honors human authors", () => {
    const schema = parseJsonLd(
      <EnhancedArticleJsonLd
        title="Guida E33G"
        description="Guida completa"
        slug="e33g-remote-worker-visa-guide"
        canonicalUrl="https://balizero.com/it/visas/e33g-remote-worker-visa-guide"
        locale="it"
        category="visas"
        publishedAt="2026-12-14"
        updatedAt="2026-12-20"
        author={{ name: "Dian Purnomo", role: "Corporate Manager" }}
      />,
    );
    const graph = schema["@graph"] as Record<string, unknown>[];
    const webPage = graph.find((node) => node["@type"] === "WebPage");
    const webSite = graph.find((node) => node["@type"] === "WebSite");
    const article = graph.find(
      (node) =>
        Array.isArray(node["@type"]) && node["@type"].includes("Article"),
    );

    expect(webPage).not.toHaveProperty("lastReviewed");
    expect(webPage).not.toHaveProperty("reviewedBy");
    expect(webPage).not.toHaveProperty("breadcrumb");
    expect(webSite?.inLanguage).toBe("it");
    expect(article?.author).toEqual({
      "@type": "Person",
      name: "Dian Purnomo",
      jobTitle: "Corporate Manager",
    });
  });

  it("BZ-004: EnhancedArticleJsonLd falls back to #organization for AI, organizational, and wire-source bylines", () => {
    const nonPersonInputs: unknown[] = [
      { name: "Zantara AI", role: "AI Immigration Advisor", isAI: true },
      "Bali Zero Research Team",
      {
        name: "Bali Zero Advisory Team",
        role: "Indonesian Legal, Tax & Licensing Advisory",
        isAI: false,
      },
      { name: "Redazione Bali Zero", role: "Team Editoriale", isAI: false },
      { name: "Tim Redaksi Bali Zero", role: "Tim Redaksi", isAI: false },
      { name: "Indonesia Expat", isAI: false },
      { name: "ANTARA", isAI: false },
      { name: "Kemnaker RI", isAI: false },
      { name: "detikcom", isAI: false },
      { name: "Warta Ekonomi", isAI: false },
      { name: "Source report, 2026-11-30", isAI: false },
      { name: "Exa: news.ddtc.co.id", isAI: false },
      { name: "AKSET Law KBLI 2025", isAI: false },
      { name: "Помощник", role: "ИИ-редактор", isAI: false },
    ];

    for (const raw of nonPersonInputs) {
      const sanitized = sanitizeArticleAuthor(raw);
      expect(
        resolveArticleAuthor(sanitized),
        `expected #organization for ${JSON.stringify(raw)}`,
      ).toEqual({ "@id": "https://balizero.com/#organization" });
    }

    // Genuine human surnames like "John Law" must not be misclassified as orgs
    expect(
      resolveArticleAuthor({ name: "John Law", role: "Legal Analyst" }),
    ).toEqual({
      "@type": "Person",
      name: "John Law",
      jobTitle: "Legal Analyst",
    });

    const schema = parseJsonLd(
      <EnhancedArticleJsonLd
        title="Test"
        description="Test"
        slug="test"
        category="business"
        publishedAt="2026-12-14"
        author={sanitizeArticleAuthor({
          name: "Bali Zero Advisory Team",
          role: "Indonesian Legal, Tax & Licensing Advisory",
          isAI: false,
        })}
      />,
    );
    const graph = schema["@graph"] as Record<string, unknown>[];
    const article = graph.find(
      (node) =>
        Array.isArray(node["@type"]) && node["@type"].includes("Article"),
    );
    expect(article?.author).toEqual({
      "@id": "https://balizero.com/#organization",
    });
  });
});
