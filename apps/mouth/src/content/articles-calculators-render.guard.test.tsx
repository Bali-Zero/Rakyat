import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

import { renderMDXBody } from "@/components/blog/MDXContentRSC";
import { stripImports } from "@/lib/blog/strip-imports";

// Every article with a <Calculator> must render on the server and show a
// computed result. Machine translation once rewrote calculator code
// ("required: kefalse", "Math.mente", status="aktif"): the page lost its
// calculator, or its whole body, with no test failing (fixed 2026-12-08).

const ROOT = path.join(__dirname, "articles");

function calculatorArticles(dir: string): string[] {
  return fs.readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (fs.statSync(full).isDirectory()) return calculatorArticles(full);
    return name.endsWith(".mdx") &&
      fs.readFileSync(full, "utf8").includes("<Calculator")
      ? [full]
      : [];
  });
}

describe("article calculators render and compute", () => {
  it("every article with a calculator renders it with a result", async () => {
    const files = calculatorArticles(ROOT);
    expect(files.length).toBeGreaterThan(150);
    const broken: string[] = [];
    for (const file of files) {
      const rel = path.relative(ROOT, file);
      let html: string;
      try {
        const { content } = matter(fs.readFileSync(file, "utf8"));
        html = renderToStaticMarkup(
          <>{await renderMDXBody(stripImports(content))}</>,
        );
      } catch (error) {
        broken.push(`${rel}: throws ${String((error as Error).message).slice(0, 80)}`);
        continue;
      }
      if (!html.includes('data-mdx-calculator-rsc="true"')) {
        broken.push(`${rel}: no calculator`);
      } else if (html.includes("No calculator result found")) {
        broken.push(`${rel}: no result`);
      }
    }
    expect(broken).toEqual([]);
  }, 180_000);
});
