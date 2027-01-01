import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import matter from "gray-matter";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";

/**
 * Allows retired B211/B211A mentions ONLY inside an explicit historical
 * parenthetical such as `(formerly B211A)`, `(eks B211A)`, `(ex-B211A)`,
 * `(ex B211A)`, or `(ранее B211A)`.
 */
export function hasLegacyB211OutsideHistoricalNote(text: string): boolean {
  const withoutHistorical = text.replace(
    /\((?:formerly|eks|sebelumnya|ex-?|precedentemente|in\s+precedenza|ранее)\s*B211A?\)/gi,
    "",
  );
  return /\bB211A?\b/i.test(withoutHistorical);
}

/**
 * Extracts the bottom Planning section ("## Planning Your Visa Timeline" or
 * "## Merencanakan Linimasa Visa Anda") and rejects stale "3-5 days/hari" claims.
 */
export function extractPlanningSection(content: string): string {
  const match = content.match(
    /## (?:Planning Your Visa Timeline|Merencanakan Linimasa Visa Anda)[\s\S]*$/m,
  );
  return match ? match[0] : "";
}

export function hasStaleThreeToFiveDayClaim(planningSection: string): boolean {
  return /\b3[–-]5\s+(?:working\s+)?(?:days|hari)\b/i.test(planningSection);
}

describe("visa timeline comparison C1/C2 regression guard", () => {
  it("predicate unit tests prove both positive and negative boundaries", () => {
    // Legacy B211 / B211A outside historical parenthetical must be rejected
    expect(hasLegacyB211OutsideHistoricalNote("Choose B211 (3-5 days).")).toBe(
      true,
    );
    expect(hasLegacyB211OutsideHistoricalNote("Pilih B211 (3-5 hari).")).toBe(
      true,
    );
    expect(
      hasLegacyB211OutsideHistoricalNote("Apply for B211A (3-5 days)."),
    ).toBe(true);
    expect(
      hasLegacyB211OutsideHistoricalNote(
        "C1 Tourism Visit (formerly B211A) and C2 Business Visit (eks B211A).",
      ),
    ).toBe(false);

    // Stale 3-5 days/hari in Planning sections must be rejected even without B211
    expect(
      hasStaleThreeToFiveDayClaim(
        "A C1/C2 single-entry visit visa takes 3-5 days.",
      ),
    ).toBe(true);
    expect(
      hasStaleThreeToFiveDayClaim(
        "Visa kunjungan C1/C2 diproses dalam 3-5 hari.",
      ),
    ).toBe(true);
    expect(
      hasStaleThreeToFiveDayClaim(
        "C1/C2 single-entry visit visas take up to 5 working days after payment.",
      ),
    ).toBe(false);
    expect(
      hasStaleThreeToFiveDayClaim(
        "Visa kunjungan C1/C2 memakan waktu hingga 5 hari kerja setelah pembayaran.",
      ),
    ).toBe(false);
  });

  it("English timeline guide uses C1 Tourism (not Social Visit), C2 Business, official 5 working days after payment, and evisa.imigrasi.go.id", async () => {
    const en = await getArticleByLocale(
      "visas",
      "indonesia-visa-timeline-comparison",
      "en",
    );
    expect(en).not.toBeNull();
    expect(en?.noIndex).not.toBe(true);
    expect(en?.seoDescription).toMatch(/C1\/C2/);
    expect(en?.seoDescription).toMatch(/5 working days/);
    expect(en?.seoDescription).toMatch(/Bali Zero estimate/i);

    const content = en?.content ?? "";
    expect(hasLegacyB211OutsideHistoricalNote(content)).toBe(false);
    expect(content).toContain("| C1 Tourism Visit (formerly B211A)");
    expect(content).not.toMatch(/C1 Tourism \/ Social Visit/i);
    expect(content).toContain("evisa.imigrasi.go.id");

    const planning = extractPlanningSection(content);
    expect(planning.length).toBeGreaterThan(100);
    expect(hasStaleThreeToFiveDayClaim(planning)).toBe(false);
    expect(hasLegacyB211OutsideHistoricalNote(planning)).toBe(false);
  });

  it("Indonesian timeline guide uses Kunjungan Wisata C1 (not Sosial), C2 Bisnis, official 5 hari kerja setelah pembayaran, and evisa.imigrasi.go.id", async () => {
    const id = await getArticleByLocale(
      "visas",
      "indonesia-visa-timeline-comparison",
      "id",
    );
    expect(id).not.toBeNull();
    expect(id?.noIndex).not.toBe(true);
    expect(id?.seoDescription).toMatch(/C1\/C2/);
    expect(id?.seoDescription).toMatch(/5 hari kerja/);
    expect(id?.seoDescription).toMatch(/estimasi Bali Zero/i);

    const content = id?.content ?? "";
    expect(hasLegacyB211OutsideHistoricalNote(content)).toBe(false);
    expect(content).toContain("| Kunjungan Wisata C1 (eks B211A)");
    expect(content).not.toMatch(/Kunjungan Wisata \/ Sosial C1/i);
    expect(content).toContain("evisa.imigrasi.go.id");

    const planning = extractPlanningSection(content);
    expect(planning.length).toBeGreaterThan(100);
    expect(hasStaleThreeToFiveDayClaim(planning)).toBe(false);
    expect(hasLegacyB211OutsideHistoricalNote(planning)).toBe(false);
  });

  it("all 5 locales of indonesia-visa-timeline-comparison have zero molina, zero legacy B211, zero hello@, localized canonicalUrl, rendered verbatim FAQs, and synced source_sha256", async () => {
    const dir = path.join(process.cwd(), "src", "content", "articles", "immigration");
    const bodyOf = (raw: string) =>
      raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
    const enRaw = fs.readFileSync(
      path.join(dir, "indonesia-visa-timeline-comparison.mdx"),
      "utf8",
    );
    const enSha = crypto
      .createHash("sha256")
      .update(bodyOf(enRaw), "utf8")
      .digest("hex");

    const cases: ReadonlyArray<readonly [string, string, string]> = [
      ["", "en", "https://balizero.com/visas/indonesia-visa-timeline-comparison"],
      [".id", "id", "https://balizero.com/id/visas/indonesia-visa-timeline-comparison"],
      [".it", "it", "https://balizero.com/it/visas/indonesia-visa-timeline-comparison"],
      [".fr", "fr", "https://balizero.com/fr/visas/indonesia-visa-timeline-comparison"],
      [".ru", "ru", "https://balizero.com/ru/visas/indonesia-visa-timeline-comparison"],
    ];

    for (const [ext, loc, expectedCanonical] of cases) {
      const raw = fs.readFileSync(
        path.join(dir, `indonesia-visa-timeline-comparison${ext}.mdx`),
        "utf8",
      );
      const { data, content } = matter(raw);
      expect(data.canonicalUrl, loc).toBe(expectedCanonical);
      expect(raw, `${loc} molina`).not.toMatch(/molina/i);
      expect(raw, `${loc} hello@`).not.toContain("hello@balizero.com");
      expect(hasLegacyB211OutsideHistoricalNote(content), `${loc} B211`).toBe(
        false,
      );
      if (loc !== "en") {
        expect(data.source_sha256, `${loc} source_sha256`).toBe(enSha);
      }
      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length, `${loc} faq count`).toBe(3);
      const stripped = content
        .replace(/^import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
        .trim();
      const element = await renderMDXBody(stripped);
      const html = renderToStaticMarkup(element);
      const doc = new DOMParser().parseFromString(html, "text/html");
      const rendered = (doc.body.textContent ?? "").replace(/\s+/g, " ").trim();
      for (const f of faqs) {
        expect(rendered, `${loc} FAQ Q`).toContain(f.question);
        expect(rendered, `${loc} FAQ A`).toContain(f.answer);
      }
    }
  });
});
