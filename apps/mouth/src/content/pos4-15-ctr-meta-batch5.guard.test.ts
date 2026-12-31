import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

function extractField(fm: string, key: string): string {
  const m = fm.match(new RegExp(`^${key}:\\s*(.+)$`, "m"));
  if (!m) return "";
  return m[1].trim().replace(/^["']|["']$/g, "");
}

describe("Unit 71: Position 4-15 CTR meta hygiene (no double brand, <=60 title, <=155 desc, clean self-canonical)", () => {
  const targets = [
    {
      rel: "tax/ppn-12-percent-increase-2026.mdx",
      canonical: "https://balizero.com/taxes/ppn-12-percent-increase-2026",
    },
    {
      rel: "tax/vat-ppn-guide.mdx",
      canonical: "https://balizero.com/taxes/vat-ppn-guide",
    },
    {
      rel: "immigration/indonesia-visa-timeline-comparison.mdx",
      canonical: "https://balizero.com/visas/indonesia-visa-timeline-comparison",
    },
    {
      rel: "tax/pph-final-umkm-profesi-khusus.mdx",
      canonical: "https://balizero.com/taxes/pph-final-umkm-profesi-khusus",
    },
    {
      rel: "tax/bphtb-property-transfer-tax.mdx",
      canonical: "https://balizero.com/taxes/bphtb-property-transfer-tax",
    },
    {
      rel: "immigration/work-permit-timeline.mdx",
      canonical: "https://balizero.com/visas/work-permit-timeline",
    },
    {
      rel: "immigration/indonesias-e-visa-overhaul-what-every-foreign-national-must-know-in-2026.mdx",
      canonical: null,
    },
    {
      rel: "immigration/kitas-address-change-procedure.mdx",
      canonical: "https://balizero.com/visas/kitas-address-change-procedure",
    },
  ];

  for (const t of targets) {
    it(`${t.rel} has seoTitle <= 60ch without duplicate brand, seoDescription <= 155ch, and valid canonicalUrl`, () => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, t.rel), "utf8");
      const fm = raw.split(/^---\s*$/m)[1] ?? "";
      const title = extractField(fm, "seoTitle");
      const desc = extractField(fm, "seoDescription");
      const can = extractField(fm, "canonicalUrl");

      expect(title.length).toBeGreaterThanOrEqual(30);
      expect(title.length).toBeLessThanOrEqual(60);
      expect(title).not.toContain("Bali Zero");
      expect(desc.length).toBeGreaterThanOrEqual(110);
      expect(desc.length).toBeLessThanOrEqual(155);
      if (t.canonical) {
        expect(can).toBe(t.canonical);
      }
      expect(can).not.toContain("/immigration/");
      expect(can).not.toContain("/tax-legal/");
      expect(can).not.toMatch(/\/tax\//);
    });
  }
});
