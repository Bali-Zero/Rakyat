import { describe, expect, it } from "vitest";
import {
  articleBodyHref,
  type ArticleBodyLinks,
} from "@/lib/blog/article-language-urls";

const target = "/business/foreign-company-incorporation-steps";

const frLinks: ArticleBodyLinks = {
  locale: "fr",
  targets: {
    [target]: target,
    [`https://balizero.com${target}`]: `https://balizero.com${target}`,
    "/visas/indonesia-visa-timeline-comparison":
      "/visas/indonesia-visa-timeline-comparison",
  },
};

const itLinks: ArticleBodyLinks = {
  locale: "it",
  targets: {
    [target]: target,
  },
};

const enLinks: ArticleBodyLinks = {
  locale: "en",
  targets: {
    [target]: target,
  },
};

describe("articleBodyHref same-locale ?lang= 301 redirect cure", () => {
  it("rewrites same-locale ?lang=fr links to canonical /fr/... paths without ?lang=", () => {
    expect(articleBodyHref(`${target}?lang=fr`, frLinks)).toBe(`/fr${target}`);
    expect(
      articleBodyHref(`/visas/indonesia-visa-timeline-comparison?lang=fr`, frLinks),
    ).toBe("/fr/visas/indonesia-visa-timeline-comparison");
    expect(
      articleBodyHref(`https://balizero.com${target}?lang=fr`, frLinks),
    ).toBe(`https://balizero.com/fr${target}`);
  });

  it("preserves non-lang query params (including %20 encoding) and hash fragments when stripping same-locale lang", () => {
    expect(articleBodyHref(`${target}?ref=a%20b&lang=fr#cost`, frLinks)).toBe(
      `/fr${target}?ref=a%20b#cost`,
    );
    expect(articleBodyHref(`${target}?lang=fr&utm_source=guide#top`, frLinks)).toBe(
      `/fr${target}?utm_source=guide#top`,
    );
    expect(articleBodyHref(`${target}?lang=fr&lang=fr#dup`, frLinks)).toBe(
      `/fr${target}#dup`,
    );
  });

  it("leaves cross-locale, mixed-locale, encoded-key cross-locale, EN, and non-target ?lang= links untouched", () => {
    expect(articleBodyHref(`${target}?lang=fr#old`, itLinks)).toBe(
      `${target}?lang=fr#old`,
    );
    expect(articleBodyHref(`${target}?src=a&lang=en`, itLinks)).toBe(
      `${target}?src=a&lang=en`,
    );
    expect(articleBodyHref(`${target}?%6Cang=fr`, itLinks)).toBe(
      `${target}?%6Cang=fr`,
    );
    expect(articleBodyHref(`${target}?lang=fr&lang=en`, frLinks)).toBe(
      `${target}?lang=fr&lang=en`,
    );
    expect(articleBodyHref(`${target}?lang=en`, enLinks)).toBe(
      `${target}?lang=en`,
    );
    expect(articleBodyHref("/visa-oracle?lang=fr", frLinks)).toBe(
      "/visa-oracle?lang=fr",
    );
    expect(
      articleBodyHref(
        "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained?lang=fr",
        frLinks,
      ),
    ).toBe(
      "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained?lang=fr",
    );
  });
});
