import { describe, expect, it } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";

/**
 * Allows retired B211/B211A mentions ONLY inside an explicit historical
 * parenthetical such as `(formerly B211A)` or `(eks B211A)`.
 */
export function hasLegacyB211OutsideHistoricalNote(text: string): boolean {
  const withoutHistorical = text.replace(
    /\((?:formerly|eks|sebelumnya)\s+B211A?\)/gi,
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
});
