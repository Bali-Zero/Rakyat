import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

function walkMdx(dir: string): string[] {
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkMdx(full));
    } else if (entry.isFile() && entry.name.endsWith(".mdx")) {
      results.push(full);
    }
  }
  return results;
}

function bodyOf(raw: string): string {
  const m = raw.match(/^---\r?\n[\s\S]*?\r?\n---\r?\n([\s\S]*)$/);
  return m ? m[1] : raw;
}

const VISA_AGENT_LOCALES = ["", ".id", ".it", ".fr", ".ru"] as const;
const METV_LOCALES = ["", ".id", ".it"] as const;

describe("Sitewide zero retired molina.imigrasi.go.id guard", () => {
  it("zero articles across the entire MDX corpus reference retired molina.imigrasi.go.id", () => {
    const files = walkMdx(ARTICLES_DIR);
    expect(files.length).toBeGreaterThan(5000);

    const offenders: string[] = [];
    for (const file of files) {
      const raw = fs.readFileSync(file, "utf8");
      if (/molina\.imigrasi\.go\.id/i.test(raw)) {
        offenders.push(path.relative(ARTICLES_DIR, file));
      }
    }
    expect(offenders).toEqual([]);
  });

  it.each(VISA_AGENT_LOCALES)(
    "immigration/visa-agent-vs-diy-indonesia%s.mdx uses evisa.imigrasi.go.id and info@balizero.com",
    (suffix) => {
      const rel = `immigration/visa-agent-vs-diy-indonesia${suffix}.mdx`;
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      expect(raw).not.toMatch(/molina\.imigrasi\.go\.id/i);
      expect(raw).not.toMatch(/Molina\s*\(M-Visa\)/i);
      expect(raw).toContain("evisa.imigrasi.go.id");
      expect(raw).not.toContain("hello@balizero.com");
      expect(raw).toContain("info@balizero.com");
    },
  );

  it("immigration/visa-agent-vs-diy-indonesia.{id,it}.mdx keep canonical source_sha256 synced with EN body", () => {
    const enRaw = fs.readFileSync(
      path.join(ARTICLES_DIR, "immigration/visa-agent-vs-diy-indonesia.mdx"),
      "utf8",
    );
    const expectedSha = crypto
      .createHash("sha256")
      .update(bodyOf(enRaw))
      .digest("hex");

    for (const suffix of [".id", ".it"] as const) {
      const raw = fs.readFileSync(
        path.join(
          ARTICLES_DIR,
          `immigration/visa-agent-vs-diy-indonesia${suffix}.mdx`,
        ),
        "utf8",
      );
      const { data } = matter(raw);
      expect(data.source_sha256, suffix).toBe(expectedSha);
    }
  });

  it.each(METV_LOCALES)(
    "immigration/indonesias-multiple-entry-tourist-visa-what-expats-need-to-know-in-2025%s.mdx uses evisa.imigrasi.go.id",
    (suffix) => {
      const rel = `immigration/indonesias-multiple-entry-tourist-visa-what-expats-need-to-know-in-2025${suffix}.mdx`;
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      expect(raw).not.toMatch(/molina\.imigrasi\.go\.id/i);
      expect(raw).toContain("evisa.imigrasi.go.id");
    },
  );
});
