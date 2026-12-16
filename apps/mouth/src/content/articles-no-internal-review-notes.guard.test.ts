import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * P1 public content (8 Dec 2026): three tax article families rendered an
 * internal editorial section ("Catatan untuk Tim Surya" / "Note per il Team
 * Surya") with reviewer status and open questions marked "WAJIB sebelum
 * publikasi" on the public page. This guard keeps that internal review
 * markup out of every published article file.
 *
 * Declared limits: reads the MDX as text, every locale. Matches the exact
 * markers the internal section used; a review note written with different
 * words is not caught.
 */
const ARTICLES_DIR = join(__dirname, "articles");
const MARKERS = [
  "Catatan untuk Tim",
  "Note per il Team Surya",
  "WAJIB sebelum publikasi",
  "OBBLIGATORIE prima della pubblicazione",
  "Questions for regulatory review",
];

function mdxFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return mdxFiles(p);
    return e.name.endsWith(".mdx") ? [p] : [];
  });
}

const offending = (src: string) => MARKERS.filter((m) => src.includes(m));

describe("no internal review note is published in an article", () => {
  const files = mdxFiles(ARTICLES_DIR);

  it("positive control: the scan reads the articles, including the PP 20/2026 one", () => {
    expect(files.length).toBeGreaterThan(500);
    const pp20 = readFileSync(
      join(
        ARTICLES_DIR,
        "tax/pp-20-2026-perubahan-investor-asing-indonesia.mdx",
      ),
      "utf8",
    );
    expect(pp20).toContain(
      "PP 20/2026: Dampak dan Perubahan Strategis bagi Investor Asing di Indonesia",
    );
  });

  it("fixture: the old internal section is caught", () => {
    const mdx =
      "## Catatan untuk Tim Surya\n\n⚠️ **Questions for regulatory review — WAJIB sebelum publikasi:**\n";
    expect(offending(mdx)).toEqual([
      "Catatan untuk Tim",
      "WAJIB sebelum publikasi",
      "Questions for regulatory review",
    ]);
  });

  it("no article carries an internal review marker", () => {
    const hits = files.flatMap((f) =>
      offending(readFileSync(f, "utf8")).map(
        (m) => `${relative(ARTICLES_DIR, f)}: ${m}`,
      ),
    );
    expect(hits).toEqual([]);
  });
});
