// Search results cut a title near 60 characters and a description near 155.
// /property served 79 / 171, the homepage description 156 and
// /services/compliance 175, so the snippet lost its end. This guard holds the
// three to the limits. The title is measured as served: with the root
// template where the page goes through it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { metadata as property } from "./(blog)/property/page";
import { metadata as compliance } from "./(blog)/services/compliance/page";

const TITLE_LIMIT = 60;
const DESCRIPTION_LIMIT = 155;

const read = (file: string) => readFileSync(join(__dirname, file), "utf8");

// The homepage pulls the whole R19 tree in, and the root layout loads fonts:
// both are read as text.
const home = read("(marketing)/page.tsx");
const homeTitle = home.match(/title: \{\s*absolute: "([^"]+)"/)?.[1] ?? "";
const homeDescription =
  home.match(
    /metadata: Metadata = \{[\s\S]*?\n {2}description:\s*"([^"]+)"/,
  )?.[1] ?? "";
const template = read("layout.tsx").match(/template: "([^"]+)"/)?.[1] ?? "";

const PAGES = [
  {
    route: "/",
    title: homeTitle,
    description: homeDescription,
  },
  {
    route: "/property",
    title: template.replace("%s", String(property.title)),
    description: String(property.description),
  },
  {
    // services/layout.tsx declares a title, so the root template stops there.
    route: "/services/compliance",
    title: String(compliance.title),
    description: String(compliance.description),
  },
];

describe("served metadata fits the search snippet", () => {
  it("positive control: the texts read are the ones the pages serve", () => {
    expect(template).toBe("%s | Bali Zero");
    expect(homeTitle).toContain("Visa & PT PMA Experts");
    expect(homeDescription).toMatch(/^Indonesia's AI-powered visa agency\. /);
    expect(PAGES[1].title).toMatch(
      /^Property Services in Bali .*\| Bali Zero$/,
    );
    expect(PAGES[2].title).toBe("Indonesia Compliance Retainer | Bali Zero");
  });

  it.each(PAGES)("$route title", ({ title }) => {
    expect(title.length).toBeGreaterThan(0);
    expect(title.length).toBeLessThanOrEqual(TITLE_LIMIT);
  });

  it.each(PAGES)("$route description", ({ description }) => {
    expect(description.length).toBeGreaterThan(50);
    expect(description.length).toBeLessThanOrEqual(DESCRIPTION_LIMIT);
  });

  // Shortening must not cut the end of a description: each is held to its
  // exact served ending. DK-21 removes the unsourced client figure page by
  // page; the claim-5000 guards hold its absence.
  it("holds the served ending of the homepage and /property descriptions", () => {
    expect(PAGES[0].description).toMatch(/Serving clients since 2020\.$/);
    expect(PAGES[1].description).toMatch(/Serving clients since 2020\.$/);
  });
});
