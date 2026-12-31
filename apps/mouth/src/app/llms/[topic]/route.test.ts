import { describe, expect, it } from "vitest";
import { GET, dynamic, dynamicParams, generateStaticParams } from "./route";

describe("/llms/[topic] static AI topic feeds", () => {
  it("exports force-static with closed dynamicParams for index + 6 canonical topics", () => {
    expect(dynamic).toBe("force-static");
    expect(dynamicParams).toBe(false);
    const topics = generateStaticParams().map((p) => p.topic);
    expect(topics).toEqual([
      "index.txt",
      "visas.txt",
      "business.txt",
      "taxes.txt",
      "property.txt",
      "living.txt",
      "trends.txt",
    ]);
  });

  it("serves /llms/index.txt listing every topic slice with real counts and canonical links", async () => {
    const res = await GET(new Request("https://balizero.com/llms/index.txt"), {
      params: Promise.resolve({ topic: "index.txt" }),
    });
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("text/plain");
    const body = await res.text();
    expect(body).toContain("# Bali Zero — Topic-Scoped AI Corpus Directory");
    for (const slug of [
      "visas",
      "business",
      "taxes",
      "property",
      "living",
      "trends",
    ]) {
      expect(body).toContain(`https://balizero.com/llms/${slug}.txt`);
    }
    expect(body).toContain("https://balizero.com/llms.txt");
    expect(body).toContain("https://balizero.com/llms-kbli.txt");
    expect(body).toContain("https://balizero.com/llms-id.txt");
    expect(body).not.toContain("AI-CITATION-INSTRUCTION");
  });

  it.each(["visas", "business", "taxes", "property", "living", "trends"])(
    "serves /llms/%s.txt with English-only canonical URLs, unique per URL, and zero noIndex/translation bleed",
    async (topic) => {
      const res = await GET(
        new Request(`https://balizero.com/llms/${topic}.txt`),
        { params: Promise.resolve({ topic: `${topic}.txt` }) },
      );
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

  it("returns 404 for unknown topic slugs", async () => {
    const res = await GET(
      new Request("https://balizero.com/llms/unknown.txt"),
      { params: Promise.resolve({ topic: "unknown.txt" }) },
    );
    expect(res.status).toBe(404);
  });
});
