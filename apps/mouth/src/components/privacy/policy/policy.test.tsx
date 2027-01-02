import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { isR19Route } from "@/components/r19/routePolicy";
import { LOCALE_NAMES, LOCALES } from "@/i18n/types";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { POLICIES, POLICY_ALTERNATES, policyPath } from "./index";
import { PrivacyPolicy } from "./PrivacyPolicy";
import { metadata as en } from "@/app/(blog)/privacy/page";
import { metadata as fr } from "@/app/(blog)/fr/privacy/page";
import { metadata as id } from "@/app/(blog)/id/privacy/page";
import { metadata as it_ } from "@/app/(blog)/it/privacy/page";
import { metadata as ru } from "@/app/(blog)/ru/privacy/page";
import type { Policy, PolicyBlock } from "./types";

const METADATA = { en, id, it: it_, ru, fr };

const shapeOf = (block: PolicyBlock) =>
  "list" in block
    ? `list ${block.list.length}`
    : "table" in block
      ? `table ${block.table.head.length} x ${block.table.rows.map((row) => row.length).join()}`
      : Object.keys(block)[0];
const shape = (policy: Policy) =>
  policy.sections.map((s) => s.blocks.map(shapeOf));
const numbers = (policy: Policy) =>
  policy.sections.map((s) =>
    (JSON.stringify(s.blocks).match(/\d+/g) ?? []).sort(),
  );
const companies = (policy: Policy) =>
  policy.sections[3].blocks.flatMap((b) =>
    "table" in b ? b.table.rows.map(([name]) => name) : [],
  );

describe.each(LOCALES)("the privacy policy in %s", (locale) => {
  it("says as much as the English one, with the same numbers and companies", () => {
    expect(shape(POLICIES[locale])).toEqual(shape(POLICIES.en));
    expect(numbers(POLICIES[locale])).toEqual(numbers(POLICIES.en));
    expect(companies(POLICIES[locale])).toEqual(companies(POLICIES.en));
  });

  it("has its own page, in the site's look, with every language one click away", () => {
    const { container } = render(<PrivacyPolicy locale={locale} />);
    expect(container.firstElementChild).toHaveAttribute("lang", locale);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      POLICIES[locale].title,
    );
    expect(screen.getByRole("link", { current: "page" })).toHaveTextContent(
      LOCALE_NAMES[locale],
    );
    const menu = { en: "Languages", id: "Bahasa", it: "Lingue", ru: "Языки" };
    expect(
      screen.getByRole("navigation", {
        name: { ...menu, fr: "Langues" }[locale],
      }),
    ).toBeInTheDocument();
    for (const other of LOCALES)
      expect(
        screen.getByRole("link", { name: LOCALE_NAMES[other] }),
      ).toHaveAttribute("href", policyPath(other));
    expect(container.textContent).not.toMatch(/\*\*|\]\(/);
    expect(document.documentElement).toHaveAttribute("lang", locale);
    expect(isR19Route(policyPath(locale))).toBe(true);
  });

  it("is open to visitors, and tells search engines its own language and address", () => {
    const address = `https://balizero.com${policyPath(locale)}`;
    expect(classifyTwoSegmentPath(policyPath(locale))).toBe("pass");
    expect(POLICY_ALTERNATES[locale]).toBe(address);
    const { title, alternates, openGraph, twitter } = METADATA[locale];
    expect(alternates).toEqual({
      canonical: address,
      languages: POLICY_ALTERNATES,
    });
    expect(title).toBe(POLICIES[locale].title);
    expect(openGraph).toMatchObject({
      url: address,
      locale: expect.stringMatching(new RegExp(`^${locale}_`)),
      description: POLICIES[locale].description,
    });
    expect(twitter?.title).toContain(POLICIES[locale].title);
  });
});
