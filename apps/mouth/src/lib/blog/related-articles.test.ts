import { execFileSync } from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import nextConfig from "../../../next.config";
import { rankRelated } from "./related-articles";

const APP = path.resolve(path.dirname(__filename), "../../..");

function article(key: string, text: string, picks: string[] = []) {
  return { key, text, picks, locales: ["en"] };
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
    expect(rankRelated(corpus).en["visas/kitas-renewal"]).toEqual([
      "visas/kitas-costs",
      "taxes/kitas-tax",
    ]);
  });

  it("puts the editor's picks first, without unknown ones or the article itself", () => {
    expect(rankRelated(corpus).en["business/insurance"]).toEqual([
      "living/scooters",
    ]);
  });

  it("does not relate articles by a word they all share", () => {
    expect(rankRelated(corpus).en["living/scooters"]).toEqual([]);
  });

  it("chooses three among the articles of each language, however far they rank", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({
      ...article(`visas/n${i}`, `KITAS renewal ${"guide ".repeat(12 - i)}`),
      locales: i === 0 || i > 8 ? ["en", "ru"] : ["en"],
    }));
    const other = article("living/scooters", "Scooter rules");
    const { en, ru } = rankRelated([...many, other]);
    expect(en["visas/n0"]).toHaveLength(3);
    expect(ru["visas/n0"].sort()).toEqual([
      "visas/n10",
      "visas/n11",
      "visas/n9",
    ]);
    expect(Object.keys(ru)).toHaveLength(4);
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
    // Hand-written frontmatter: a list written as one slug, a number as text,
    // minutes with their unit or as an object.
    write(
      "immigration/one.mdx",
      "KITAS renewal one",
      "relatedArticles: [broken, five, four]\n",
    );
    write("immigration/two.mdx", "KITAS renewal two");
    write("immigration/three.mdx", "KITAS renewal three");
    write(
      "immigration/four.mdx",
      "KITAS renewal four",
      "readingTime: { minutes: 18 }\n",
    );
    write(
      "immigration/five.mdx",
      "KITAS renewal five",
      'readingTime: "18 min read"\n',
    );
    write("immigration/one.it.mdx", "Rinnovo KITAS uno");
    write("immigration/five.it.mdx", "Rinnovo KITAS cinque");
    write("immigration/draft.mdx", "KITAS renewal draft", "status: draft\n");
    write("immigration/hidden.mdx", "KITAS renewal hidden", "noIndex: true\n");
    write("lifestyle/scooters.mdx", "Scooters", "relatedArticles: five\n");
    write("lifestyle/broken.mdx", "KITAS renewal broken", "excerpt: 2026\n");
    generate();

    const english = await read("visas", "one", "en");
    expect(english).toHaveLength(3);
    expect(english.slice(0, 2)).toEqual([
      "KITAS renewal five",
      "KITAS renewal four",
    ]);
    expect(english.join()).not.toMatch(/draft|hidden|broken|one/);
    const { getRelatedArticles } = await import("./related-articles");
    const [five, four] = await getRelatedArticles("visas", "one", "en");
    expect([five.readingTime, four.readingTime]).toEqual([18, 1]);
    expect((await read("living", "scooters", "en"))[0]).toBe(
      "KITAS renewal five",
    );
    expect(await read("visas", "one", "it")).toEqual(["Rinnovo KITAS cinque"]);
    expect(await read("visas", "unknown", "en")).toEqual([]);
  }, 30_000);

  it("offers nothing, without an error, when the file was never built", async () => {
    expect(await read("visas", "one", "en")).toEqual([]);
  });

  it("runs before next build, and its file ships with the server", () => {
    const read = (file: string) =>
      JSON.parse(fs.readFileSync(path.join(APP, file), "utf8"));
    // npm runs `prebuild` before `build`, which is what Vercel calls.
    expect(read("package.json").scripts.prebuild).toBe(
      "tsx scripts/generate-related-articles.ts",
    );
    expect(read("vercel.json").buildCommand).toBe("npm run build");
    expect(nextConfig.outputFileTracingIncludes?.["/*"]).toContain(
      "./data/related-articles.json",
    );
  });
});
