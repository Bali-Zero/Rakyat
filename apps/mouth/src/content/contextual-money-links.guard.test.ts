import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const MONEY_LINK_CONTRACTS: Array<[string, string[]]> = [
  ["tax/bphtb-property-transfer-tax.id.mdx", ["/services/tax", "/services/property"]],
  ["tax/bphtb-property-transfer-tax.mdx", ["/services/tax", "/services/property"]],
  ["tax/tax-loss-carryforward-indonesia.id.mdx", ["/services/tax"]],
  ["tax/pph-final-umkm-profesi-khusus.mdx", ["/services/tax"]],
  ["tax/tax-payment-methods-indonesia.mdx", ["/services/tax"]],
  ["tax/ppn-12-percent-increase-2026.mdx", ["/services/tax"]],
  ["tax/coretax-login-errors-fixes-2026.mdx", ["/services/tax"]],
  ["tax/coretax-login-errors-fixes-2026.id.mdx", ["/services/tax"]],
  ["tax/coretax-login-errors-fixes-2026.it.mdx", ["/services/tax"]],
  ["immigration/kitas-side-business-freelance.mdx", ["/services/visa", "/services/company"]],
  ["immigration/kitas-side-business-freelance.id.mdx", ["/services/visa", "/services/company"]],
  [
    "business/kbli-2025-foreign-ownership-pma-guide.id.mdx",
    ["/services/company", "/kbli/foreign-ownership-index"],
  ],
  [
    "business/kbli-2025-food-beverage-fnb.id.mdx",
    ["/services/company", "/kbli/foreign-ownership-index"],
  ],
];

describe("high-impression commercial guides link to their money pages", () => {
  it.each(MONEY_LINK_CONTRACTS)("%s links to %j", (relPath, targets) => {
    const raw = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
    for (const target of targets) {
      expect(raw).toContain(`](${target})`);
    }
  });

  it("multiple-kitas-indonesia.id.mdx carries native Indonesian seoTitle and seoDescription", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_DIR, "immigration/multiple-kitas-indonesia.id.mdx"),
      "utf8",
    );
    expect(raw).not.toContain("Can You Hold 2 KITAS in Indonesia?");
    expect(raw).not.toContain("Can you hold two KITAS in Indonesia?");
    expect(raw).toContain('seoTitle: "Bolehkah Punya 2 KITAS di Indonesia? Aturan & RPTKA"');
    expect(raw).not.toContain("*   **KITAS Ganda**");
  });
});
