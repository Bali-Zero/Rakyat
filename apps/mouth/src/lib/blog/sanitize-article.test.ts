import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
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

  it("strips leaked leading markdown section headings from AI summaries across locales", () => {
    expect(
      sanitizeArticleSummary(
        "## Facts  Indonesia's Working KITAS — the stay permit issued to foreign nationals.",
      ),
    ).toBe(
      "Indonesia's Working KITAS — the stay permit issued to foreign nationals.",
    );
    expect(
      sanitizeArticleSummary(
        "## I fatti  Il Retirement KITAS dell'Indonesia è un permesso di soggiorno.",
      ),
    ).toBe("Il Retirement KITAS dell'Indonesia è un permesso di soggiorno.");
    expect(
      sanitizeArticleSummary(
        "## Fakta  Retirement KITAS Indonesia adalah izin tinggal terbatas.",
      ),
    ).toBe("Retirement KITAS Indonesia adalah izin tinggal terbatas.");
    expect(
      sanitizeArticleSummary(
        "## Fakta-Fakta  Kerangka imigrasi Indonesia menawarkan dua jalur utama.",
      ),
    ).toBe("Kerangka imigrasi Indonesia menawarkan dua jalur utama.");
    expect(
      sanitizeArticleSummary("## The Facts\n\nSummary body prose."),
    ).toBe("Summary body prose.");
    expect(
      sanitizeArticleSummary("## TL;DR: Short answer here."),
    ).toBe("Short answer here.");
    expect(
      sanitizeArticleSummary("## Les faits  Guide complet sur les visas."),
    ).toBe("Guide complet sur les visas.");
    expect(
      sanitizeArticleSummary("## Факты  Подробное руководство по визам."),
    ).toBe("Подробное руководство по визам.");
  });

  it("preserves ordinary prose and hash-numbered strings that are not markdown headings", () => {
    expect(
      sanitizeArticleSummary("#1 Bali visa agency for PT PMA and KITAS."),
    ).toBe("#1 Bali visa agency for PT PMA and KITAS.");
    expect(
      sanitizeArticleSummary(
        "Facts about Bali property ownership under UUPA 5/1960.",
      ),
    ).toBe("Facts about Bali property ownership under UUPA 5/1960.");
  });

  it("leaves zero leaked markdown heading prefixes in any article answerSnippet across the corpus", () => {
    const articlesRoot = path.resolve(__dirname, "../../content/articles");
    const leaked: string[] = [];

    const walk = (dir: string) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          walk(full);
        } else if (entry.name.endsWith(".mdx")) {
          const raw = fs.readFileSync(full, "utf-8");
          if (!raw.includes("answerSnippet:")) continue;
          const { data } = matter(raw);
          const snippet = (
            data.aiOptimization as { answerSnippet?: string } | undefined
          )?.answerSnippet;
          if (typeof snippet !== "string" || !snippet.trim()) continue;
          const cleaned = sanitizeArticleSummary(snippet);
          if (/^#{1,6}\s+/.test(cleaned)) {
            leaked.push(
              `${path.relative(articlesRoot, full)}: ${cleaned.slice(0, 60)}`,
            );
          }
        }
      }
    };

    walk(articlesRoot);
    expect(leaked).toEqual([]);
  });
});
