import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

const CASES: ReadonlyArray<{
  file: string;
  locale: "id" | "fr" | "ru";
  mustMatchTitle: RegExp;
  mustMatchSeoTitle: RegExp;
  mustMatchSeoDesc: RegExp;
}> = [
  {
    file: "immigration/kitas-address-change-procedure.id.mdx",
    locale: "id",
    mustMatchTitle: /Mengubah Alamat pada KITAS/i,
    mustMatchSeoTitle: /Ubah Alamat KITAS/i,
    mustMatchSeoDesc: /pelaporan ke kantor imigrasi/i,
  },
  {
    file: "business/bali-villa-lease-without-pt-pma-legal-checks.id.mdx",
    locale: "id",
    mustMatchTitle: /Sewa Vila di Bali Tanpa PT PMA/i,
    mustMatchSeoTitle: /Sewa Vila Bali Tanpa PT PMA\? Cek Aspek Hukumnya Dulu/,
    mustMatchSeoDesc: /Bedakan hunian pribadi/i,
  },
  {
    file: "lifestyle/driving-license-bali-foreigners-2026.id.mdx",
    locale: "id",
    mustMatchTitle: /Surat Izin Mengemudi di Bali/i,
    mustMatchSeoTitle: /Cara Buat SIM di Bali/i,
    mustMatchSeoDesc: /SIM/i,
  },
  {
    file: "lifestyle/pharmacies-bali-guide.fr.mdx",
    locale: "fr",
    mustMatchTitle: /Pharmacies à Bali/i,
    mustMatchSeoTitle: /Pharmacies à Bali/i,
    mustMatchSeoDesc: /Médicaments sans ordonnance/i,
  },
  {
    file: "lifestyle/buying-vehicle-indonesia-foreigner.fr.mdx",
    locale: "fr",
    mustMatchTitle: /Acheter un scooter ou une voiture/i,
    mustMatchSeoTitle: /Acheter une moto ou voiture en Indonésie/i,
    mustMatchSeoDesc: /titulaires d'un KITAS/i,
  },
  {
    file: "lifestyle/atm-cash-limits-indonesia.fr.mdx",
    locale: "fr",
    mustMatchTitle: /Plafonds de retrait DAB/i,
    mustMatchSeoTitle: /Plafonds de retrait DAB en Indonésie/i,
    mustMatchSeoDesc: /distributeurs en Indonésie/i,
  },
  {
    file: "lifestyle/pharmacies-bali-guide.ru.mdx",
    locale: "ru",
    mustMatchTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoTitle: /лекарства с рецептом и без/,
    mustMatchSeoDesc: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/buying-vehicle-indonesia-foreigner.ru.mdx",
    locale: "ru",
    mustMatchTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoDesc: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/atm-cash-limits-indonesia.ru.mdx",
    locale: "ru",
    mustMatchTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoDesc: /[А-Яа-яЁё]{4,}/,
  },
  {
    file: "lifestyle/driving-license-foreigners.ru.mdx",
    locale: "ru",
    mustMatchTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoTitle: /[А-Яа-яЁё]{4,}/,
    mustMatchSeoDesc: /экзамен, этапы и правила для МВУ/,
  },
];

const ENGLISH_LEAK_RE =
  /\b(?:withdrawal limits|foreigners in indonesia|leasing a bali villa|address change|convert your foreign|prescription rules)\b/i;

describe("Multilingual localized frontmatter batch 2", () => {
  it.each(CASES)(
    "$file carries localized title, seoTitle (<=60) and body-aligned seoDescription (<=160) for locale $locale",
    ({ file, locale, mustMatchTitle, mustMatchSeoTitle, mustMatchSeoDesc }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      const { data } = matter(raw);
      const title = String(data.title ?? "").trim();
      const seoTitle = String(data.seoTitle ?? "").trim();
      const seoDescription = String(data.seoDescription ?? "").trim();

      expect(data.noIndex).not.toBe(true);
      expect(data.locale ?? data.lang).toBe(locale);
      expect(title).toMatch(mustMatchTitle);
      expect(seoTitle).toMatch(mustMatchSeoTitle);
      expect(seoDescription).toMatch(mustMatchSeoDesc);
      for (const value of [title, seoTitle, seoDescription]) {
        expect(value).not.toMatch(ENGLISH_LEAK_RE);
      }
      expect(seoTitle.length).toBeGreaterThanOrEqual(20);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDescription.length).toBeGreaterThanOrEqual(90);
      expect(seoDescription.length).toBeLessThanOrEqual(160);
      expect(seoDescription).not.toMatch(/(?:\.\.\.|…)$/);
      if (locale === "ru") {
        expect(seoDescription).not.toMatch(/обмен зарубежных прав/i);
      }
    },
  );
});
