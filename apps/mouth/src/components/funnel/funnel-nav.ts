/**
 * Shared NavShell items for the 4 L1 funnels.
 *
 * Pattern: each funnel's NavShell shows Home + the other 3 siblings,
 * excluding self. So a visitor on /visa-oracle can jump to KBLI, Tax,
 * or Property directly — the previous nav omitted Property entirely.
 *
 * URLs match the real deployed routes (all absolute like HOME so
 * tax.balizero.com's /tax-calendar proxy rewrite never turns sibling
 * links into 404s):
 *  - visa:     https://balizero.com/visa-oracle
 *  - kbli:     https://balizero.com/kbli
 *  - tax:      https://tax.balizero.com/
 *  - property: https://balizero.com/property/eligibility
 */

type FunnelSlug = "visa" | "kbli" | "tax" | "property";

export interface NavItem {
  label: string;
  href: string;
}

const HOME: NavItem = { label: "Home", href: "https://balizero.com/" };

const SIBLINGS: Record<FunnelSlug, NavItem> = {
  visa: { label: "Visa", href: "https://balizero.com/visa-oracle" },
  kbli: { label: "KBLI", href: "https://balizero.com/kbli" },
  tax: { label: "Tax", href: "https://tax.balizero.com/" },
  property: {
    label: "Property",
    href: "https://balizero.com/property/eligibility",
  },
};

export function getFunnelNavItems(current: FunnelSlug): NavItem[] {
  return [
    HOME,
    ...(Object.keys(SIBLINGS) as FunnelSlug[])
      .filter((slug) => slug !== current)
      .map((slug) => SIBLINGS[slug]),
  ];
}
