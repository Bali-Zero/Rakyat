import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  hasRobotsNoindexMeta,
  runLiveChecks,
  runStaticChecks,
} from "../../../scripts/verify-ai-seo-ssot.mjs";

const tmpDirs: string[] = [];

function makeFixtureRoot() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "ssot-guard-"));
  tmpDirs.push(root);
  for (const rel of [
    "public",
    "src/components/seo",
    "src/app",
    "src/components/book",
    "src/data",
    "data",
    "src/components/r19/home",
    "src/content/articles/immigration",
  ]) {
    fs.mkdirSync(path.join(root, rel), { recursive: true });
  }

  fs.writeFileSync(
    path.join(root, "public/llms.txt"),
    [
      "Operating company: PT BAYU BALI NOL (trading as Bali Zero; heritage CV BAYU SANTERO, 2006)",
      "Email: zantara@balizero.com",
      "Working KITAS Onshore: IDR 36,500,000",
      "PT PMA setup: IDR 25,000,000",
      "SLHS: IDR 10,000,000 (fixed fee; KAN lab pass-through)",
    ].join("\n"),
  );
  fs.writeFileSync(
    path.join(root, "src/components/seo/ssot-organization.ts"),
    'export const ORG = { legalName: "PT Bayu Bali Nol", foundingDate: "2006", heritage: "CV Bayu Santero" };',
  );
  fs.writeFileSync(
    path.join(root, "src/app/layout.tsx"),
    'export const metadata = { other: { "geo.region": "ID-BA" } };',
  );
  fs.writeFileSync(
    path.join(root, "src/components/book/book-data.ts"),
    'export const COPY = "© 2026 PT Bayu Bali Nol · 1,559 KBLI 2025 codes";',
  );
  fs.writeFileSync(
    path.join(root, "src/data/services_data.ts"),
    'export const S = { k: "SLHS (Sertifikat Laik Higiene Sanitasi)", doc: "SKTT", days: 183 };',
  );
  fs.writeFileSync(
    path.join(root, "data/bali-zero-prices.json"),
    JSON.stringify({
      services_by_category: {
        company_services: {
          "SLHS (Sertifikat Laik Higiene Sanitasi)": { price: "10.000.000 IDR" },
        },
        kitas_permits: {
          "Working KITAS (Altus/Onshore)": { price: "36.500.000 IDR" },
        },
      },
    }),
  );
  fs.writeFileSync(
    path.join(root, "src/components/r19/home/Entry.tsx"),
    '<BrandWordmark prefix="My " />',
  );
  fs.writeFileSync(
    path.join(root, "src/components/r19/home/Journal.tsx"),
    '<BrandWordmark prefix="The " suffix=" Journal" />',
  );
  fs.writeFileSync(
    path.join(root, "src/content/articles/immigration/kitas-extension-renewal-guide.mdx"),
    "---\ntitle: KITAS\n---\n\n## Codes\nE31A E31B E31E\n",
  );
  return root;
}

afterEach(() => {
  while (tmpDirs.length > 0) {
    fs.rmSync(tmpDirs.pop()!, { recursive: true, force: true });
  }
});

describe("verify-ai-seo-ssot guardrail", () => {
  it("passes static checks on a clean SSOT fixture tree", () => {
    const root = makeFixtureRoot();
    const res = runStaticChecks(root);
    expect(res.errors).toEqual([]);
    expect(res.checked).toBeGreaterThanOrEqual(9);
  });

  it("flags corporate drift, SKLD, SLHS 'Starting from', bad prices, ALIZER, and **## headings", () => {
    const root = makeFixtureRoot();
    fs.appendFileSync(path.join(root, "public/llms.txt"), "\nPT Bali Zero Investama\nSLHS Starting from IDR 10M\n");
    fs.appendFileSync(path.join(root, "src/data/services_data.ts"), "\n// SKLD\n");
    fs.writeFileSync(
      path.join(root, "src/components/r19/home/Entry.tsx"),
      '<span>{"ALI"}</span><div>My ALIZER</div>',
    );
    fs.writeFileSync(
      path.join(root, "data/bali-zero-prices.json"),
      JSON.stringify({
        services_by_category: {
          company_services: {
            "SLHS (Sertifikat Laik Higiene Sanitasi)": { price: "110.000.000 IDR" },
          },
          kitas_permits: {
            "Working KITAS (Altus/Onshore)": { price: "136.500.000 IDR" },
          },
        },
      }),
    );
    fs.writeFileSync(
      path.join(root, "src/content/articles/immigration/kitas-extension-renewal-guide.mdx"),
      "**## Broken heading\nE26 E32",
    );
    const res = runStaticChecks(root);
    expect(res.errors.some((e) => e.includes("forbidden corporate name"))).toBe(true);
    expect(res.errors.some((e) => e.includes("fixed SLHS"))).toBe(true);
    expect(res.errors.some((e) => e.includes("SKLD"))).toBe(true);
    expect(res.errors.some((e) => e.includes("fractured 'ALI' text node"))).toBe(true);
    expect(res.errors.some((e) => e.includes("fractured ALIZER string"))).toBe(true);
    expect(res.errors.some((e) => e.includes("SLHS price is not 10.000.000 IDR"))).toBe(true);
    expect(res.errors.some((e) => e.includes("Working KITAS Onshore price is not 36.500.000 IDR"))).toBe(true);
    expect(res.errors.some((e) => e.includes("**##"))).toBe(true);
    expect(res.errors.some((e) => e.includes("E26/E32"))).toBe(true);
  });

  it("verifies live mode responses including 404 healthcheck and llms.txt links", async () => {
    const mockFetch = async (url: string) => {
      const u = new URL(url);
      if (
        u.pathname === "/__healthcheck-missing-slug" ||
        u.pathname === "/not-a-category/__healthcheck-missing-slug"
      ) {
        return new Response("Not Found", { status: 404 });
      }
      if (u.pathname === "/business/__healthcheck-missing-slug") {
        return new Response(
          '<html><head><meta name="robots" content="noindex"/></head><body></body></html>',
          { status: 200 },
        );
      }
      if (u.pathname === "/llms.txt") {
        return new Response(
          "PT BAYU BALI NOL\nhttps://balizero.com/book\nhttps://balizero.com/chat\nhttps://kita.balizero.com/chat\n",
          { status: 200 },
        );
      }
      if (u.origin === "https://balizero.com" && u.pathname === "/chat") {
        return new Response(null, {
          status: 301,
          headers: { location: "https://kita.balizero.com/chat" },
        });
      }
      const body =
        u.pathname === "/"
          ? '<html><body><h1>Bali Zero</h1><script type="application/ld+json">{"legalName":"PT Bayu Bali Nol","foundingDate":"2006"}</script></body></html>'
          : "<html><body><h1>Page</h1></body></html>";
      return new Response(body, { status: 200 });
    };

    const res = await runLiveChecks("https://balizero.com", mockFetch as typeof fetch);
    expect(res.errors).toEqual([]);
    expect(res.checked).toBeGreaterThanOrEqual(11);
  });

  it("rejects non-200 llms links (including 204) and deceptive /chat redirect targets", async () => {
    const mockFetch = async (url: string) => {
      const u = new URL(url);
      if (
        u.pathname === "/__healthcheck-missing-slug" ||
        u.pathname === "/not-a-category/__healthcheck-missing-slug"
      ) {
        return new Response("Not Found", { status: 404 });
      }
      if (u.pathname === "/business/__healthcheck-missing-slug") {
        return new Response(
          '<html><head><meta name="robots" content="noindex"/></head><body></body></html>',
          { status: 200 },
        );
      }
      if (u.pathname === "/llms.txt") {
        return new Response(
          "PT BAYU BALI NOL\nhttps://balizero.com/linked-only\nhttps://balizero.com/chat\n",
          { status: 200 },
        );
      }
      if (u.pathname === "/linked-only") {
        return new Response(null, { status: 204 });
      }
      if (u.pathname === "/chat") {
        return new Response(null, {
          status: 301,
          headers: { location: "https://kita.balizero.com/chat.evil" },
        });
      }
      const body =
        u.pathname === "/"
          ? '<html><body><h1>Bali Zero</h1><script type="application/ld+json">{"legalName":"PT Bayu Bali Nol","foundingDate":"2006"}</script></body></html>'
          : "<html><body><h1>Page</h1></body></html>";
      return new Response(body, { status: 200 });
    };

    const res = await runLiveChecks("https://balizero.com", mockFetch as typeof fetch);
    expect(res.errors.some((e) => e.includes("/linked-only returned HTTP 204"))).toBe(true);
    expect(res.errors.some((e) => e.includes("/chat redirected to unexpected location"))).toBe(true);
  });

  it("flags missing SSR <h1> on /visa-oracle and indexable unknown article slugs", async () => {
    const mockFetch = async (url: string) => {
      const u = new URL(url);
      if (u.pathname === "/__healthcheck-missing-slug") {
        return new Response("Not Found", { status: 404 });
      }
      if (u.pathname === "/not-a-category/__healthcheck-missing-slug") {
        return new Response("Phantom", { status: 200 });
      }
      if (u.pathname === "/business/__healthcheck-missing-slug") {
        return new Response("<html><head></head><body>Phantom</body></html>", { status: 200 });
      }
      if (u.pathname === "/llms.txt") {
        return new Response("PT BAYU BALI NOL\n", { status: 200 });
      }
      if (u.pathname === "/visa-oracle") {
        return new Response("<html><body><h2>Guide</h2></body></html>", { status: 200 });
      }
      const body =
        u.pathname === "/"
          ? '<html><body><h1>Bali Zero</h1><script type="application/ld+json">{"legalName":"PT Bayu Bali Nol","foundingDate":"2006"}</script></body></html>'
          : "<html><body><h1>Page</h1></body></html>";
      return new Response(body, { status: 200 });
    };

    const res = await runLiveChecks("https://balizero.com", mockFetch as typeof fetch);
    expect(res.errors.some((e) => e.includes("GET /visa-oracle is missing an <h1> element"))).toBe(true);
    expect(res.errors.some((e) => e.includes("GET /not-a-category/__healthcheck-missing-slug returned HTTP 200"))).toBe(true);
    expect(res.errors.some((e) => e.includes("without meta robots noindex"))).toBe(true);
  });

  it("rewrites balizero.com llms.txt links against preview --base while keeping kita.balizero.com direct", async () => {
    const requestedUrls: string[] = [];
    const mockFetch = async (url: string) => {
      requestedUrls.push(url);
      const u = new URL(url);
      if (
        u.pathname === "/__healthcheck-missing-slug" ||
        u.pathname === "/not-a-category/__healthcheck-missing-slug"
      ) {
        return new Response("Not Found", { status: 404 });
      }
      if (u.pathname === "/business/__healthcheck-missing-slug") {
        return new Response(
          '<html><head><meta name="robots" content="noindex"/></head><body></body></html>',
          { status: 200 },
        );
      }
      if (u.pathname === "/llms.txt") {
        return new Response(
          "PT BAYU BALI NOL\nhttps://balizero.com/book\nhttps://kita.balizero.com/chat\n",
          { status: 200 },
        );
      }
      const body =
        u.pathname === "/"
          ? '<html><body><h1>Bali Zero</h1><script type="application/ld+json">{"legalName":"PT Bayu Bali Nol","foundingDate":"2006"}</script></body></html>'
          : "<html><body><h1>Page</h1></body></html>";
      return new Response(body, { status: 200 });
    };

    const res = await runLiveChecks("https://preview.balizero.com", mockFetch as typeof fetch);
    expect(res.errors).toEqual([]);
    expect(requestedUrls).toContain("https://preview.balizero.com/book");
    expect(requestedUrls).toContain("https://kita.balizero.com/chat");
    expect(requestedUrls).not.toContain("https://balizero.com/book");
  });

  it("parses robots noindex meta tags independently of attribute order and rejects deceptive tokens", async () => {
    const accepted = [
      '<meta name="robots" content="noindex"/>',
      '<meta content="noindex" name="robots">',
      '<meta name="ROBOTS" content="follow, NOINDEX">',
      "<meta name=robots content=noindex>",
      "<meta name=robots content=noindex/>",
    ];
    for (const tag of accepted) {
      expect(hasRobotsNoindexMeta(`<html><head>${tag}</head></html>`)).toBe(true);
    }

    const rejected = [
      '<meta data-name="robots" content="noindex">',
      '<meta name="robots" content="x-noindex">',
      '<meta name="robots" content="noindex-foo">',
      '<!-- <meta name="robots" content="noindex"> -->',
      '<meta name="googlebot" content="noindex">',
    ];
    for (const tag of rejected) {
      expect(hasRobotsNoindexMeta(`<html><head>${tag}</head></html>`)).toBe(false);
    }

    for (const tag of ['<meta content="noindex" name="robots">', '<meta name="robots" content="x-noindex">']) {
      const mockFetch = async (url: string) => {
        const u = new URL(url);
        if (
          u.pathname === "/__healthcheck-missing-slug" ||
          u.pathname === "/not-a-category/__healthcheck-missing-slug"
        ) {
          return new Response("Not Found", { status: 404 });
        }
        if (u.pathname === "/business/__healthcheck-missing-slug") {
          return new Response(`<html><head>${tag}</head><body></body></html>`, { status: 200 });
        }
        if (u.pathname === "/llms.txt") {
          return new Response("PT BAYU BALI NOL\n", { status: 200 });
        }
        const body =
          u.pathname === "/"
            ? '<html><body><h1>Bali Zero</h1><script type="application/ld+json">{"legalName":"PT Bayu Bali Nol","foundingDate":"2006"}</script></body></html>'
            : "<html><body><h1>Page</h1></body></html>";
        return new Response(body, { status: 200 });
      };

      const res = await runLiveChecks("https://balizero.com", mockFetch as typeof fetch);
      if (tag.includes("x-noindex")) {
        expect(res.errors.some((e) => e.includes("without meta robots noindex"))).toBe(true);
      } else {
        expect(res.errors).toEqual([]);
      }
    }
  });
});
