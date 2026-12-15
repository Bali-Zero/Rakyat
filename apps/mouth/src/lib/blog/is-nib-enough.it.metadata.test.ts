import { describe, expect, it } from "vitest";
import { getArticleByLocale, getIndexableArticleLocales } from "./articles";
import { generateArticleMetadata } from "./metadata";

describe("Phase B subfolder localized metadata for /it/ NIB guide", () => {
  it("loads Italian frontmatter and generates Italian subfolder canonical + hreflang metadata", async () => {
    const article = await getArticleByLocale(
      "business",
      "is-nib-enough-bali-pma-risk-based-licensing-check",
      "it",
    );
    expect(article).not.toBeNull();
    expect(article?.locale).toBe("it");
    expect(article?.title).toContain("Basta la NIB");
    expect(article?.seoTitle).toContain("Basta la NIB");

    const locales = getIndexableArticleLocales(
      "business",
      "is-nib-enough-bali-pma-risk-based-licensing-check",
    );
    const meta = generateArticleMetadata(article!, "it", locales);
    expect(String(meta.title)).toContain("Basta la NIB");
    expect(meta.description).toContain("PP 28/2025");
    expect(meta.alternates?.canonical).toBe(
      "https://balizero.com/it/business/is-nib-enough-bali-pma-risk-based-licensing-check",
    );
    expect(meta.alternates?.languages?.en).toBe(
      "https://balizero.com/business/is-nib-enough-bali-pma-risk-based-licensing-check",
    );
    expect(meta.alternates?.languages?.it).toBe(
      "https://balizero.com/it/business/is-nib-enough-bali-pma-risk-based-licensing-check",
    );
  });
});
