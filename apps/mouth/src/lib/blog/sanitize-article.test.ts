import { describe, expect, it } from "vitest";
import {
  BALI_ZERO_EDITORIAL_AUTHOR,
  sanitizeArticleAuthor,
  sanitizeArticleMarkdown,
  sanitizeArticleSummary,
} from "./sanitize-article";

describe("sanitizeArticleAuthor", () => {
  it("replaces Exa-prefixed object authors with Bali Zero Editorial", () => {
    const author = sanitizeArticleAuthor({
      name: "Exa: taxindo.co.id",
      avatar: "/static/zantara-avatar.png",
    });
    expect(author).toEqual(BALI_ZERO_EDITORIAL_AUTHOR);
    expect(author.name).not.toContain("Exa:");
  });

  it("replaces Exa-prefixed string authors with Bali Zero Editorial", () => {
    const author = sanitizeArticleAuthor("Exa: fragomen.com");
    expect(author).toEqual(BALI_ZERO_EDITORIAL_AUTHOR);
  });

  it("replaces third-party publication string authors with Bali Zero Editorial", () => {
    expect(sanitizeArticleAuthor("Tempo English - Immigration")).toEqual(
      BALI_ZERO_EDITORIAL_AUTHOR,
    );
    expect(sanitizeArticleAuthor("Indonesia Expat")).toEqual(
      BALI_ZERO_EDITORIAL_AUTHOR,
    );
  });

  it("preserves recognized Bali Zero string bylines", () => {
    const author = sanitizeArticleAuthor("Bali Zero Research Team");
    expect(author.name).toBe("Bali Zero Research Team");
    expect(author.role).toBe("Regulatory Research Team");
  });

  it("preserves genuine author records untouched", () => {
    const author = sanitizeArticleAuthor({
      id: "bz-editorial",
      name: "Bali Zero Editorial Team",
      avatar: "/static/zantara-avatar.png",
      role: "Immigration Desk",
      isAI: false,
    });
    expect(author.name).toBe("Bali Zero Editorial Team");
    expect(author.role).toBe("Immigration Desk");
  });
});

describe("sanitizeArticleMarkdown", () => {
  it("strips Exa: prefix from markdown citation links while keeping the URL", () => {
    const input =
      "Source: [Exa: taxindo.co.id](https://www.taxindo.co.id/en/article/crypto)";
    expect(sanitizeArticleMarkdown(input)).toBe(
      "Source: [taxindo.co.id](https://www.taxindo.co.id/en/article/crypto)",
    );
  });

  it("repairs raw **## markdown headings both with and without closing **", () => {
    const input = [
      "**## The short answer",
      "Body text.",
      "**## Cosa sappiamo della Second Home Visa**",
      "More text.",
    ].join("\n");
    expect(sanitizeArticleMarkdown(input)).toBe(
      [
        "## The short answer",
        "Body text.",
        "## Cosa sappiamo della Second Home Visa",
        "More text.",
      ].join("\n"),
    );
  });
});

describe("sanitizeArticleSummary", () => {
  it("removes internal Exa: labels from summaries and excerpts", () => {
    expect(sanitizeArticleSummary("Exa: lokalfinds.com summary text")).toBe(
      "lokalfinds.com summary text",
    );
  });
});
