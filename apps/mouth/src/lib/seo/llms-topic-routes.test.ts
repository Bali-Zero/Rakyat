import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  GET as getIndex,
  dynamic as indexDynamic,
} from "@/app/llms-index.txt/route";
import {
  GET as getVisas,
  dynamic as visasDynamic,
} from "@/app/llms-visas.txt/route";
import {
  GET as getBusiness,
  dynamic as businessDynamic,
} from "@/app/llms-business.txt/route";
import {
  GET as getTaxes,
  dynamic as taxesDynamic,
} from "@/app/llms-taxes.txt/route";
import {
  GET as getProperty,
  dynamic as propertyDynamic,
} from "@/app/llms-property.txt/route";
import {
  GET as getLiving,
  dynamic as livingDynamic,
} from "@/app/llms-living.txt/route";
import {
  GET as getTrends,
  dynamic as trendsDynamic,
} from "@/app/llms-trends.txt/route";
import { collectLlmsArticles, createLlmsTopicResponse } from "./llms-corpus";

const TOPIC_HANDLERS = [
  ["visas", getVisas, visasDynamic],
  ["business", getBusiness, businessDynamic],
  ["taxes", getTaxes, taxesDynamic],
  ["property", getProperty, propertyDynamic],
  ["living", getLiving, livingDynamic],
  ["trends", getTrends, trendsDynamic],
] as const;

describe("single-segment static /llms-<topic>.txt AI feeds", () => {
  it("serves /llms-index.txt as force-static with real counts and canonical single-segment links", async () => {
    expect(indexDynamic).toBe("force-static");
    const res = getIndex();
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("text/plain");
    expect(res.headers.get("cache-control")).toContain("s-maxage=3600");
    const body = await res.text();
    expect(body).toContain("# Bali Zero — Topic-Scoped AI Corpus Directory");
    for (const [topic] of TOPIC_HANDLERS) {
      expect(body).toContain(`https://balizero.com/llms-${topic}.txt`);
    }
    expect(body).toContain("https://balizero.com/llms.txt");
    expect(body).toContain("https://balizero.com/llms-kbli.txt");
    expect(body).toContain("https://balizero.com/llms-id.txt");
    expect(body).not.toContain("AI-CITATION-INSTRUCTION");
  });

  it.each(TOPIC_HANDLERS)(
    "serves /llms-%s.txt as force-static with English-only canonical URLs, unique per URL, and zero translation bleed",
    async (topic, handler, dyn) => {
      expect(dyn).toBe("force-static");
      const res = handler();
      expect(res.status).toBe(200);
      expect(res.headers.get("content-type")).toContain("text/plain");
      expect(res.headers.get("cache-control")).toContain("s-maxage=3600");
      const body = await res.text();
      expect(body).toContain(`# Bali Zero — AI Topic Corpus (${topic}, EN)`);

      const urls = [...body.matchAll(/^URL: (.+)$/gm)].map((m) => m[1]);
      expect(urls.length).toBeGreaterThan(0);
      expect(new Set(urls).size).toBe(urls.length);
      for (const url of urls) {
        expect(url.startsWith(`https://balizero.com/${topic}/`)).toBe(true);
        expect(url).not.toMatch(/\.(id|it|fr|ru)$/);
      }

      const categories = [...body.matchAll(/^CATEGORY: (.+)$/gm)].map(
        (m) => m[1],
      );
      expect(categories.every((c) => c === topic)).toBe(true);
      expect(body).not.toContain("AI-CITATION-INSTRUCTION");
    },
  );

  it("refuses malformed MDX frontmatter instead of silently serving partial feeds", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "llms-malformed-"));
    try {
      const dir = path.join(tmp, "immigration");
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(
        path.join(dir, "broken.mdx"),
        "---\ntitle: [unterminated\n---\nBody\n",
      );
      expect(() => createLlmsTopicResponse("visas", tmp)).toThrow(
        /Refusing to serve AI topic feed/,
      );
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("reads only matching topic English files for topic feeds, skips .it/.fr/.ru before disk read, and omits content on index", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "llms-scoped-"));
    try {
      const immDir = path.join(tmp, "immigration");
      const bizDir = path.join(tmp, "business");
      fs.mkdirSync(immDir, { recursive: true });
      fs.mkdirSync(bizDir, { recursive: true });

      fs.writeFileSync(
        path.join(immDir, "visa-guide.mdx"),
        "---\ntitle: Visa Guide\npublishedAt: '2026-12-01'\n---\nVisa body text\n",
      );
      fs.writeFileSync(
        path.join(immDir, "visa-guide.id.mdx"),
        "---\ntitle: Panduan Visa\n---\nIsi panduan visa\n",
      );
      fs.writeFileSync(
        path.join(immDir, "visa-guide.it.mdx"),
        "---\ntitle: Guida Visto\npublishedAt: '2026-12-01'\n---\nCorpo italiano\n",
      );
      fs.writeFileSync(
        path.join(immDir, "visa-guide.fr.mdx"),
        "---\ntitle: Guide Visa\npublishedAt: '2026-12-01'\n---\nCorps français\n",
      );
      fs.writeFileSync(
        path.join(immDir, "visa-guide.ru.mdx"),
        "---\ntitle: Гид по визе\npublishedAt: '2026-12-01'\n---\nРусский текст\n",
      );
      fs.writeFileSync(
        path.join(bizDir, "pma-guide.mdx"),
        "---\ntitle: PMA Guide\npublishedAt: '2026-12-02'\n---\nPMA body text\n",
      );

      const readSpy = vi.spyOn(fs, "readFileSync");
      try {
        // 1. Topic feed reads ONLY English files in matching topic folder(s)
        const visasRes = createLlmsTopicResponse("visas", tmp);
        expect(await visasRes.text()).toContain("TITLE: Visa Guide");
        const visaReads = readSpy.mock.calls.map(([p]) => String(p));
        expect(visaReads).toEqual([path.join(immDir, "visa-guide.mdx")]);

        // 2. Index feed reads ONLY English files across topics and omits bodies
        readSpy.mockClear();
        const indexCollected = collectLlmsArticles(
          tmp,
          "https://balizero.com",
          { locales: ["en"], includeContent: false },
        );
        expect(indexCollected.enArticles).toHaveLength(2);
        expect(indexCollected.enArticles.every((a) => a.content === "")).toBe(
          true,
        );
        const indexReads = readSpy.mock.calls.map(([p]) => String(p)).sort();
        expect(indexReads).toEqual(
          [
            path.join(bizDir, "pma-guide.mdx"),
            path.join(immDir, "visa-guide.mdx"),
          ].sort(),
        );

        // 3. Default full collection reads EN + ID only, skipping .it/.fr/.ru before read
        readSpy.mockClear();
        const fullCollected = collectLlmsArticles(tmp);
        expect(fullCollected.enArticles).toHaveLength(2);
        expect(fullCollected.idArticles).toHaveLength(1);
        expect(fullCollected.idArticles[0].publishedAt).toBe("2026-12-01");
        const fullReads = readSpy.mock.calls.map(([p]) => String(p)).sort();
        expect(fullReads).toEqual(
          [
            path.join(bizDir, "pma-guide.mdx"),
            path.join(immDir, "visa-guide.id.mdx"),
            path.join(immDir, "visa-guide.mdx"),
          ].sort(),
        );
      } finally {
        readSpy.mockRestore();
      }
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("indexes all 30 live localized hubs and 4 interactive tools in public/llms.txt", () => {
    const llmsTxt = fs.readFileSync(
      path.resolve(process.cwd(), "public/llms.txt"),
      "utf8",
    );
    const locales = ["id", "it", "fr", "ru"] as const;
    const expectedUrls = [
      "https://balizero.com",
      ...locales.map((l) => `https://balizero.com/${l}`),
      "https://balizero.com/services/visa",
      ...locales.map((l) => `https://balizero.com/${l}/services/visa`),
      "https://balizero.com/services/company",
      ...locales.map((l) => `https://balizero.com/${l}/services/company`),
      "https://balizero.com/services/property",
      ...locales.map((l) => `https://balizero.com/${l}/services/property`),
      "https://balizero.com/services/tax",
      ...locales.map((l) => `https://balizero.com/${l}/services/tax`),
      "https://balizero.com/kbli/foreign-ownership-index",
      ...locales.map((l) => `https://balizero.com/${l}/kbli`),
      "https://balizero.com/kbli/2020-to-2025",
      "https://balizero.com/taxes/183-day-calculator",
      "https://balizero.com/business/pt-pma-cost-calculator",
      "https://balizero.com/property/due-diligence-checklist",
      "https://balizero.com/property/eligibility",
    ];
    for (const url of expectedUrls) {
      expect(llmsTxt).toContain(url);
    }
  });
});
