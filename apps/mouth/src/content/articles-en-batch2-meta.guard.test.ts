import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

const BATCH2_FILES = [
  "property/rental-income-tax.mdx",
  "immigration/kitas-address-change-procedure.mdx",
  "tax/freelancer-tax-guide.mdx",
  "immigration/working-kitas-e23-indonesias-revised-legal-framework-explained.mdx",
  "immigration/work-permit-timeline.mdx",
  "business/indonesia-replaced-its-building-permit-in-2021-bali-is-enforcing-the-change.mdx",
  "immigration/indonesias-multiple-entry-tourist-visa-what-expats-need-to-know-in-2025.mdx",
  "tax/tax-loss-carryforward-indonesia.mdx",
  "business_regulations/indonesias-nib-the-one-business-id-every-investor-must-have.mdx",
] as const;

describe("EN commercial striking-distance metadata batch 2 hygiene", () => {
  it.each(BATCH2_FILES)(
    "%s has non-truncated seoTitle (<=60) and seoDescription (<=160)",
    (rel) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      const { data } = matter(raw);
      const title = String(data.seoTitle ?? "").trim();
      const desc = String(data.seoDescription ?? "").trim();

      expect(data.noIndex).not.toBe(true);
      expect(title.length).toBeGreaterThanOrEqual(25);
      expect(title.length).toBeLessThanOrEqual(60);
      expect(desc.length).toBeGreaterThanOrEqual(110);
      expect(desc.length).toBeLessThanOrEqual(160);
      expect(desc.endsWith("...")).toBe(false);
      expect(desc.endsWith("…")).toBe(false);
    },
  );
});
