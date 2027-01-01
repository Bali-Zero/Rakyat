import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const DIR = path.join(process.cwd(), "src/content/articles/immigration");

describe("indonesias-e-visa-overhaul ID/IT translations align with EN PR #3394 (C1/C2, E28A, evisa.imigrasi.go.id, zero C316/molina)", () => {
  it.each([
    {
      file: "indonesias-e-visa-overhaul-what-every-foreign-national-must-know-in-2026.id.mdx",
      locale: "id",
      expectedTerm: "Perombakan E-Visa Indonesia 2026",
    },
    {
      file: "indonesias-e-visa-overhaul-what-every-foreign-national-must-know-in-2026.it.mdx",
      locale: "it",
      expectedTerm: "Riforma E-Visa Indonesia 2026",
    },
  ])("$file removes legacy C316/molina and localizes frontmatter", ({ file, locale, expectedTerm }) => {
    const raw = fs.readFileSync(path.join(DIR, file), "utf8");
    const { data, content } = matter(raw);
    expect(data.locale).toBe(locale);
    expect(String(data.title)).toContain(expectedTerm);
    expect(String(data.seoDescription)).not.toContain("Understand Indonesia");
    expect(raw).not.toContain("C316");
    expect(raw).not.toContain("molina.imigrasi.go.id");
    expect(content).toContain("evisa.imigrasi.go.id");
    expect(content).toContain("E28A");
  });
});
