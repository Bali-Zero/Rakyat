import { readdirSync, readFileSync } from "node:fs";
import { join, sep } from "node:path";
import { describe, expect, it } from "vitest";

const root = process.cwd();
const config = readFileSync(join(root, "next.config.ts"), "utf8");
const includes =
  /outputFileTracingIncludes:\s*\{([\s\S]*?)\n {2}\},/.exec(config)?.[1] ?? "";

describe("article files traced into the server functions", () => {
  it("lists them without a recursive glob", () => {
    // One `**` here is walked once per route, in parallel: the Vercel build
    // ran out of memory on 31 December 2026.
    expect(includes).toContain('"./src/content/articles/*/*.mdx"');
    expect(includes).not.toMatch(/"[^"\n]*\*\*[^"\n]*"/);
  });

  it("finds every article one folder deep, where that glob looks", () => {
    const articles = readdirSync(join(root, "src/content/articles"), {
      recursive: true,
      encoding: "utf8",
    }).filter((file) => file.endsWith(".mdx"));

    expect(articles.length).toBeGreaterThan(5000);
    expect(articles.filter((file) => file.split(sep).length !== 2)).toEqual([]);
  });
});
