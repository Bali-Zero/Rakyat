import { readdirSync, readFileSync, existsSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";
import { SERVICES_DATA } from "@/data/services_data";

/**
 * DK-20: articles link to /services/<slug> about 160 times (company, visa,
 * tax, property). That page is rendered from SERVICES_DATA and calls
 * notFound() when the slug is not one of its keys
 * ((blog)/services/[slug]/page.tsx), so a mistyped or renamed slug turns a
 * money-page link into a silent 404. This guard makes every article link to
 * /services/<slug> resolve: the slug must be a SERVICES_DATA key or a static
 * route folder under (blog)/services (e.g. compliance).
 *
 * Declared limits: reads the MDX as text, English files and their
 * .id/.it/.fr/.ru twins. Matches Markdown links "](/services/<slug>" only;
 * the bare "/services" index is not checked. Anchors and query strings after
 * the slug are ignored.
 */
const ARTICLES_DIR = join(__dirname, "articles");
const SERVICES_ROUTE_DIR = join(__dirname, "..", "app", "(blog)", "services");
const SERVICE_LINK = /\]\(\/services\/([^)\s#?/]*)/g;

function mdxFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return mdxFiles(p);
    return e.name.endsWith(".mdx") ? [p] : [];
  });
}

/** Folders under (blog)/services that are real routes, not [slug] or (group). */
function staticServiceRoutes(): string[] {
  return readdirSync(SERVICES_ROUTE_DIR, { withFileTypes: true })
    .filter(
      (e) =>
        e.isDirectory() &&
        !/^[[(]/.test(e.name) &&
        existsSync(join(SERVICES_ROUTE_DIR, e.name, "page.tsx")),
    )
    .map((e) => e.name);
}

const serviceSlugs = (src: string) =>
  [...src.matchAll(SERVICE_LINK)].map((m) => m[1]);

const unresolved = (src: string, valid: ReadonlySet<string>) =>
  serviceSlugs(src).filter((slug) => !valid.has(slug));

const VALID = new Set([
  ...Object.keys(SERVICES_DATA),
  ...staticServiceRoutes(),
]);

describe("article links to /services/<slug> resolve to a real page", () => {
  const files = mdxFiles(ARTICLES_DIR);
  const links = files.flatMap((f) =>
    serviceSlugs(readFileSync(f, "utf8")).map((slug) => ({ f, slug })),
  );

  it("positive control: the scan reads the articles and their service links", () => {
    expect(files.length).toBeGreaterThan(500);
    expect(links.length).toBeGreaterThanOrEqual(150);
    for (const slug of ["company", "visa", "tax", "property"]) {
      expect(links.some((l) => l.slug === slug)).toBe(true);
    }
  });

  it("positive control: the valid set holds the data keys and static routes", () => {
    for (const slug of ["company", "visa", "tax", "property", "compliance"]) {
      expect(VALID.has(slug)).toBe(true);
    }
    expect(VALID.has("[slug]")).toBe(false);
  });

  it("fixture: an MDX link to a slug that does not exist is caught", () => {
    const mdx =
      '<InfoCard variant="tip" title="T">\n\n[See it](/services/tidak-ada).\n\n</InfoCard>\n';
    expect(unresolved(mdx, VALID)).toEqual(["tidak-ada"]);
    expect(unresolved("[x](/services/)", VALID)).toEqual([""]);
  });

  it("fixture: links to existing slugs, with anchor or query, pass", () => {
    expect(
      unresolved(
        "[a](/services/visa) [b](/services/tax#faq) [c](/services/company?x=y) [d](/services/compliance)",
        VALID,
      ),
    ).toEqual([]);
  });

  it("every /services/<slug> link in an article resolves", () => {
    const offenders = links
      .filter((l) => !VALID.has(l.slug))
      .map((l) => `${relative(ARTICLES_DIR, l.f)} -> /services/${l.slug}`);
    expect(offenders).toEqual([]);
  });
});
