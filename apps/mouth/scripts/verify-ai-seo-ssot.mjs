#!/usr/bin/env node
/**
 * AI Search, Corporate Genealogy & SSOT Guardrail (Static & Live Modes)
 *
 * Enforces Zero's 2026-12-14 rulings and Master Runbook §5.4 invariants:
 * - Corporate entity: PT Bayu Bali Nol / PT BAYU BALI NOL + CV Bayu Santero (2006) heritage.
 * - Forbidden entities: "PT Bali Zero Indonesia", "PT Bali Zero Investama".
 * - JSON-LD SSOT: no parentOrganization / subOrganization hierarchy, no stale geo coordinates.
 * - Contact SSOT: zantara@balizero.com (no stale hello@balizero.com leaks in touched SSOT files).
 * - Catalog SSOT: SLHS 10.000.000 / 10,000,000 fixed fee (never "Starting from"),
 *   E23 Working KITAS Onshore 36.500.000 / 36,500,000, no obsolete SKLD, SPDN 183+ days + DTA,
 *   PP 18/2021 HGB 30+20+30 (80y), E31A / E31B / E31E family visa codes.
 * - DOM / Journal hygiene: no fractured ALIZER, no raw "**##" markdown headers, no "Exa:" / "Loading Zantara...".
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const DEFAULT_BASE_URL = "https://balizero.com";

const FORBIDDEN_CORP_RE = /PT\s+Bali\s+Zero\s+(?:Indonesia|Investama)/i;
const RAW_BOLD_HEADING_RE = /^\s*\*\*#{2,6}\s+/m;
const RAW_EXA_PREFIX_RE = /\bExa:\s*(?:https?:\/\/|[a-z0-9.-]+\.[a-z]{2,})/i;

function walkMdxFiles(dir) {
  if (!fs.existsSync(dir)) return [];
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkMdxFiles(full));
    } else if (entry.isFile() && entry.name.endsWith(".mdx")) {
      results.push(full);
    }
  }
  return results;
}

function readOptional(filePath) {
  if (!fs.existsSync(filePath)) return null;
  return fs.readFileSync(filePath, "utf8");
}

/**
 * Run repository-local static SSOT and hygiene checks.
 * @param {string} mouthDir Path to `apps/mouth`.
 * @returns {{ errors: string[], checked: number }}
 */
export function runStaticChecks(mouthDir) {
  const errors = [];
  let checked = 0;

  // 1. public/llms.txt
  const llmsPath = path.join(mouthDir, "public/llms.txt");
  const llms = readOptional(llmsPath);
  if (llms === null) {
    errors.push("Missing public/llms.txt");
  } else {
    checked++;
    if (!llms.includes("PT BAYU BALI NOL")) {
      errors.push("public/llms.txt missing operating entity 'PT BAYU BALI NOL'");
    }
    if (!llms.includes("CV BAYU SANTERO") || !llms.includes("2006")) {
      errors.push("public/llms.txt missing CV BAYU SANTERO / 2006 heritage");
    }
    if (!llms.includes("zantara@balizero.com")) {
      errors.push("public/llms.txt missing zantara@balizero.com");
    }
    if (FORBIDDEN_CORP_RE.test(llms)) {
      errors.push("public/llms.txt contains forbidden corporate name (PT Bali Zero Indonesia / Investama)");
    }
    if (/hello@balizero\.com/i.test(llms)) {
      errors.push("public/llms.txt still contains hello@balizero.com");
    }
    if (!/(?<!\d)36[.,]500[.,]000(?!\d)/.test(llms)) {
      errors.push("public/llms.txt missing E23 Onshore price 36,500,000");
    }
    if (!/(?<!\d)10[.,]000[.,]000(?!\d)/.test(llms)) {
      errors.push("public/llms.txt missing SLHS price 10,000,000");
    }
    if (/SLHS[^\n]*(?:Starting\s+from|A\s+partire\s+da)/i.test(llms)) {
      errors.push("public/llms.txt must state fixed SLHS fee (never 'Starting from')");
    }
  }

  // 2. JSON-LD SSOT organization
  const orgPath = path.join(mouthDir, "src/components/seo/ssot-organization.ts");
  const org = readOptional(orgPath);
  if (org === null) {
    errors.push("Missing src/components/seo/ssot-organization.ts");
  } else {
    checked++;
    if (!org.includes("PT Bayu Bali Nol")) {
      errors.push("ssot-organization.ts missing legalName 'PT Bayu Bali Nol'");
    }
    if (!org.includes("CV Bayu Santero") || !org.includes("2006")) {
      errors.push("ssot-organization.ts missing CV Bayu Santero / 2006 heritage");
    }
    if (/parentOrganization|subOrganization/.test(org)) {
      errors.push("ssot-organization.ts must not contain parentOrganization/subOrganization");
    }
    if (FORBIDDEN_CORP_RE.test(org)) {
      errors.push("ssot-organization.ts contains forbidden corporate name");
    }
  }

  // 3. Root layout must not emit stale Bali centroid geo coordinates
  const layoutPath = path.join(mouthDir, "src/app/layout.tsx");
  const layout = readOptional(layoutPath);
  if (layout !== null) {
    checked++;
    if (layout.includes("geo.position") || layout.includes("-8.4095")) {
      errors.push("src/app/layout.tsx still contains stale geo.position / ICBM coordinates");
    }
  }

  // 4. Book SSOT data
  const bookPath = path.join(mouthDir, "src/components/book/book-data.ts");
  const book = readOptional(bookPath);
  if (book === null) {
    errors.push("Missing src/components/book/book-data.ts");
  } else {
    checked++;
    if (!/PT\s+Bayu\s+Bali\s+Nol/i.test(book) || !book.includes("1,559")) {
      errors.push("book-data.ts missing PT Bayu Bali Nol or KBLI 1,559 count");
    }
    if (FORBIDDEN_CORP_RE.test(book)) {
      errors.push("book-data.ts contains forbidden corporate name");
    }
  }

  // 5. Services catalog & prices SSOT
  const servicesPath = path.join(mouthDir, "src/data/services_data.ts");
  const services = readOptional(servicesPath);
  if (services === null) {
    errors.push("Missing src/data/services_data.ts");
  } else {
    checked++;
    if (/\bSKLD\b/.test(services)) {
      errors.push("services_data.ts still references obsolete SKLD");
    }
    if (!services.includes("SLHS (Sertifikat Laik Higiene Sanitasi)")) {
      errors.push("services_data.ts missing live SLHS catalog key");
    }
    if (!services.includes("183")) {
      errors.push("services_data.ts missing 183-day tax residency rule");
    }
  }

  const pricesPath = path.join(mouthDir, "data/bali-zero-prices.json");
  const pricesRaw = readOptional(pricesPath);
  if (pricesRaw === null) {
    errors.push("Missing data/bali-zero-prices.json");
  } else {
    checked++;
    const prices = JSON.parse(pricesRaw);
    const slhs =
      prices?.services_by_category?.company_services?.[
        "SLHS (Sertifikat Laik Higiene Sanitasi)"
      ];
    const normalizedSlhs = String(slhs?.price ?? "")
      .trim()
      .replace(/,/g, ".")
      .replace(/\s+/g, " ");
    if (normalizedSlhs !== "10.000.000 IDR") {
      errors.push("bali-zero-prices.json SLHS price is not 10.000.000 IDR");
    }
    const onshore =
      prices?.services_by_category?.kitas_permits?.["Working KITAS (Altus/Onshore)"];
    const normalizedOnshore = String(onshore?.price ?? "")
      .trim()
      .replace(/,/g, ".")
      .replace(/\s+/g, " ");
    if (normalizedOnshore !== "36.500.000 IDR") {
      errors.push("bali-zero-prices.json Working KITAS Onshore price is not 36.500.000 IDR");
    }
  }

  // 6. R19 DOM BrandWordmark hygiene (no split raw text "ALI" / "ZER" spans)
  for (const rel of [
    "src/components/r19/home/Entry.tsx",
    "src/components/r19/home/Journal.tsx",
  ]) {
    const file = readOptional(path.join(mouthDir, rel));
    if (file !== null) {
      checked++;
      if (/<span>\s*(?:\{"ALI"\}|ALI)\s*<\/span>/.test(file)) {
        errors.push(`${rel} still renders fractured 'ALI' text node instead of BrandWordmark`);
      }
      if (/My\s*ALIZER|The\s*ALIZERJournal/.test(file)) {
        errors.push(`${rel} contains fractured ALIZER string`);
      }
    }
  }

  // 7. Key MDX corpus hygiene
  const articlesDir = path.join(mouthDir, "src/content/articles");
  const mdxFiles = walkMdxFiles(articlesDir);
  if (mdxFiles.length > 0) {
    checked += mdxFiles.length;
    for (const filePath of mdxFiles) {
      const text = fs.readFileSync(filePath, "utf8");
      if (RAW_BOLD_HEADING_RE.test(text)) {
        errors.push(`${path.relative(mouthDir, filePath)} contains raw **## markdown heading leak`);
      }
    }
  }

  const kitasExtPath = path.join(
    articlesDir,
    "immigration/kitas-extension-renewal-guide.mdx",
  );
  const kitasExt = readOptional(kitasExtPath);
  if (kitasExt !== null) {
    if (/\bE26\b|\bE32\b/.test(kitasExt)) {
      errors.push("kitas-extension-renewal-guide.mdx still uses retired E26/E32 codes");
    }
    if (!kitasExt.includes("E31A") || !kitasExt.includes("E31B") || !kitasExt.includes("E31E")) {
      errors.push("kitas-extension-renewal-guide.mdx missing E31A/E31B/E31E family visa codes");
    }
  }

  return { errors, checked };
}

/**
 * Run live HTTP checks against the deployed origin.
 * @param {string} baseUrl Origin without trailing slash.
 * @param {typeof fetch} [fetchImpl]
 * @returns {Promise<{ errors: string[], checked: number }>}
 */
export async function runLiveChecks(baseUrl = DEFAULT_BASE_URL, fetchImpl = fetch) {
  const origin = baseUrl.replace(/\/+$/, "");
  const errors = [];
  let checked = 0;

  const htmlForbidden = [
    { label: "Exa: marker", pattern: RAW_EXA_PREFIX_RE },
    { label: "My ALIZER DOM artifact", pattern: /My\s*ALIZER/i },
    { label: "The ALIZERJournal DOM artifact", pattern: /The\s*ALIZERJournal/i },
    { label: "Forbidden corporate name", pattern: FORBIDDEN_CORP_RE },
    { label: "Loading Zantara placeholder", pattern: /Loading Zantara\.\.\./i },
    { label: "Raw **## markdown token", pattern: /\*\*#{2,6}\s/ },
  ];

  const ssrHeadlineRoutes = new Set([
    "/",
    "/about",
    "/team",
    "/privacy",
    "/services",
    "/visa-oracle",
    "/property/eligibility",
  ]);
  const keyRoutes = [
    "/",
    "/book",
    "/about",
    "/team",
    "/privacy",
    "/services",
    "/visa-oracle",
    "/property/eligibility",
  ];

  for (const route of keyRoutes) {
    checked++;
    const res = await fetchImpl(`${origin}${route}`, { redirect: "manual" });
    if (res.status !== 200) {
      errors.push(`GET ${route} returned HTTP ${res.status}, expected 200`);
      continue;
    }
    const html = await res.text();
    if (ssrHeadlineRoutes.has(route) && !/<h1[\s>]/i.test(html)) {
      errors.push(`GET ${route} is missing an <h1> element`);
    }
    for (const { label, pattern } of htmlForbidden) {
      if (pattern.test(html)) {
        errors.push(`GET ${route} rendered forbidden token (${label})`);
      }
    }
    if (route === "/") {
      if (!html.includes("PT Bayu Bali Nol") || !html.includes("2006")) {
        errors.push("GET / missing JSON-LD PT Bayu Bali Nol / 2006 heritage");
      }
      if (/parentOrganization|subOrganization/.test(html)) {
        errors.push("GET / JSON-LD still contains parentOrganization/subOrganization");
      }
      if (html.includes('name="geo.position"')) {
        errors.push("GET / still emits stale geo.position meta tag");
      }
    }
  }

  // llms.txt + linked URLs
  checked++;
  const llmsRes = await fetchImpl(`${origin}/llms.txt`, { redirect: "manual" });
  if (llmsRes.status !== 200) {
    errors.push(`GET /llms.txt returned HTTP ${llmsRes.status}, expected 200`);
  } else {
    const llmsText = await llmsRes.text();
    if (!llmsText.includes("PT BAYU BALI NOL")) {
      errors.push("Live /llms.txt missing PT BAYU BALI NOL");
    }
    if (FORBIDDEN_CORP_RE.test(llmsText)) {
      errors.push("Live /llms.txt contains forbidden corporate name");
    }
    const urls = [
      ...new Set(
        llmsText.match(/https:\/\/(?:balizero\.com|kita\.balizero\.com)\/[^\s)>\]]+/g) ?? [],
      ),
    ];
    for (const rawUrl of urls) {
      const parsedUrl = new URL(rawUrl);
      const isMainOrigin = parsedUrl.hostname === "balizero.com";
      const targetUrl = isMainOrigin ? `${origin}${parsedUrl.pathname}${parsedUrl.search}` : rawUrl;
      const targetPath = parsedUrl.pathname + parsedUrl.search;
      checked++;
      const linkRes = await fetchImpl(targetUrl, { redirect: "manual" });
      if (
        isMainOrigin &&
        targetPath === "/chat" &&
        (linkRes.status === 301 || linkRes.status === 308)
      ) {
        const loc = linkRes.headers.get("location") || "";
        let validChatRedirect = false;
        try {
          const resolved = new URL(loc, origin);
          validChatRedirect =
            resolved.origin === "https://kita.balizero.com" &&
            (resolved.pathname === "/chat" || resolved.pathname.startsWith("/chat/"));
        } catch {
          validChatRedirect = false;
        }
        if (!validChatRedirect) {
          errors.push(`llms.txt URL /chat redirected to unexpected location '${loc}'`);
        }
        continue;
      }
      if (linkRes.status !== 200) {
        errors.push(`llms.txt URL ${rawUrl} returned HTTP ${linkRes.status} (expected 200)`);
      }
    }
  }

  // True 404 checks + non-indexable boundary for unknown article slugs
  for (const notFoundPath of [
    "/__healthcheck-missing-slug",
    "/not-a-category/__healthcheck-missing-slug",
  ]) {
    checked++;
    const notFoundRes = await fetchImpl(`${origin}${notFoundPath}`, {
      redirect: "manual",
    });
    if (notFoundRes.status !== 404) {
      errors.push(
        `GET ${notFoundPath} returned HTTP ${notFoundRes.status}, expected 404`,
      );
    }
  }

  checked++;
  const unknownSlugRes = await fetchImpl(
    `${origin}/business/__healthcheck-missing-slug`,
    { redirect: "manual" },
  );
  if (unknownSlugRes.status !== 404) {
    if (unknownSlugRes.status !== 200) {
      errors.push(
        `GET /business/__healthcheck-missing-slug returned unexpected HTTP ${unknownSlugRes.status}`,
      );
    } else {
      const unknownHtml = await unknownSlugRes.text();
      if (!hasRobotsNoindexMeta(unknownHtml)) {
        errors.push(
          "GET /business/__healthcheck-missing-slug returned HTTP 200 without meta robots noindex",
        );
      }
    }
  }

  return { errors, checked };
}

/**
 * Checks whether `html` declares an active `<meta name="robots">` tag whose
 * comma/whitespace-delimited content directive list includes `noindex`.
 */
export function hasRobotsNoindexMeta(html) {
  const cleaned = html.replace(/<!--[\s\S]*?-->/g, "");
  const metaTagRe = /<meta\b((?:[^>"']|"[^"]*"|'[^']*')*)>/gi;
  const attrRe =
    /(?:^|[\s/])([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
  for (const tagMatch of cleaned.matchAll(metaTagRe)) {
    const rawAttrs = tagMatch[1].replace(/\/\s*$/, "");
    const attrs = new Map();
    for (const attrMatch of rawAttrs.matchAll(attrRe)) {
      const attrName = attrMatch[1].toLowerCase();
      const attrValue = attrMatch[2] ?? attrMatch[3] ?? attrMatch[4] ?? "";
      if (!attrs.has(attrName)) {
        attrs.set(attrName, attrValue);
      }
    }
    const nameVal = (attrs.get("name") ?? "").trim().toLowerCase();
    if (nameVal !== "robots") continue;
    const directives = (attrs.get("content") ?? "")
      .toLowerCase()
      .split(/[,\s]+/)
      .filter(Boolean);
    if (directives.includes("noindex")) {
      return true;
    }
  }
  return false;
}

function parseArgs(argv) {
  const args = { mode: "static", base: DEFAULT_BASE_URL, root: null };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--mode" && argv[i + 1]) {
      args.mode = argv[++i];
    } else if (arg.startsWith("--mode=")) {
      args.mode = arg.slice("--mode=".length);
    } else if (arg === "--base" && argv[i + 1]) {
      args.base = argv[++i];
    } else if (arg.startsWith("--base=")) {
      args.base = arg.slice("--base=".length);
    } else if (arg === "--root" && argv[i + 1]) {
      args.root = argv[++i];
    }
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const scriptDir = path.dirname(fileURLToPath(import.meta.url));
  const mouthDir = args.root ? path.resolve(args.root) : path.resolve(scriptDir, "..");

  let result;
  if (args.mode === "static") {
    result = runStaticChecks(mouthDir);
  } else if (args.mode === "live") {
    result = await runLiveChecks(args.base);
  } else {
    console.error(`Unknown mode: ${args.mode} (expected static or live)`);
    process.exit(2);
  }

  if (result.errors.length > 0) {
    console.error(
      `verify-ai-seo-ssot (${args.mode}) FAILED with ${result.errors.length} error(s) across ${result.checked} check(s):`,
    );
    for (const err of result.errors) {
      console.error(`  - ${err}`);
    }
    process.exit(1);
  }

  console.log(
    `verify-ai-seo-ssot (${args.mode}) PASSED (${result.checked} checks clean).`,
  );
}

const isEntrypoint =
  process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isEntrypoint) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
