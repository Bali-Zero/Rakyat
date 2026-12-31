import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

const CASES: ReadonlyArray<{
  file: string;
  locale: "id" | "fr" | "ru";
  mustMatch: RegExp;
}> = [
  {
    file: "immigration/kitas-address-change-procedure.id.mdx",
    locale: "id",
    mustMatch: /Ubah Alamat KITAS/i,
  },
  {
    file: "business/bali-villa-lease-without-pt-pma-legal-checks.id.mdx",
    locale: "id",
    mustMatch: /Sewa Vila Bali Tanpa PT PMA/i,
  },
  {
    file: "lifestyle/driving-license-bali-foreigners-2026.id.mdx",
    locale: "id",
    mustMatch: /Cara Buat SIM di Bali/i,
  },
  {
    file: "lifestyle/pharmacies-bali-guide.fr.mdx",
    locale: "fr",
    mustMatch: /Pharmacies à Bali/i,
  },
  {
    file: "lifestyle/buying-vehicle-indonesia-foreigner.fr.mdx",
    locale: "fr",
    mustMatch: /Acheter Moto ou Voiture/i,
  },
  {
    file: "lifestyle/atm-cash-limits-indonesia.fr.mdx",
    locale: "fr",
    mustMatch: /Plafonds DAB Indonésie/i,
  },
  {
    file: "lifestyle/pharmacies-bali-guide.ru.mdx",
    locale: "ru",
    mustMatch: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/buying-vehicle-indonesia-foreigner.ru.mdx",
    locale: "ru",
    mustMatch: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/atm-cash-limits-indonesia.ru.mdx",
    locale: "ru",
    mustMatch: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/driving-license-foreigners.ru.mdx",
    locale: "ru",
    mustMatch: /[А-Яа-яЁё]{4,}/,
  },
];

describe("Multilingual localized frontmatter batch 2", () => {
  it.each(CASES)(
    "$file carries localized seoTitle (<=60) and seoDescription (<=160)",
    ({ file, mustMatch }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      const { data } = matter(raw);
      const seoTitle = String(data.seoTitle ?? "").trim();
      const seoDescription = String(data.seoDescription ?? "").trim();

      expect(data.noIndex).not.toBe(true);
      expect(seoTitle).toMatch(mustMatch);
      expect(seoTitle.length).toBeGreaterThanOrEqual(20);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDescription.length).toBeGreaterThanOrEqual(90);
      expect(seoDescription.length).toBeLessThanOrEqual(160);
      expect(seoDescription.endsWith("...")).toBe(false);
    },
  );
});
