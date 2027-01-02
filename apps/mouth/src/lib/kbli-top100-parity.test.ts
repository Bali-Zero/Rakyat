import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { getCode } from "./kbli-data";
import { primaryPmaRiskEntry, riskLabelEn } from "./kbli-derive";
import { verifiedRiskLabel } from "./kbli-meta";
import { buildKbliFaq } from "./kbli-faq";
import { toPanelDetail } from "./kbli-panel-detail";
import { generateMetadata as foreignIndexMetadata } from "@/app/kbli/foreign-ownership-index/page";
import { buildForeignOwnershipIndex } from "./kbli-foreign-index";

const BESAR_MISMATCH_CODES: ReadonlyArray<readonly [string, string, string]> = [
  ["56101", "Menengah Tinggi", "Medium-High"],
  ["56210", "Menengah Tinggi", "Medium-High"],
  ["68210", "Tinggi", "High"],
  ["63101", "Menengah Tinggi", "Medium-High"],
  ["63900", "Menengah Tinggi", "Medium-High"],
  ["82400", "Tinggi", "High"],
];

describe("kbli-top100-parity — Usaha Besar risk parity across metadata and cards", () => {
  it("picks the highest Besar row instead of Mikro licensing[0]", () => {
    for (const [code, expectedRaw, expectedEn] of BESAR_MISMATCH_CODES) {
      const kbli = getCode(code);
      expect(kbli, `missing canonical code ${code}`).toBeDefined();
      const entry = primaryPmaRiskEntry(kbli!.licensing);
      expect(entry?.riskCategory, `primaryPmaRiskEntry(${code})`).toBe(
        expectedRaw,
      );
      expect(riskLabelEn(entry?.riskCategory)).toBe(expectedEn);
      expect(toPanelDetail(kbli!).riskCategory).toBe(expectedRaw);
      expect(verifiedRiskLabel(kbli!), `verifiedRiskLabel(${code})`).toBe(
        expectedEn,
      );
    }
  });

  it("handles empty, non-Besar, and multi-Besar inputs deterministically", () => {
    expect(primaryPmaRiskEntry([])).toBeUndefined();
    expect(
      primaryPmaRiskEntry([
        { scales: ["Mikro"], riskCategory: "Rendah" },
        { scales: ["Menengah"], riskCategory: "Menengah Tinggi" },
      ])?.riskCategory,
    ).toBe("Menengah Tinggi");
    expect(
      primaryPmaRiskEntry([
        { scales: ["Mikro"], riskCategory: "Rendah" },
        { scales: ["Besar"], riskCategory: "Menengah Tinggi" },
        { scales: ["Besar"], riskCategory: "Tinggi" },
      ])?.riskCategory,
    ).toBe("Tinggi");
  });

  it("foreign-ownership-index generateMetadata reads live summary counts", async () => {
    const { summary } = buildForeignOwnershipIndex();
    const meta = await foreignIndexMetadata();
    expect(meta.description).toContain(
      `${summary.pmaVerifiedCount.toLocaleString("en-US")} verified`,
    );
    expect(meta.description).toContain(
      `${summary.pmaUnverifiedCount.toLocaleString("en-US")} NOT_VERIFIED`,
    );
  });

  it("KBLI data carries no stale BKPM 4/2021 citation", () => {
    const raw = JSON.parse(
      fs.readFileSync(
        path.join(process.cwd(), "data/KBLI_2025_FINAL_CLEAN.json"),
        "utf-8",
      ),
    ) as { data: Array<{ kode_kbli_2025: string; [key: string]: unknown }> };
    const hits: string[] = [];
    for (const row of raw.data) {
      if (/\b4\/2021\b/.test(JSON.stringify(row))) {
        hits.push(row.kode_kbli_2025);
      }
    }
    expect(hits).toEqual([]);
  });

  it("KBLI gold prose never states IDR 10 billion paid-up capital without distinguishing 2.5B", () => {
    const raw = JSON.parse(
      fs.readFileSync(
        path.join(process.cwd(), "data/kbli-gold-all.json"),
        "utf-8",
      ),
    ) as { data?: Record<string, unknown> };
    const gold = raw.data ?? raw;
    const hits: string[] = [];
    for (const [code, entry] of Object.entries(gold)) {
      const text = JSON.stringify(entry);
      if (/paid[- ]up capital of (?:IDR|Rp)\s*10\s*billion/i.test(text)) {
        hits.push(code);
      }
    }
    // PR #3644 cured 85102 to BKPM 7/2026 Pasal 26(2), 26(11) & 27(1); zero rows remain.
    expect(hits).toEqual([]);
  });

  it("BLOCCATO_DIPENDE_SCOPE codes never claim unconditional Yes in FAQ (Opus C-1 cure)", () => {
    for (const code of ["46100", "47901", "93114"]) {
      const kbli = getCode(code);
      expect(kbli, `missing canonical code ${code}`).toBeDefined();
      const faqs = buildKbliFaq(kbli!);
      const pmaFaq = faqs.find((f) => /foreign/i.test(f.question));
      expect(pmaFaq, `missing PMA FAQ for ${code}`).toBeDefined();
      expect(pmaFaq!.answer).toContain("conditional in Bali");
      expect(pmaFaq!.answer.startsWith("Yes.")).toBe(false);
    }
    const openFaq = buildKbliFaq(getCode("56101")!).find((f) =>
      /foreign/i.test(f.question),
    );
    expect(openFaq?.answer.startsWith("Yes.")).toBe(true);
  });
});
