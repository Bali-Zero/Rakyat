import { readFileSync } from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const LAND_CERT_LOCALES = [
  {
    relPath: "property/land-certificates-indonesia-guide.id.mdx",
    expectedCanonical: "https://balizero.com/id/property/land-certificates-indonesia-guide",
    forbidFive: /lima jenis sertifikat tanah utama/i,
    mustIncludeFour: /empat sertifikat tanah utama/i,
    mustIncludeAjbNotCert: /bukan sertifikat kepemilikan/i,
  },
  {
    relPath: "property/land-certificates-indonesia-guide.it.mdx",
    expectedCanonical: "https://balizero.com/it/property/land-certificates-indonesia-guide",
    forbidFive: /five main land certificate|cinque principali/i,
    mustIncludeFour: /quattro certificati fondiari principali/i,
    mustIncludeAjbNotCert: /non un certificato di proprietà/i,
  },
  {
    relPath: "property/land-certificates-indonesia-guide.fr.mdx",
    expectedCanonical: "https://balizero.com/fr/property/land-certificates-indonesia-guide",
    forbidFive: /five main land certificate|cinq principaux/i,
    mustIncludeFour: /quatre certificats fonciers principaux/i,
    mustIncludeAjbNotCert: /non un certificat de propriété/i,
  },
  {
    relPath: "property/land-certificates-indonesia-guide.ru.mdx",
    expectedCanonical: "https://balizero.com/ru/property/land-certificates-indonesia-guide",
    forbidFive: /five main land certificate|пять основных/i,
    mustIncludeFour: /четыре основных земельных сертификата/i,
    mustIncludeAjbNotCert: /не является сертификатом собственности/i,
  },
] as const;

const RENTAL_TAX_LOCALES = [
  {
    relPath: "property/rental-income-tax.id.mdx",
    expectedCanonical: "https://balizero.com/id/property/rental-income-tax",
    forbidEnglish: /\b(Rental Income Tax|Landlord Guide|How is rental)\b/i,
  },
  {
    relPath: "property/rental-income-tax.it.mdx",
    expectedCanonical: "https://balizero.com/it/property/rental-income-tax",
    forbidEnglish: /\b(Rental Income Tax|Landlord Guide|How is rental)\b/i,
  },
  {
    relPath: "property/rental-income-tax.fr.mdx",
    expectedCanonical: "https://balizero.com/fr/property/rental-income-tax",
    forbidEnglish: /\b(Rental Income Tax|Landlord Guide|How is rental)\b/i,
  },
  {
    relPath: "property/rental-income-tax.ru.mdx",
    expectedCanonical: "https://balizero.com/ru/property/rental-income-tax",
    forbidEnglish: /\b(Rental Income Tax|Landlord Guide|How is rental)\b/i,
  },
] as const;

describe("Unit 88: localized land-certificates & rental-income-tax (ID/IT/FR/RU) metadata and AI snippet precision", () => {
  it.each(LAND_CERT_LOCALES)(
    "$relPath has localized metadata, live canonicalUrl, <=60ch seoTitle, <=155ch seoDescription, and four-certificates + AJB-not-ownership precision",
    ({ relPath, expectedCanonical, forbidFive, mustIncludeFour, mustIncludeAjbNotCert }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);
      const seoTitle = String(data.seoTitle ?? "");
      const seoDesc = String(data.seoDescription ?? "");
      expect(seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDesc.length).toBeGreaterThanOrEqual(110);
      expect(seoDesc.length).toBeLessThanOrEqual(155);

      const excerpt = String(data.excerpt ?? "");
      const snippet = String(data.aiOptimization?.answerSnippet ?? "");
      const primaryQ = String(data.aiOptimization?.primaryQuestion ?? "");
      expect(excerpt).not.toMatch(forbidFive);
      expect(snippet).not.toMatch(forbidFive);
      expect(snippet).toMatch(mustIncludeFour);
      expect(snippet).toMatch(mustIncludeAjbNotCert);
      expect(snippet.endsWith("...")).toBe(false);
      expect(snippet.endsWith(".")).toBe(true);
      expect(primaryQ).not.toMatch(/^What are the types/i);
    },
  );

  it.each(RENTAL_TAX_LOCALES)(
    "$relPath has native localized title, <=60ch seoTitle, <=155ch seoDescription, localized primaryQuestion, and live canonicalUrl",
    ({ relPath, expectedCanonical, forbidEnglish }) => {
      const raw = readFileSync(path.join(ARTICLES_ROOT, relPath), "utf8");
      const { data } = matter(raw);

      expect(data.canonicalUrl).toBe(expectedCanonical);
      const title = String(data.title ?? "");
      const seoTitle = String(data.seoTitle ?? "");
      const seoDesc = String(data.seoDescription ?? "");
      const primaryQ = String(data.aiOptimization?.primaryQuestion ?? "");

      expect(title).not.toMatch(forbidEnglish);
      expect(seoTitle).not.toMatch(forbidEnglish);
      expect(primaryQ).not.toMatch(forbidEnglish);
      expect(seoTitle.length).toBeGreaterThanOrEqual(35);
      expect(seoTitle.length).toBeLessThanOrEqual(60);
      expect(seoDesc.length).toBeGreaterThanOrEqual(110);
      expect(seoDesc.length).toBeLessThanOrEqual(155);
      expect(seoDesc.endsWith("...")).toBe(false);
    },
  );
});
