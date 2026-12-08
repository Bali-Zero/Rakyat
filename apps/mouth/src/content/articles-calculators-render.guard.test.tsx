import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

import { renderMDXBody } from "@/components/blog/MDXContentRSC";
import { stripImports } from "@/lib/blog/strip-imports";

// Every article with a <Calculator> must render on the server and show a
// computed result. Machine translation once rewrote calculator code
// ("required: kefalse", "Math.mente", status="aktif", severity "tinggi"):
// the page lost its calculator, or its whole body, with no test failing
// (fixed 2026-12-08).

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

// A key LegalDecoder does not know no longer throws, it falls back; so a
// translated key ("tinggi") would print a wrong impact label instead.
describe("LegalDecoder keys stay in their source language", () => {
  it("every LegalDecoder status and section severity is a key it knows", () => {
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const name of fs.readdirSync(dir)) {
        const full = path.join(dir, name);
        if (fs.statSync(full).isDirectory()) walk(full);
        else if (name.endsWith(".mdx")) files.push(full);
      }
    };
    walk(ROOT);
    const unknown: string[] = [];
    let seen = 0;
    for (const file of files) {
      const source = fs.readFileSync(file, "utf8");
      for (const block of source.match(/<LegalDecoder\b[\s\S]*?\/>/g) ?? []) {
        for (const [, key, value] of block.matchAll(
          /\b(status=|severity:\s*)"([^"]*)"/g,
        )) {
          seen++;
          const known = key.startsWith("status")
            ? ["active", "amended", "revoked"]
            : ["low", "medium", "high"];
          if (!known.includes(value)) {
            unknown.push(`${path.relative(ROOT, file)}: ${key}"${value}"`);
          }
        }
      }
    }
    expect(seen).toBeGreaterThan(50);
    expect(unknown).toEqual([]);
  });
});
