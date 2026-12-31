import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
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
import { createLlmsTopicResponse } from "./llms-corpus";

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
});
