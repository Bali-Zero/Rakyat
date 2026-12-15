import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import nextConfig from "../../next.config";

type Redirect = {
  source: string;
  destination: string;
  permanent?: boolean;
  statusCode?: number;
};

const ROOT = process.cwd();
const SLUG = "living-in-bali-as-a-digital-nomad";
const TARGET = "/living/bali-digital-nomad-complete-guide";

describe("the removed digital nomad placeholder sends readers to the complete guide", () => {
  it.each([
    [`/taxes/${SLUG}`, TARGET],
    [`/tax-legal/${SLUG}`, TARGET],
    [`/id/taxes/${SLUG}`, `/id${TARGET}`],
    [`/it/taxes/${SLUG}`, `/it${TARGET}`],
    [`/ru/taxes/${SLUG}`, `/ru${TARGET}`],
    // The guide has no French version: /fr goes to the English page.
    [`/fr/taxes/${SLUG}`, TARGET],
  ])("%s answers 301 to %s", async (source, destination) => {
    const redirects = (await nextConfig.redirects!()) as Redirect[];
    const hits = redirects.filter((r) => r.source === source);
    expect(hits).toHaveLength(1);
    expect(hits[0]).toMatchObject({ destination, statusCode: 301 });
  });

  it("the guide exists in every language a redirect sends to", () => {
    const base = join(
      ROOT,
      "src/content/articles/digital-nomad/bali-digital-nomad-complete-guide",
    );
    for (const ext of [".mdx", ".id.mdx", ".it.mdx", ".ru.mdx"]) {
      expect(existsSync(base + ext)).toBe(true);
    }
    expect(existsSync(base + ".fr.mdx")).toBe(false);
  });

  it("keeps no file of the placeholder, and the target article exists", () => {
    const articles = join(ROOT, "src/content/articles");
    for (const ext of [".mdx", ".id.mdx", ".it.mdx", ".fr.mdx", ".ru.mdx"]) {
      expect(existsSync(join(articles, "tax-legal", SLUG + ext))).toBe(false);
    }
    expect(existsSync(join(ROOT, "public/static/news", `${SLUG}.jpg`))).toBe(
      false,
    );
    expect(
      existsSync(
        join(articles, "digital-nomad/bali-digital-nomad-complete-guide.mdx"),
      ),
    ).toBe(true);
  });
});
