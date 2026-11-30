import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * "#1" is a rank claim, and no source backs it: llms.txt dropped it for that
 * reason (#436) while the homepage and root metadata went on serving it in the
 * title, Open Graph and description.
 *
 * Declared limits: reads the `metadata` export as text (the root layout loads
 * fonts and cannot be imported here), so it sees every field of it, Twitter
 * included. It reads these two files only, and "#1" only; the client count in
 * the same sentences is a separate question.
 */
const FILES = {
  "layout.tsx": [
    '"Bali Zero | Visa & Business Experts in Bali, Indonesia"',
    "\"Bali's AI-powered visa agency. ",
  ],
  "(marketing)/page.tsx": [
    '"Bali Zero | Visa & PT PMA Experts in Bali, Indonesia"',
  ],
};
const RANK = /#\s?1\b/;

const metadataOf = (file: string) => {
  const src = readFileSync(join(__dirname, file), "utf8");
  const start = src.indexOf("export const metadata: Metadata = {");
  const end = src.indexOf("\n};", start);
  return start < 0 || end < 0 ? "" : src.slice(start, end);
};

describe.each(Object.entries(FILES))("%s metadata", (file, kept) => {
  const block = metadataOf(file);

  it("positive control: the block read carries the titles it serves", () => {
    expect(block).toContain("openGraph: {");
    expect(block).toContain("description:");
    for (const text of kept) expect(block).toContain(text);
  });

  it("claims no rank", () => {
    expect(block).not.toMatch(RANK);
  });
});

it("the rule catches the sentences it was written for, and spares a price", () => {
  expect("Bali Zero | #1 Visa & PT PMA Experts").toMatch(RANK);
  expect("Bali's #1 AI-powered visa agency").toMatch(RANK);
  expect("Practice #12, colour #1a1a1a").not.toMatch(RANK);
});
