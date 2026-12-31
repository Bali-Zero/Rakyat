import { execFileSync } from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import nextConfig from "../../../next.config";
import { rankRelated } from "./related-articles";

const APP = path.resolve(path.dirname(__filename), "../../..");

function article(key: string, text: string, picks: string[] = []) {
  return { key, text, picks };
}

describe("rankRelated", () => {
  const corpus = [
    article("visas/kitas-renewal", "KITAS renewal guide Bali"),
    article("visas/kitas-costs", "KITAS renewal costs Bali"),
    article("taxes/kitas-tax", "KITAS renewal taxes Bali"),
    article("living/scooters", "Scooter rules Bali"),
    article("business/insurance", "Insurance broker licence Bali", [
      "scooters",
      "gone",
      "insurance",
    ]),
  ];

  it("puts the closest articles first, the same category ahead", () => {
    expect(rankRelated(corpus, 8)["visas/kitas-renewal"]).toEqual([
      "visas/kitas-costs",
      "taxes/kitas-tax",
    ]);
  });

  it("puts the editor's picks first, without unknown ones or the article itself", () => {
    expect(rankRelated(corpus, 8)["business/insurance"]).toEqual([
      "living/scooters",
    ]);
  });

  it("does not relate articles by a word they all share", () => {
    expect(rankRelated(corpus, 8)["living/scooters"]).toEqual([]);
  });

  it("keeps at most the limit", () => {
    expect(rankRelated(corpus, 1)["visas/kitas-renewal"]).toHaveLength(1);
  });
});

describe("the build step and the reader", () => {
  let site: string;

  function write(name: string, title: string, extra = "") {
    const file = path.join(site, "src/content/articles", name);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(
      file,
      `---\ntitle: "${title}"\npublishedAt: "2026-01-01"\n${extra}---\n\nText.\n`,
    );
  }

  function generate() {
    fs.mkdirSync(path.join(site, "data"), { recursive: true });
    execFileSync(
      process.execPath,
      [
        require.resolve("tsx/cli"),
        "--tsconfig",
        path.join(APP, "tsconfig.json"),
        path.join(APP, "scripts/generate-related-articles.ts"),
      ],
      { cwd: site, stdio: "pipe" },
    );
  }

  async function read(category: string, slug: string, locale: string) {
    const { getRelatedArticles } = await import("./related-articles");
    return (await getRelatedArticles(category, slug, locale)).map(
      (a) => a.title,
    );
  }

  beforeEach(() => {
    site = fs.mkdtempSync(path.join(os.tmpdir(), "related-"));
    vi.spyOn(process, "cwd").mockReturnValue(site);
    vi.resetModules();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    fs.rmSync(site, { recursive: true });
  });

  it("offers three articles, published and in the reader's language", async () => {
    for (const n of ["one", "two", "three", "four", "five"]) {
      write(`immigration/${n}.mdx`, `KITAS renewal ${n}`);
    }
    write("immigration/five.it.mdx", "Rinnovo KITAS cinque");
    write("immigration/draft.mdx", "KITAS renewal draft", "status: draft\n");
    write("immigration/hidden.mdx", "KITAS renewal hidden", "noIndex: true\n");
    write("lifestyle/scooters.mdx", "Scooters");
    generate();

    const english = await read("visas", "one", "en");
    expect(english).toHaveLength(3);
    expect(english.join()).not.toMatch(/draft|hidden|one/);
    expect(await read("visas", "one", "it")).toEqual(["Rinnovo KITAS cinque"]);
    expect(await read("visas", "unknown", "en")).toEqual([]);
  }, 30_000);

  it("offers nothing, without an error, when the file was never built", async () => {
    expect(await read("visas", "one", "en")).toEqual([]);
  });

  it("runs before next build, and its file ships with the server", () => {
    const { build } = JSON.parse(
      fs.readFileSync(path.join(APP, "package.json"), "utf8"),
    ).scripts;
    expect(build).toMatch(
      /&& tsx scripts\/generate-related-articles\.ts && .*next build/,
    );
    expect(nextConfig.outputFileTracingIncludes?.["/*"]).toContain(
      "./data/related-articles.json",
    );
  });
});
