import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

// An article body wrapped in a code fence renders as its own MDX source: the
// reader sees "import {", "<Calculator" and the props as code, and no component
// renders (restaurant-business-guide.ru, fixed 2026-12-08).

const ARTICLES = join(__dirname, "articles");
const FRONTMATTER = /^---\s*\n([\s\S]*?)\n---\s*\n/;

function mdxFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return mdxFiles(path);
    return name.endsWith(".mdx") ? [path] : [];
  });
}

describe("article bodies are MDX, not a code block", () => {
  it("no article opens its body with a code fence", () => {
    const files = mdxFiles(ARTICLES);
    expect(files.length).toBeGreaterThan(500);
    const fenced = files
      .filter((path) => {
        const body = readFileSync(path, "utf8").replace(FRONTMATTER, "");
        const first = body.split("\n").find((line) => line.trim() !== "") ?? "";
        return /^\s*(```|~~~)/.test(first);
      })
      .map((path) => relative(ARTICLES, path));
    expect(fenced).toEqual([]);
  });
});
