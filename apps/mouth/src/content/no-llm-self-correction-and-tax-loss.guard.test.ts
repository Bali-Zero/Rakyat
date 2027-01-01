import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

function walkMdx(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    const full = path.join(dir, entry);
    if (statSync(full).isDirectory()) {
      out.push(...walkMdx(full));
    } else if (entry.endsWith(".mdx")) {
      out.push(full);
    }
  }
  return out;
}

function bodySha256(raw: string): string {
  const parts = raw.split("---");
  const body = parts.slice(2).join("---").replace(/^\n+/, "");
  return createHash("sha256").update(body, "utf8").digest("hex");
}

const FORBIDDEN_LLM_ARTIFACT =
  /\b(Wait,\s*let me recalculate|Tunggu,\s*mari kita hitung ulang|Aspetta,\s*ricalcoliamo|Attendez,\s*recalculons|As an AI language model)\b/i;

describe("Unit 89: zero raw LLM self-corrections corpus-wide & clean tax-loss-carryforward math/IT metadata", () => {
  it("no article in the entire corpus contains raw LLM self-correction artifacts", () => {
    const offenders: string[] = [];
    for (const file of walkMdx(ARTICLES_ROOT)) {
      const raw = readFileSync(file, "utf8");
      if (FORBIDDEN_LLM_ARTIFACT.test(raw)) {
        offenders.push(path.relative(ARTICLES_ROOT, file));
      }
    }
    expect(offenders).toEqual([]);
  });

  it("tax-loss-carryforward-indonesia.{mdx,id.mdx,it.mdx} have single clean FIFO table, no bogus IRES in IT, live canonicals, and synced source_sha256", () => {
    const enRaw = readFileSync(
      path.join(ARTICLES_ROOT, "tax/tax-loss-carryforward-indonesia.mdx"),
      "utf8",
    );
    const idRaw = readFileSync(
      path.join(ARTICLES_ROOT, "tax/tax-loss-carryforward-indonesia.id.mdx"),
      "utf8",
    );
    const itRaw = readFileSync(
      path.join(ARTICLES_ROOT, "tax/tax-loss-carryforward-indonesia.it.mdx"),
      "utf8",
    );

    const expectedSha = bodySha256(enRaw);

    for (const [label, raw, expectedCanonical] of [
      [
        "en",
        enRaw,
        "https://balizero.com/taxes/tax-loss-carryforward-indonesia",
      ],
      [
        "id",
        idRaw,
        "https://balizero.com/id/taxes/tax-loss-carryforward-indonesia",
      ],
      [
        "it",
        itRaw,
        "https://balizero.com/it/taxes/tax-loss-carryforward-indonesia",
      ],
    ] as const) {
      const { data, content } = matter(raw);
      expect(data.canonicalUrl, `${label} canonicalUrl`).toBe(
        expectedCanonical,
      );
      expect(
        String(data.seoDescription ?? "").length,
        `${label} seoDescription len`,
      ).toBeLessThanOrEqual(155);
      expect(content).not.toMatch(FORBIDDEN_LLM_ARTIFACT);
      expect(content).not.toMatch(/2021 \+ 5 = (?:end of|akhir|fine del) 2026/i);
      expect(content).not.toMatch(/\|\s*2026\s*\|\s*600.*\|\s*(?:expired|kedaluwarsa|scaduta)\s*\|/i);
      if (label !== "en") {
        expect(data.source_sha256, `${label} source_sha256`).toBe(expectedSha);
      }
    }

    expect(itRaw).not.toMatch(/\bIRES\b/);
  });
});
