import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { expect, it, vi } from "vitest";
import { normalizeCategory } from "@/lib/blog/categories";
import { resolveSitemap } from "next/dist/build/webpack/loaders/metadata/resolve-route-data";

// Exercise sitemap.ts itself while deliberately keeping the expected corpus
// independent of articles.ts's locale helpers.  The backend is unavailable in
// this test by design: it proves the checked-in Magazine inventory, which is
// the only source capable of advertising translated MDX URLs.
vi.mock("next/cache", () => ({ unstable_cache: <T>(fn: T) => fn }));
vi.mock("@/lib/kbli-data.server", () => ({
  getAllCodes: () => [],
  getSections: () => [],
}));
vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn(), warn: vi.fn() } }));
vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline in test")));

const ARTICLES = path.join(process.cwd(), "src/content/articles");
const BASE_URL = "https://balizero.com";
const LANGUAGES = ["id", "it", "ru", "fr"];

function eligibleFile(file: string, locale: string): boolean {
  try {
    const { data } = matter(fs.readFileSync(file, "utf8"), {});
    return (
      (data.status === undefined || data.status === "published") &&
      !data.noIndex &&
      (!data.locale || data.locale === locale)
    );
  } catch {
    return false;
  }
}

function expectedMagazineUrls() {
  const expected = new Map<string, Record<string, string>>();
  const articlePaths = new Set<string>();
  const homeLanguages: Record<string, string> = {
    en: BASE_URL,
    id: `${BASE_URL}/id`,
    it: `${BASE_URL}/it`,
    ru: `${BASE_URL}/ru`,
    fr: `${BASE_URL}/fr`,
    "x-default": BASE_URL,
  };
  for (const url of [
    BASE_URL,
    `${BASE_URL}/id`,
    `${BASE_URL}/it`,
    `${BASE_URL}/ru`,
    `${BASE_URL}/fr`,
  ]) {
    expected.set(url, homeLanguages);
  }
  const secondHomeLanguages: Record<string, string> = {
    en: `${BASE_URL}/visa/second-home`,
    it: `${BASE_URL}/visa/second-home/it`,
    id: `${BASE_URL}/visa/second-home/id`,
    "x-default": `${BASE_URL}/visa/second-home`,
  };
  for (const url of [
    `${BASE_URL}/visa/second-home`,
    `${BASE_URL}/visa/second-home/it`,
    `${BASE_URL}/visa/second-home/id`,
  ]) {
    expected.set(url, secondHomeLanguages);
  }
  const companyServiceLanguages: Record<string, string> = {
    en: `${BASE_URL}/services/company`,
    it: `${BASE_URL}/it/services/company`,
    id: `${BASE_URL}/id/services/company`,
    fr: `${BASE_URL}/fr/services/company`,
    ru: `${BASE_URL}/ru/services/company`,
    "x-default": `${BASE_URL}/services/company`,
  };
  for (const url of [
    `${BASE_URL}/services/company`,
    `${BASE_URL}/it/services/company`,
    `${BASE_URL}/id/services/company`,
    `${BASE_URL}/fr/services/company`,
    `${BASE_URL}/ru/services/company`,
  ]) {
    expected.set(url, companyServiceLanguages);
  }
  const kbliForeignLanguages: Record<string, string> = {
    en: `${BASE_URL}/kbli/foreign-ownership-index`,
    id: `${BASE_URL}/id/kbli`,
    it: `${BASE_URL}/it/kbli`,
    ru: `${BASE_URL}/ru/kbli`,
    fr: `${BASE_URL}/fr/kbli`,
    "x-default": `${BASE_URL}/kbli/foreign-ownership-index`,
  };
  for (const url of [
    `${BASE_URL}/kbli/foreign-ownership-index`,
    `${BASE_URL}/id/kbli`,
    `${BASE_URL}/it/kbli`,
    `${BASE_URL}/ru/kbli`,
    `${BASE_URL}/fr/kbli`,
  ]) {
    expected.set(url, kbliForeignLanguages);
  }
  const visaServiceLanguages: Record<string, string> = {
    en: `${BASE_URL}/services/visa`,
    it: `${BASE_URL}/it/services/visa`,
    id: `${BASE_URL}/id/services/visa`,
    fr: `${BASE_URL}/fr/services/visa`,
    ru: `${BASE_URL}/ru/services/visa`,
    "x-default": `${BASE_URL}/services/visa`,
  };
  for (const url of [
    `${BASE_URL}/services/visa`,
    `${BASE_URL}/it/services/visa`,
    `${BASE_URL}/id/services/visa`,
    `${BASE_URL}/fr/services/visa`,
    `${BASE_URL}/ru/services/visa`,
  ]) {
    expected.set(url, visaServiceLanguages);
  }
  const propertyServiceLanguages: Record<string, string> = {
    en: `${BASE_URL}/services/property`,
    it: `${BASE_URL}/it/services/property`,
    fr: `${BASE_URL}/fr/services/property`,
    id: `${BASE_URL}/id/services/property`,
    ru: `${BASE_URL}/ru/services/property`,
    "x-default": `${BASE_URL}/services/property`,
  };
  for (const url of [
    `${BASE_URL}/services/property`,
    `${BASE_URL}/it/services/property`,
    `${BASE_URL}/fr/services/property`,
    `${BASE_URL}/id/services/property`,
    `${BASE_URL}/ru/services/property`,
  ]) {
    expected.set(url, propertyServiceLanguages);
  }
  const taxServiceLanguages: Record<string, string> = {
    en: `${BASE_URL}/services/tax`,
    it: `${BASE_URL}/it/services/tax`,
    id: `${BASE_URL}/id/services/tax`,
    fr: `${BASE_URL}/fr/services/tax`,
    ru: `${BASE_URL}/ru/services/tax`,
    "x-default": `${BASE_URL}/services/tax`,
  };
  for (const url of [
    `${BASE_URL}/services/tax`,
    `${BASE_URL}/it/services/tax`,
    `${BASE_URL}/id/services/tax`,
    `${BASE_URL}/fr/services/tax`,
    `${BASE_URL}/ru/services/tax`,
  ]) {
    expected.set(url, taxServiceLanguages);
  }
  for (const folder of fs.readdirSync(ARTICLES, { withFileTypes: true })) {
    if (!folder.isDirectory()) continue;
    const dir = path.join(ARTICLES, folder.name);
    const names = new Set(fs.readdirSync(dir));
    for (const name of names) {
      if (!/^[a-z0-9][a-z0-9-]*\.mdx$/.test(name)) continue;
      const slug = name.slice(0, -4);
      const bare = `${BASE_URL}/${normalizeCategory(folder.name)}/${slug}`;
      articlePaths.add(bare);
      if (slug === "test-article" || !eligibleFile(path.join(dir, name), "en"))
        continue;
      const languages: Record<string, string> = { en: bare };
      for (const locale of LANGUAGES) {
        const filename = `${slug}.${locale}.mdx`;
        if (
          names.has(filename) &&
          eligibleFile(path.join(dir, filename), locale)
        ) {
          languages[locale] =
            `${BASE_URL}/${locale}/${normalizeCategory(folder.name)}/${slug}`;
        }
      }
      const alternates =
        Object.keys(languages).length > 1
          ? { ...languages, "x-default": bare }
          : {};
      for (const url of Object.values(languages)) expected.set(url, alternates);
    }
  }
  return { expected, articlePaths };
}

const { default: sitemap } = await import("./sitemap");

it("serializes exactly the indexable article URLs and their reciprocal alternate sets", async () => {
  const xml = resolveSitemap(await sitemap());
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  expect(doc.querySelector("parsererror")).toBeNull();
  const { expected, articlePaths } = expectedMagazineUrls();
  const seen = new Set<string>();
  const errors: string[] = [];
  const sitemapNS = "http://www.sitemaps.org/schemas/sitemap/0.9";
  const xhtmlNS = "http://www.w3.org/1999/xhtml";
  // A static NodeList avoids traversing a live collection for every row.
  for (const row of doc.querySelectorAll("url")) {
    const url =
      row.getElementsByTagNameNS(sitemapNS, "loc")[0]?.textContent || "";
    if (seen.has(url)) errors.push("duplicate location " + url);
    seen.add(url);
    const links = Array.from(row.getElementsByTagNameNS(xhtmlNS, "link"));
    if (!expected.has(url)) {
      if (articlePaths.has(url) || url.includes("?lang=") || links.length) {
        errors.push("unexpected article " + url);
      }
      continue;
    }
    const wanted = expected.get(url)!;
    const actual = links.map(
      (link) =>
        [link.getAttribute("hreflang"), link.getAttribute("href")] as const,
    );
    if (
      new Set(actual.map(([l]) => l)).size !== actual.length ||
      actual.length !== Object.keys(wanted).length ||
      actual.some(([l, href]) => !l || wanted[l] !== href)
    )
      errors.push("wrong alternates " + url);
  }
  expect(errors).toEqual([]);
  expect([...expected.keys()].filter((url) => !seen.has(url))).toEqual([]);
  expect([...expected.keys()].some((url) => url.includes("/it/"))).toBe(true);
  expect([...expected.keys()].some((url) => url.includes("?lang="))).toBe(
    false,
  );
}, 120_000);
