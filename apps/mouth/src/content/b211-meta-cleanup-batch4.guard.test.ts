import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const BASE = path.join(process.cwd(), "src/content/articles/immigration");

const FILES = [
  ["kitas-for-digital-nomads-reality.mdx", "https://balizero.com/visas/kitas-for-digital-nomads-reality"],
  ["kitas-for-digital-nomads-reality.id.mdx", "https://balizero.com/id/visas/kitas-for-digital-nomads-reality"],
  ["kitas-for-digital-nomads-reality.it.mdx", "https://balizero.com/it/visas/kitas-for-digital-nomads-reality"],
  ["kitas-for-digital-nomads-reality.fr.mdx", "https://balizero.com/fr/visas/kitas-for-digital-nomads-reality"],
  ["kitas-for-digital-nomads-reality.ru.mdx", "https://balizero.com/ru/visas/kitas-for-digital-nomads-reality"],
  ["visa-agent-vs-diy-indonesia.mdx", "https://balizero.com/visas/visa-agent-vs-diy-indonesia"],
  ["visa-agent-vs-diy-indonesia.id.mdx", "https://balizero.com/id/visas/visa-agent-vs-diy-indonesia"],
  ["visa-agent-vs-diy-indonesia.it.mdx", "https://balizero.com/it/visas/visa-agent-vs-diy-indonesia"],
  ["visa-agent-vs-diy-indonesia.fr.mdx", "https://balizero.com/fr/visas/visa-agent-vs-diy-indonesia"],
  ["visa-agent-vs-diy-indonesia.ru.mdx", "https://balizero.com/ru/visas/visa-agent-vs-diy-indonesia"],
] as const;

describe("B211/B211A metadata cleanup & FR/RU localization guard (batch 4)", () => {
  it.each(FILES)("%s drops obsolete B211/B211A from SEO meta and uses canonical %s", (fname, expectedCanonical) => {
    const { data } = matter(fs.readFileSync(path.join(BASE, fname), "utf-8"));
    const metaFields = [data.title, data.description, data.excerpt, data.seoTitle, data.seoDescription]
      .filter(Boolean)
      .join(" ");
    expect(metaFields).not.toMatch(/\bB211A?\b/);
    expect(data.canonicalUrl).toBe(expectedCanonical);
  });

  it("localizes FR and RU titles & meta descriptions (no English leakage)", () => {
    for (const fname of ["kitas-for-digital-nomads-reality.fr.mdx", "visa-agent-vs-diy-indonesia.fr.mdx"]) {
      const { data } = matter(fs.readFileSync(path.join(BASE, fname), "utf-8"));
      expect(String(data.title)).not.toMatch(/Every Visa Option|When to Hire Help/);
      expect(String(data.seoTitle)).not.toMatch(/Compared$|Comparison$/);
    }
    for (const fname of ["kitas-for-digital-nomads-reality.ru.mdx", "visa-agent-vs-diy-indonesia.ru.mdx"]) {
      const { data } = matter(fs.readFileSync(path.join(BASE, fname), "utf-8"));
      expect(String(data.title)).toMatch(/[А-Яа-яЁё]/);
      expect(String(data.seoDescription)).toMatch(/[А-Яа-яЁё]/);
    }
  });
});
