import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { afterEach, describe, expect, it, vi } from "vitest";

/**
 * Deliberate-publication guard for the visa funnel (2026-07-28).
 *
 * TRAUMA: `/visa/voa` shipped on 2026-07-27 — engine, public route, wizard,
 * result page, 107 backend tests — and spent a full day LIVE AND UNREACHABLE:
 * zero inbound links anywhere in `src/`, and absent from this sitemap, which
 * listed its four siblings. Everything about the page worked; nobody could
 * arrive at it. Nothing failed, because nothing was watching for the absence.
 *
 * So this test enumerates the funnel's real static routes from the filesystem
 * and demands each one be either listed in the sitemap or named in
 * INTENTIONALLY_UNLISTED with a reason. A new funnel page fails this test
 * until someone makes that choice deliberately — the point is not to force
 * every page into the sitemap, it is to make omission a decision instead of
 * an oversight.
 *
 * Dynamic `[hash]` result routes are excluded structurally.
 *
 * UPDATE 2026-08-25 (owner decision 5 ratified, `docs/plans/2026-08-24-garuda-voa-live/
 * MANDATE.md`): the 404 tombstone at `/visa/voa` is retired — the funnel is real again
 * (wizard + result pages), built against the frozen `products/garuda-voa/contracts/`.
 * It stays deliberately excluded below because the product is shipping DARK
 * (`docs/factory/ASSEMBLY-LINE.md` stage 6): `GARUDA_PUBLIC_ENABLED` is false, the layout
 * keeps `robots: {index:false, follow:false}`, and go-live (product.yaml owner decision 0)
 * is still blocked. When that decision closes, this exclusion and the layout's noindex
 * move together, not just one of them — same discipline the visa-oracle block below states.
 */

// Heavy data sources — this test is about route coverage, not content.
// Each of these is consumed inside a try/catch in sitemap.ts, so an empty
// result exercises the static/visa branches without touching the corpus.
vi.mock("@/lib/blog/articles", () => ({
  getAllArticles: vi.fn(async () => ({ articles: [], total: 0 })),
  getNoIndexSlugs: vi.fn(async () => new Set<string>()),
  getIndexableArticleLocaleInventory: vi.fn(async () => new Map()),
}));
vi.mock("@/lib/kbli-data.server", () => ({
  getAllCodes: vi.fn(() => []),
  getGoldCodes: vi.fn(() => []),
  getSections: vi.fn(() => []),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import sitemap from "./sitemap";

const APP_DIR = path.dirname(fileURLToPath(import.meta.url));
const VISA_DIR = path.join(APP_DIR, "visa");
// `(visa-oracle)` is a Next.js route GROUP — it contributes nothing to the
// URL, unlike `/visa` above, so walks starting here must anchor the URL
// prefix at "/visa-oracle" directly, not at the group's directory name.
const VISA_ORACLE_DIR = path.join(APP_DIR, "(visa-oracle)", "visa-oracle");
const PUBLIC_API_SCHEMA = path.join(APP_DIR, "..", "lib", "api", "schema.d.ts");
const LOCALES_DIR = path.join(APP_DIR, "..", "i18n", "locales");
const BASE = "https://balizero.com";

/**
 * Routes that exist under /visa but deliberately stay out of the sitemap.
 * Add here ONLY with a reason — an entry without one is a silent omission
 * wearing a permission slip.
 */
const INTENTIONALLY_UNLISTED: Record<string, string> = {
  // Retired doors (2026-09-13, RULING Zero 2026-08-25 «Due porte: 301 →
  // /visa-oracle subito»): both are route handlers that answer 308 and render
  // no document. The walk below still sees them — it counts `route.ts` as well
  // as `page.tsx` — so it still demands a reason here, which is the point.
  "/visa": "retired door — 308 to /visa-oracle, no document of its own",
  "/visa/match":
    "retired free-text quiz — 308 to /visa-oracle, no document of its own",
  "/visa/privacy": "legal boilerplate, no search intent to serve",
  "/visa/terms": "legal boilerplate, no search intent to serve",
  "/visa/voa":
    "shipping dark — GARUDA_PUBLIC_ENABLED is false and go-live (owner decision 0) is unsigned",
  // The magic-link redemption flow. Unlisted for a reason that survives
  // go-live, unlike /visa/voa above: these three are reached ONLY from a
  // one-time link in an email, they carry a single-use credential, and two of
  // them are route handlers that return a redirect rather than a document.
  // A sitemap entry would invite crawlers onto a URL whose only meaningful
  // form contains someone's token.
  "/visa/voa/auth": "emailed magic-link landing — redirect only, no document",
  "/visa/voa/auth/continue":
    "reachable only via the landing redirect, and only with a token in flight",
  "/visa/voa/auth/exchange": "POST-only token redemption handler",
};

/**
 * Every static route under /visa-oracle is deliberately unlisted: the engine
 * is SHADOW (verdicts are not authoritative) and DPIA §8 is unsigned (#4591,
 * 2026-08-23) — the layout's `robots: { index: false, follow: false }` is
 * what keeps it out of search, and a sitemap entry would fight that directly.
 * Ratification conditions are recorded in apps/mouth/src/app/(visa-oracle)/
 * visa-oracle/layout.tsx; when they are met, both that noindex AND this
 * exclusion need to move together, not just one of them.
 */
const INTENTIONALLY_UNLISTED_VISA_ORACLE: Record<string, string> = {
  "/visa-oracle": "SHADOW engine, DPIA §8 unsigned — see #4591",
  "/visa-oracle/privacy": "policy for a SHADOW/unratified tool — see #4591",
  "/visa-oracle/unlock":
    "internal team-only PIN gate, reached by URL, never linked publicly",
};

/** Static (non-dynamic) route paths under `dir`, URL-rooted at `urlPrefix`. */
function staticRoutesUnder(dir: string, urlPrefix: string): string[] {
  const out: string[] = [];
  const walk = (currentDir: string, urlPath: string) => {
    if (
      fs.existsSync(path.join(currentDir, "page.tsx")) ||
      fs.existsSync(path.join(currentDir, "route.ts"))
    ) {
      out.push(urlPath);
    }
    for (const entry of fs.readdirSync(currentDir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      // `[hash]` / `[...slug]` — dynamic, never enumerable in a sitemap
      if (entry.name.startsWith("[")) continue;
      walk(path.join(currentDir, entry.name), `${urlPath}/${entry.name}`);
    }
  };
  walk(dir, urlPrefix);
  return out.sort();
}

/** Static (non-dynamic) route paths under /visa, derived from the tree. */
function staticVisaRoutes(): string[] {
  return staticRoutesUnder(VISA_DIR, "/visa");
}

/** Static (non-dynamic) route paths under /visa-oracle, derived from the tree. */
function staticVisaOracleRoutes(): string[] {
  return staticRoutesUnder(VISA_ORACLE_DIR, "/visa-oracle");
}

it("waits for the backend article listing before starting synchronous MDX scans", async () => {
  const {
    getAllArticles,
    getNoIndexSlugs,
    getIndexableArticleLocaleInventory,
  } = await import("@/lib/blog/articles");
  const scans = [
    vi.mocked(getNoIndexSlugs),
    vi.mocked(getIndexableArticleLocaleInventory),
  ];
  for (const scan of scans) scan.mockClear();

  let finishListing!: () => void;
  const pending = new Promise<void>((resolve) => {
    finishListing = resolve;
  });
  vi.mocked(getAllArticles).mockImplementationOnce(async () => {
    await pending;
    return { articles: [], total: 0 };
  });

  const result = sitemap();
  const scansWhileFetching = scans.map((scan) => scan.mock.calls.length);
  finishListing();
  await result;
  expect(scansWhileFetching).toEqual([0, 0]);
  for (const scan of scans) expect(scan).toHaveBeenCalledTimes(1);
});

describe("sitemap — visa funnel findability", () => {
  it("has a route tree to check (the probe can produce a positive)", () => {
    // Guard against the empty-set failure mode: a walk that finds nothing
    // would make every assertion below vacuously true.
    const routes = staticVisaRoutes();
    expect(routes.length).toBeGreaterThanOrEqual(4);
    expect(routes).toContain("/visa/voa");
  });

  it("lists every static visa route, or names it as deliberately unlisted", async () => {
    const urls = new Set((await sitemap()).map((e) => e.url));
    const missing = staticVisaRoutes().filter(
      (r) => !urls.has(`${BASE}${r}`) && !(r in INTENTIONALLY_UNLISTED),
    );
    expect(missing).toEqual([]);
  });

  it("does not list the retired public GARUDA VOA route", async () => {
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls).not.toContain(`${BASE}/visa/voa`);
  });

  it("GARUDA VOA is a real funnel again — no tombstone route handler left", () => {
    // The 404 tombstone `route.ts` files are gone; a real page.tsx exists at
    // both the wizard and the per-visitor result segment. If either
    // `route.ts` reappears, Next.js would refuse to also serve `page.tsx` at
    // that segment — restoring the tombstone accidentally would break the
    // build, not silently win a routing conflict, but this test names the
    // intent directly rather than relying on that build failure to notice.
    expect(fs.existsSync(path.join(VISA_DIR, "voa", "page.tsx"))).toBe(true);
    expect(
      fs.existsSync(path.join(VISA_DIR, "voa", "[hash]", "page.tsx")),
    ).toBe(true);
    expect(fs.existsSync(path.join(VISA_DIR, "voa", "route.ts"))).toBe(false);
    expect(
      fs.existsSync(path.join(VISA_DIR, "voa", "[hash]", "route.ts")),
    ).toBe(false);
  });

  it("the restored funnel calls only the frozen GARUDA VOA contract surface", () => {
    const wizard = fs.readFileSync(
      path.join(VISA_DIR, "voa", "page.tsx"),
      "utf8",
    );
    const result = fs.readFileSync(
      path.join(VISA_DIR, "voa", "[hash]", "page.tsx"),
      "utf8",
    );
    const combined = `${wizard}\n${result}`;
    // Every fetch target must live under the frozen surface
    // (products/garuda-voa/contracts/openapi.yaml) — never a hand-invented path.
    for (const path_ of [
      "/api/visa/voa/eligibility-checks",
      "/api/visa/voa/auth/magic-links",
    ]) {
      expect(combined).toContain(path_);
    }
    // No submitted answer is ever placed on a URL, per SM-G03.
    expect(combined).not.toMatch(
      /\/api\/visa\/voa\/[^"'`]*\$\{.*(nationality|purpose|passport)/i,
    );
  });

  it("has no canonical, OpenGraph, or indexable metadata for GARUDA", () => {
    const layout = fs.readFileSync(
      path.join(VISA_DIR, "voa", "layout.tsx"),
      "utf8",
    );
    expect(layout).not.toContain("canonical");
    expect(layout).not.toContain("openGraph");
    expect(layout).toContain("index: false");
    expect(layout).toContain("follow: false");
  });

  it("has no public inbound link to GARUDA from anywhere in the app", () => {
    // Was: read the /visa landing page and assert it carries no href="/visa/voa".
    // That page retired on 2026-09-13 (it is a 308 route handler now), so the
    // guard had to move rather than disappear — GARUDA is still dark, and the
    // property worth keeping was never "the landing page does not link it", it
    // was "nothing a visitor can reach links it". This walk is strictly stronger
    // than what it replaces: the whole app tree, minus GARUDA's own subtree
    // (its result page links back to itself, behind a one-time hash) and minus
    // this file, which must name the string to forbid it.
    const thisFile = fileURLToPath(import.meta.url);
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          if (full === path.join(VISA_DIR, "voa")) continue;
          walk(full);
        } else if (/\.(tsx?|mdx)$/.test(entry.name) && full !== thisFile) {
          if (fs.readFileSync(full, "utf8").includes('href="/visa/voa"')) {
            offenders.push(path.relative(APP_DIR, full));
          }
        }
      }
    };
    walk(APP_DIR);
    // Positive control: the walk must actually read files, or this is vacuous.
    expect(fs.readdirSync(APP_DIR).length).toBeGreaterThan(5);
    expect(offenders).toEqual([]);
  });

  // ENTITY-based, not string-based (cicatrix family #3, guard-over-match):
  // these six are the RETIRED public GARUDA VOA wire surface from #4344
  // (2026-08-21) — the OLD `/api/visa/voa` + `/api/visa/voa/{hash}` routes,
  // their request/response schemas, and their operationIds. A route or an
  // operationId names exactly one endpoint; it cannot legitimately reappear
  // once retired.
  //
  // This list used to also carry two TYPE-NAME markers —
  // `CaseType: "issuance" | "extension"` and
  // `backend__services__garuda_flow__intake__Purpose` — removed here
  // (SHWEB-20260911 PR-RISYNC ruling) because a type name is not an entity: it
  // legitimately reappears when the NEW, live
  // `/api/visa/voa/eligibility-checks` endpoint
  // (`apps/backend-rag/backend/app/routers/garuda_voa_public.py:54`, mounted
  // via `router_manifest.py` + `include_router` — see that file's own "Wired
  // into the running app as of 2026-08-25" docstring) imports and reuses
  // `CaseType, Purpose` from `backend.services.garuda_flow.intake`. Judging a
  // string instead of the endpoint it names produced a false failure on a
  // faithful schema regeneration.
  // These markers are EXACT, not prefixes, and each one carries its own
  // terminator so `.includes(marker)` cannot match a longer name: the two
  // route markers end in the closing quote, and the two schema-name markers
  // end in the colon openapi-typescript emits after a component name.
  // Without that colon `VoaRequest` would also match a legitimate future
  // `VoaRequestV2`, turning the guard RED on something that is not the
  // retired type — an over-match, which is the same substring-instead-of-
  // entity mistake this whole rewrite exists to correct. A differently-named near-miss like
  // `/api/visa/voa-v2` would be quoted as `"/api/visa/voa-v2"` in a
  // regenerated schema, which does NOT contain the substring
  // `"/api/visa/voa"` (the character after "voa" is `-`, not the closing
  // quote) — and its operationId would be a fresh FastAPI-derived name, not
  // `submit_voa_api_visa_voa_post`. So a re-mount under a near-miss path is
  // NOT covered by these markers; this guard only catches literal
  // resurrection of these six retired identifiers, never an analogous new
  // one under a similar-looking name. Stated here rather than assumed,
  // because a guard should never be trusted for more than it delivers.
  const RETIRED_GARUDA_MARKERS = [
    '"/api/visa/voa"',
    '"/api/visa/voa/{hash}"',
    "VoaRequest:",
    "VoaResponse:",
    "submit_voa_api_visa_voa_post",
    "get_voa_api_visa_voa__hash__get",
  ] as const;

  function findRetiredGarudaMarkers(schema: string): string[] {
    return RETIRED_GARUDA_MARKERS.filter((marker) => schema.includes(marker));
  }

  // A REALISTIC schema fragment — a `paths` entry referencing
  // `operations[...]` by the retired operationIds, and two component
  // schema names — modelled on the shape openapi-typescript still emits
  // today for the live `/api/visa/voa/eligibility-checks` entry. NOT a bare
  // string concatenation: proves the check survives real surrounding
  // syntax (nested braces, a JSDoc comment, an `operations[...]` reference),
  // not just an exact echo of the marker next to itself.
  const REALISTIC_RETIRED_SCHEMA_FIXTURE = `export interface paths {
  "/api/visa/voa": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Submit Voa */
    post: operations["submit_voa_api_visa_voa_post"];
  };
  "/api/visa/voa/{hash}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Voa */
    get: operations["get_voa_api_visa_voa__hash__get"];
  };
}
export interface components {
  schemas: {
    VoaRequest: {
      nationality: string;
    };
    VoaResponse: {
      result_id: string;
    };
  };
}
`;

  it("keeps the RETIRED GARUDA endpoint/operationId markers out of the checked-in public API client contract (innocence)", () => {
    const schema = fs.readFileSync(PUBLIC_API_SCHEMA, "utf8");
    expect(findRetiredGarudaMarkers(schema)).toEqual([]);
  });

  it("the retired-marker check is not toothless — a realistic schema fragment still turns it RED (guilt)", () => {
    // A guard that cannot fail is not a guard, and a fixture that only
    // proves `filter`+`includes` finds a string you just concatenated
    // proves nothing about the real file. This fixture is shaped like the
    // generator's real output; the check must still catch all six markers
    // embedded in it, together.
    expect(findRetiredGarudaMarkers(REALISTIC_RETIRED_SCHEMA_FIXTURE)).toEqual([
      ...RETIRED_GARUDA_MARKERS,
    ]);

    // Precision, not just "something matched": redacting ONE marker from the
    // realistic fixture drops ONLY that marker from the findings — the other
    // five stay caught, one at a time, in situ.
    for (const marker of RETIRED_GARUDA_MARKERS) {
      const withOneMarkerRedacted = REALISTIC_RETIRED_SCHEMA_FIXTURE.replace(
        marker,
        "REDACTED",
      );
      const found = findRetiredGarudaMarkers(withOneMarkerRedacted);
      expect(found).not.toContain(marker);
      expect(found).toHaveLength(RETIRED_GARUDA_MARKERS.length - 1);
    }
  });

  // Tolerant of whitespace and of whatever follows the union's closing
  // semicolon (a JSDoc comment, a plain property, end of file) — the
  // previous version, `/PublicLeadSource:[\s\S]*?;\n\s+\/\*\*/`, silently
  // assumed the NEXT schema declaration always opens with a JSDoc comment.
  // TypeScript's union syntax means no member of this enum can itself
  // contain a semicolon, so the first `;` after the key is unambiguously the
  // union's own terminator — no lookahead needed. Throws a NAMED error
  // instead of returning `undefined`: a parse miss must never silently read
  // as "no `garuda_voa`", which is a contract violation, when it is really
  // "this test's regex stopped matching the file's shape".
  function extractPublicLeadSourceBlock(schema: string): string {
    const match = schema.match(/PublicLeadSource:[\s\S]*?;/);
    if (!match) {
      throw new Error("PublicLeadSource block not found in schema.d.ts");
    }
    return match[0];
  }

  it("the PublicLeadSource extractor fails loudly, not silently, when the block is missing", () => {
    expect(() =>
      extractPublicLeadSourceBlock("export interface components {}\n"),
    ).toThrow("PublicLeadSource block not found in schema.d.ts");
  });

  it("still exposes garuda_voa on the public lead-capture contract — the funnel is live-but-dark, not retired (#4344, #4960, #5173, owner decision 5)", () => {
    const schema = fs.readFileSync(PUBLIC_API_SCHEMA, "utf8");
    const publicSource = extractPublicLeadSourceBlock(schema);
    // Until this PR (SHWEB-20260911 PR-RISYNC) this asserted the opposite —
    // that the public contract EXCLUDES `garuda_voa` — correct when #4344
    // (2026-08-21) retired the then-public GARUDA routes and
    // `PublicLeadSource` was born excluding it. Four days later #4960
    // (2026-08-25, "train 4/4 — the public funnel UI, dark by flag")
    // relaunched the funnel under the ratified product (owner decision 5,
    // visual_identity, `ratified: Concept A — "The Stamp"`), and its result
    // page captures leads under exactly this source
    // (`apps/mouth/src/app/visa/voa/[hash]/page.tsx`, the ACCEPT branch). The
    // backend enum drifted out of step for three days until #5173
    // (2026-08-28, `apps/backend-rag/backend/services/lead_capture/
    // source.py`) re-admitted `garuda_voa` to `PublicLeadSource` and inverted
    // its own sibling test,
    // `test_public_capture_accepts_garuda_but_never_resurrects_its_url`
    // (`apps/backend-rag/backend/tests/services/lead_capture/
    // test_whatsapp_deeplink.py`) — this frontend assertion was simply never
    // brought back into step with that backend change until now.
    //
    // `schema.d.ts` is a COPY of the backend contract, not an independent
    // source of truth: asserting the value absent here was asserting the
    // stale copy over the live backend. This changes nothing about go-live —
    // the funnel stays dark (`GARUDA_PUBLIC_ENABLED=false`, layout keeps
    // `robots: {index:false, follow:false}`; go-live is product.yaml owner
    // decision 0, `state: blocked-on-all-above-and-on-the-parent-page`,
    // `owner_signed_at: null`) — untouched by this change.
    expect(publicSource).toContain('"garuda_voa"');
  });

  it("removes retired GARUDA copy from every translated public bundle", () => {
    for (const locale of ["en", "id", "it"]) {
      const raw = fs.readFileSync(
        path.join(LOCALES_DIR, `${locale}.json`),
        "utf8",
      );
      const messages = JSON.parse(raw) as Record<string, unknown>;
      expect(messages).not.toHaveProperty("garudaVoa");
      expect(raw).not.toContain('"garudaVoa"');
    }
  });

  it("lists the localized second-home routes (it/id, 2026-08-20)", async () => {
    // /visa/second-home/[locale] is a dynamic segment, excluded structurally
    // from staticVisaRoutes()'s walk (see comment above) — so this is the
    // only guard that would catch these two URLs missing from the sitemap.
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls).toContain(`${BASE}/visa/second-home/it`);
    expect(urls).toContain(`${BASE}/visa/second-home/id`);
  });

  it("does NOT list per-visitor result pages", async () => {
    const urls = (await sitemap()).map((e) => e.url);
    const leaked = urls.filter((u) =>
      /\/visa\/(voa|match|clock)\/[^/]+$/.test(u),
    );
    expect(leaked).toEqual([]);
  });

  it("does not list a route that was deliberately excluded (innocence)", async () => {
    const urls = new Set((await sitemap()).map((e) => e.url));
    for (const excluded of Object.keys(INTENTIONALLY_UNLISTED)) {
      expect(urls.has(`${BASE}${excluded}`)).toBe(false);
    }
  });
});

describe("sitemap — visa-oracle stays out of the sitemap while noindex (#4591)", () => {
  it("has a route tree to check (the probe can produce a positive)", () => {
    // Guard against the empty-set failure mode: a walk that finds nothing
    // would make every assertion below vacuously true.
    const routes = staticVisaOracleRoutes();
    expect(routes.length).toBeGreaterThanOrEqual(1);
    expect(routes).toContain("/visa-oracle");
  });

  it("lists every static visa-oracle route, or names it as deliberately unlisted", async () => {
    const urls = new Set((await sitemap()).map((e) => e.url));
    const missing = staticVisaOracleRoutes().filter(
      (r) =>
        !urls.has(`${BASE}${r}`) && !(r in INTENTIONALLY_UNLISTED_VISA_ORACLE),
    );
    expect(missing).toEqual([]);
  });

  it("does not list any visa-oracle route (innocence — a future accidental add fails here)", async () => {
    const urls = new Set((await sitemap()).map((e) => e.url));
    for (const excluded of Object.keys(INTENTIONALLY_UNLISTED_VISA_ORACLE)) {
      expect(urls.has(`${BASE}${excluded}`)).toBe(false);
    }
  });
});

describe("BZ-011: sitemap lastModified reflects content updates and never runtime clock", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.clearAllMocks();
  });

  it("produces identical output across wall-clock midnight for articles, /taxes/gap, and /kbli/sectors/[id]", async () => {
    const { getAllArticles, getNoIndexSlugs } =
      await import("@/lib/blog/articles");
    const { getSections } = await import("@/lib/kbli-data.server");

    const pubDate = new Date("2026-03-10T08:00:00.000Z");
    const updDate = new Date("2026-04-15T12:30:00.000Z");

    vi.mocked(getAllArticles).mockResolvedValue({
      articles: [
        {
          id: "art-1",
          slug: "kitas-guide",
          title: "KITAS Guide",
          excerpt: "Excerpt",
          coverImage: "/static/og-image.jpg",
          category: "visas",
          author: {
            id: "a1",
            name: "Author",
            avatar: "",
            role: "Editor",
            isAI: false,
          },
          publishedAt: pubDate,
          updatedAt: updDate,
          readingTime: 5,
          viewCount: 10,
          featured: false,
          trending: false,
          aiGenerated: false,
        },
      ],
      total: 1,
    });
    vi.mocked(getNoIndexSlugs).mockResolvedValue(new Set<string>());
    vi.mocked(getSections).mockReturnValue([
      { id: "A", codeCount: 12 } as unknown as ReturnType<
        typeof getSections
      >[number],
    ]);

    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-26T10:00:00.000Z"));
    const run1 = await sitemap();

    vi.setSystemTime(new Date("2026-10-28T14:00:00.000Z"));
    const run2 = await sitemap();

    expect(run1).toEqual(run2);

    const articleEntry = run1.find(
      (e) => e.url === `${BASE}/visas/kitas-guide`,
    );
    expect(articleEntry?.lastModified).toEqual(updDate);

    const taxGapEntry = run1.find((e) => e.url === `${BASE}/taxes/gap`);
    expect(taxGapEntry).toBeDefined();
    expect(taxGapEntry?.lastModified).toBeUndefined();

    const sectorEntry = run1.find((e) => e.url === `${BASE}/kbli/sectors/A`);
    expect(sectorEntry).toBeDefined();
    expect(sectorEntry?.lastModified).toBeUndefined();
  });

  it("omits lastModified when article publishedAt is missing or Invalid Date", async () => {
    const { getAllArticles, getNoIndexSlugs } =
      await import("@/lib/blog/articles");

    vi.mocked(getAllArticles).mockResolvedValue({
      articles: [
        {
          id: "art-no-date",
          slug: "dateless-guide",
          title: "Dateless Guide",
          excerpt: "Excerpt",
          coverImage: "/static/og-image.jpg",
          category: "business",
          author: {
            id: "a1",
            name: "Author",
            avatar: "",
            role: "Editor",
            isAI: false,
          },
          publishedAt: new Date("not-a-valid-date"),
          updatedAt: new Date("2026-05-01T00:00:00.000Z"),
          readingTime: 3,
          viewCount: 0,
          featured: false,
          trending: false,
          aiGenerated: false,
        },
      ],
      total: 1,
    });
    vi.mocked(getNoIndexSlugs).mockResolvedValue(new Set<string>());

    const entries = await sitemap();
    const dateless = entries.find(
      (e) => e.url === `${BASE}/business/dateless-guide`,
    );
    expect(dateless).toBeDefined();
    expect(dateless?.lastModified).toBeUndefined();
  });
});

describe("sitemap lists HTML pages only", () => {
  it("positive control: the static pages are still listed", async () => {
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls).toContain(`${BASE}/kbli`);
  });

  it("has no .txt <loc> (llms*.txt stay reachable directly)", async () => {
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls.filter((u) => /\.txt$/.test(u))).toEqual([]);
  });

  it("lists all /v/[slug] video briefing pages without fabricated lastModified", async () => {
    const entries = await sitemap();
    const videoEntries = entries.filter((e) => e.url.startsWith(`${BASE}/v/`));
    expect(videoEntries.map((e) => e.url)).toEqual([
      `${BASE}/v/activity-code-trap`,
      `${BASE}/v/coretax-residency-check`,
      `${BASE}/v/remote-worker-kitas`,
      `${BASE}/v/family-retirement-permit`,
      `${BASE}/v/zoning-before-price`,
      `${BASE}/v/permit-ending-exit`,
      `${BASE}/v/pt-pma-playbook-2026`,
      `${BASE}/v/slhs-grand-opening-id`,
      `${BASE}/v/yellow-vs-pink-zone-villa`,
      `${BASE}/v/pph-final-sewa-10-bruto`,
      `${BASE}/v/b2b-hgb-via-pma-vs-leasehold`,
      `${BASE}/v/b2b-pbg-slf-check-before-deposit`,
      `${BASE}/v/b2b-nominee-trap-void`,
      `${BASE}/v/b2b-kbli-55203-vs-55204`,
      `${BASE}/v/b2b-pph-final-10-vs-pph-26-20`,
      `${BASE}/v/pbg-slf-vila-bali-id`,
      `${BASE}/v/coretax-spt-nihil-pt-id`,
      `${BASE}/v/slhs-alkohol-restoran-bar-id`,
      `${BASE}/v/kitas-investor-e28a-vs-kerja-e23-id`,
      `${BASE}/v/leasehold-cek-sertifikat-zonasi-id`,
      `${BASE}/v/ck-lkpm-nihil-tetap-wajib-id`,
      `${BASE}/v/ck-kbli-55203-56303-pma-id`,
      `${BASE}/v/ck-batas-spt-op-vs-badan-id`,
      `${BASE}/v/ck-bahaya-nominee-hak-milik-id`,
      `${BASE}/v/ck-wajib-epo-erp-kitas-id`,
      `${BASE}/v/ck-pajak-sewa-10-vs-20-id`,
      `${BASE}/v/ck-bridging-visa-h3-id`,
      `${BASE}/v/ck-bpjs-karyawan-pt-pma-id`,
      `${BASE}/v/ck-hotel-bintang-6000m2-bali-id`,
      `${BASE}/v/ck-zonasi-kuning-vs-pink-id`,
      `${BASE}/v/b2b-brokers-zoning-before-deposit`,
      `${BASE}/v/b2b-developers-pbg-slf-55204`,
      `${BASE}/v/b2b-architects-kkpr-setbacks`,
      `${BASE}/v/b2b-hotels-fb-slhs-alcohol`,
      `${BASE}/v/b2b-relocation-entry-visa-match`,
      `${BASE}/v/b2b-villa-managers-pbjt-tax`,
      `${BASE}/v/b2b-family-offices-pma-hgb`,
      `${BASE}/v/b2b-retreats-wellness-visas`,
      `${BASE}/v/b2b-coworking-e33g-desk`,
      `${BASE}/v/b2b-franchisors-trademark-bpom`,
      `${BASE}/v/b2b-notaries-post-deed-handoff`,
    ]);
    for (const entry of videoEntries) {
      expect(entry.lastModified).toBeUndefined();
    }
  });
});

describe("sitemap lists only KBLI codes with certified gold content", () => {
  // Fixture codes, not real dataset entries: the sitemap must follow
  // getGoldCodes(), whatever the dataset holds.
  const GOLD = ["11111", "22222"];
  const NON_GOLD = "33333";
  const kbliCodeUrls = (urls: string[]) =>
    urls.filter((u) => /\/kbli\/\d{5}$/.test(u));

  afterEach(async () => {
    const kbli = await import("@/lib/kbli-data.server");
    vi.mocked(kbli.getAllCodes).mockReturnValue([]);
    vi.mocked(kbli.getGoldCodes).mockReturnValue([]);
    vi.mocked(kbli.getSections).mockReturnValue([]);
  });

  async function run() {
    const kbli = await import("@/lib/kbli-data.server");
    vi.mocked(kbli.getAllCodes).mockReturnValue(
      [...GOLD, NON_GOLD].map((code) => ({ code })) as unknown as ReturnType<
        typeof kbli.getAllCodes
      >,
    );
    vi.mocked(kbli.getGoldCodes).mockReturnValue(GOLD);
    return {
      urls: (await sitemap()).map((e) => e.url),
      gold: kbli.getGoldCodes(),
    };
  }

  it("lists every gold code", async () => {
    const { urls } = await run();
    for (const code of GOLD) expect(urls).toContain(`${BASE}/kbli/${code}`);
  });

  it("does not list a code without gold content", async () => {
    const { urls } = await run();
    expect(urls).not.toContain(`${BASE}/kbli/${NON_GOLD}`);
  });

  it("lists exactly as many /kbli/<code> URLs as getGoldCodes() returns", async () => {
    const { urls, gold } = await run();
    expect(kbliCodeUrls(urls)).toHaveLength(gold.length);
  });

  it("keeps /kbli and the sector pages", async () => {
    const kbli = await import("@/lib/kbli-data.server");
    vi.mocked(kbli.getSections).mockReturnValue([
      { id: "A", codeCount: 3 },
    ] as unknown as ReturnType<typeof kbli.getSections>);
    const { urls } = await run();
    expect(urls).toContain(`${BASE}/kbli`);
    expect(urls).toContain(`${BASE}/kbli/sectors`);
    expect(urls).toContain(`${BASE}/kbli/sectors/A`);
  });
});
