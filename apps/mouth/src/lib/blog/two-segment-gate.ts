import { SERVICES_DATA } from "@/data/services_data";
import { getAllVideoShorts } from "@/lib/video-shorts";

import { CATEGORY_SEO } from "./category-seo";

/**
 * The status gate for two-segment public URLs.
 *
 * `(blog)/[category]/[slug]` catches every two-segment path no real route
 * owns, and its `loading.tsx` wraps that page in a Suspense boundary, so the
 * response head (HTTP 200) goes out before the page can call `notFound()`.
 * The article keeps that skeleton because it halves the wait after a click, so
 * the status has to be decided before rendering, and that is `proxy.ts`'s job.
 */

/**
 * Every two-segment route the app really serves on the public domain,
 * `[category]/[slug]` excluded. `"*"` means the second segment is a dynamic
 * parameter. The table is a mirror of `src/app`, and `two-segment-gate.test.ts`
 * recomputes it from the file tree in both directions: a route added without
 * a row here turns that test red instead of turning the URL into a 404.
 *
 * Paths the proxy has already redirected by the time the gate runs (the
 * workspace routes in INTERNAL_ROUTES, /portal, /chat, /api) are not listed.
 */
export const PUBLIC_TWO_SEGMENT_ROUTES: Readonly<
  Record<string, readonly string[] | "*">
> = {
  assessment: ["briefing"],
  book: "*",
  business: ["pt-pma-cost-calculator"],
  fr: ["cookies", "kbli", "privacy"],
  id: ["cookies", "kbli", "privacy"],
  it: ["cookies", "kbli", "privacy"],
  kbli: "*",
  "open-data": ["kbli-2025.csv", "kbli-2025.json", "pricing.json"],
  property: ["due-diligence-checklist", "eligibility"],
  ru: ["cookies", "kbli", "privacy"],
  services: "*",
  taxes: ["183-day-calculator", "gap"],
  v: "*",
  visa: ["clock", "match", "privacy", "second-home", "terms", "voa"],
  "visa-oracle": ["privacy", "unlock"],
};

/**
 * The second segments a `"*"` route really serves, for the routes whose
 * parameter comes from a static table bundled with the app: the table's keys
 * (read from the table the page renders from, so a service added there is
 * served without touching this file) plus the static pages that sit beside
 * the `[slug]` folder. `two-segment-gate.services.test.ts` reads those static
 * pages from the file tree, so a new one without a row here turns it red.
 * Routes not listed here (`book`, `kbli`) keep passing every value: their
 * parameters are not known before rendering.
 */
export const STATIC_PARAM_VALUES: Readonly<Record<string, readonly string[]>> =
  {
    services: [...Object.keys(SERVICES_DATA), "compliance"],
    v: getAllVideoShorts().map((s) => s.slug),
  };

export type TwoSegmentVerdict = "pass" | "not-found";

/**
 * True when a two-segment path (`/{first}/{second}`) is owned by a concrete
 * non-article Next.js route in `PUBLIC_TWO_SEGMENT_ROUTES` (rather than
 * `(blog)/[category]/[slug]`).
 */
export function isOwnedPublicTwoSegmentRoute(
  first: string,
  second: string,
): boolean {
  const own = Object.prototype.hasOwnProperty.call(
    PUBLIC_TWO_SEGMENT_ROUTES,
    first,
  )
    ? PUBLIC_TWO_SEGMENT_ROUTES[first]
    : undefined;
  if (own === "*") {
    const known = Object.prototype.hasOwnProperty.call(
      STATIC_PARAM_VALUES,
      first,
    )
      ? STATIC_PARAM_VALUES[first]
      : undefined;
    return !known || known.includes(second);
  }
  return Boolean(own?.includes(second));
}

/**
 * - "pass": not a two-segment path, a real route owns it, or its first segment
 *   is an article category. A valid category with an unknown slug stays a 200
 *   with noindex: whether the slug exists depends on backend articles that
 *   appear at runtime, and no decision made before rendering can know them.
 * - "not-found": no route and no article category can serve it.
 */
export function classifyTwoSegmentPath(routePath: string): TwoSegmentVerdict {
  const segments = routePath.split("/").filter(Boolean);
  if (segments.length !== 2) return "pass";
  const [first, second] = segments;
  // A dotted value is a file request, and the proxy's early return owns those.
  if (second.includes(".")) return "pass";

  if (isOwnedPublicTwoSegmentRoute(first, second)) return "pass";

  return Object.prototype.hasOwnProperty.call(CATEGORY_SEO, first)
    ? "pass"
    : "not-found";
}
