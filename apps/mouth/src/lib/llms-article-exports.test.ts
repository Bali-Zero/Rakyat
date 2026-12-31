import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import {
  mkdtempSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(import.meta.url);

// "1": a legacy LLMS_GENERATE_FULL_ONLY=1 inherited from the environment must not
// stop the build flag before the ID export and the freshness block.
it.each([["0"], ["1"]])(
  "the build refreshes both article exports and freshness, excluding drafts and noIndex (inherited FULL_ONLY=%s)",
  (inheritedFullOnly) => {
    const cwd = mkdtempSync(join(tmpdir(), "llms-articles-"));
    try {
      const articles = join(cwd, "src/content/articles/immigration");
      const output = join(cwd, "public");
      mkdirSync(articles, { recursive: true });
      mkdirSync(output);
      mkdirSync(join(cwd, "data"));
      // An invalid KBLI input would throw if the article-only build touched it.
      writeFileSync(
        join(cwd, "data/KBLI_2025_FINAL_CLEAN.json"),
        "invalid JSON",
      );
      writeFileSync(join(output, "llms-kbli.txt"), "curated KBLI sentinel");
      writeFileSync(join(output, "llms-full.txt"), "stale EN export");
      writeFileSync(join(output, "llms-id.txt"), "stale ID export");
      writeFileSync(
        join(output, "llms.txt"),
        "# Directory\n## Recently Published & Updated (Freshness Signal)\n\nold freshness\n\n## Services\nKeep this section\n",
      );
      for (const [file, title, date, extra] of [
        ["current.mdx", "Current EN", "2026-09-06", ""],
        ["current.id.mdx", "Current ID", "2026-09-06", ""],
        // Two more ID translations, and their dates run AGAINST the filesystem order:
        // readdirSync yields current.id, older-1.id, older-5.id lexically, while the dates
        // want current, older-5, older-1. Without this pair the ID export had ONE publishable
        // article, so deleting `idArticles.sort(...)` left the whole suite green — the mutant
        // the POST refuter found on 2026-09-12 (round 3, finding 7). Titles avoid the word
        // "Older" because an assertion below forbids it in the ID export.
        ["older-5.id.mdx", "Lama 5 ID", "2026-09-05", ""],
        ["older-1.id.mdx", "Lama 1 ID", "2026-09-01", ""],
        // Non-English translations must never pollute the English llms-full.txt export
        // or the llms.txt freshness block.
        ["current.fr.mdx", "Current FR", "2026-09-07", ""],
        ["current.it.mdx", "Current IT", "2026-09-07", ""],
        ["current.ru.mdx", "Current RU", "2026-09-07", ""],
        ["older-5.mdx", "Older 5", "2026-09-05", ""],
        ["older-4.mdx", "Older 4", "2026-09-04", ""],
        ["older-3.mdx", "Older 3", "2026-09-03", ""],
        ["older-2.mdx", "Older 2", "2026-09-02", ""],
        ["older-1.mdx", "Older 1", "2026-09-01", ""],
        ["archived.mdx", "Archived EN", "2026-09-08", "noIndex: true\n"],
        ["archived.id.mdx", "Archived ID", "2026-09-08", "noIndex: true\n"],
        ["draft.mdx", "Draft EN", "2026-09-08", "status: draft\n"],
        ["draft.id.mdx", "Draft ID", "2026-09-08", "status: draft\n"],
        ["review.mdx", "Review EN", "2026-09-01", "status: review\n"],
        ["falsy.mdx", "Falsy EN", "2026-09-01", "status: false\n"],
        ["hbase.mdx", "Hidden Base", "2026-09-01", "status: draft\n"],
        ["hbase.id.mdx", "Terjemahan Tersembunyi", "2026-09-01", ""],
      ]) {
        writeFileSync(
          join(articles, file),
          `---\ntitle: ${title}\npublishedAt: '${date}'\n${extra}---\nBody for ${title}\n`,
        );
      }
      const { scripts } = JSON.parse(
        readFileSync(join(app, "package.json"), "utf8"),
      );
      // Read the real build's environment, so reverting its flag breaks this test.
      const flag = scripts.build.match(
        /^(LLMS_GENERATE_\w+)=1 tsx scripts\/generate-llms-full\.ts &&/,
      );
      expect(flag).not.toBeNull();
      execFileSync(
        process.execPath,
        [
          require.resolve("tsx/cli"),
          join(app, "scripts/generate-llms-full.ts"),
        ],
        {
          cwd,
          env: {
            ...process.env,
            LLMS_GENERATE_FULL_ONLY: inheritedFullOnly,
            LLMS_GENERATE_ARTICLES_ONLY: "0",
            [flag[1]]: "1",
          },
          timeout: 15000,
        },
      );
      const en = readFileSync(join(output, "llms-full.txt"), "utf8");
      const id = readFileSync(join(output, "llms-id.txt"), "utf8");
      expect(en).toContain("TITLE: Current EN");
      expect(en).not.toContain("TITLE: Current FR");
      expect(en).not.toContain("TITLE: Current IT");
      expect(en).not.toContain("TITLE: Current RU");
      expect(en).not.toContain("TITLE: Current ID");
      expect(en).toContain("CONTENT:\nBody for Current EN");
      expect(id).toMatch(
        /TITLE: Current ID\nCATEGORY: .*\nURL: https:\/\/balizero\.com\/id\/visas\/current\n/,
      );
      expect(id).toContain("KONTEN:\nBody for Current ID");
      expect(id).not.toMatch(/Current EN|Current FR|Current IT|Current RU|Older \d/);
      // The ID export is sorted by the same comparator as the EN one, and nothing proved it
      // until now: date DESC, so current (09-06) then Lama 5 (09-05) then Lama 1 (09-01),
      // which is NOT the order readdirSync hands them over.
      const idOrder = ["Current ID", "Lama 5 ID", "Lama 1 ID"].map((title) =>
        id.indexOf(`TITLE: ${title}`),
      );
      expect(idOrder.every((at) => at >= 0)).toBe(true);
      expect(idOrder).toEqual([...idOrder].sort((a, b) => a - b));
      expect(en + id).not.toMatch(/Archived|Draft|stale/);
      expect(en + id).not.toMatch(
        /Review EN|Falsy EN|Hidden Base|Terjemahan Tersembunyi/,
      );
      const directory = readFileSync(join(output, "llms.txt"), "utf8");
      expect(directory).toContain(
        [
          "## Recently Published & Updated (Freshness Signal)",
          "",
          "- [Current EN](https://balizero.com/visas/current) (2026-09-06)",
          "- [Older 5](https://balizero.com/visas/older-5) (2026-09-05)",
          "- [Older 4](https://balizero.com/visas/older-4) (2026-09-04)",
          "- [Older 3](https://balizero.com/visas/older-3) (2026-09-03)",
          "- [Older 2](https://balizero.com/visas/older-2) (2026-09-02)",
          "",
        ].join("\n"),
      );
      expect(directory).toContain("Keep this section");
      expect(directory).not.toContain("old freshness");
      expect(directory).not.toMatch(/Current FR|Older 1/);
      expect(
        directory.match(/https:\/\/balizero.com\/visas\/current/g),
      ).toHaveLength(1);
      expect(readFileSync(join(output, "llms-kbli.txt"), "utf8")).toBe(
        "curated KBLI sentinel",
      );
    } finally {
      rmSync(cwd, { recursive: true, force: true });
    }
  },
);

// A translation often carries no date of its own. The export printed the time of the
// build as its PUBLISHED date, so 21 Indonesian articles were "published" at every
// deploy and sorted ahead of the real news.
it("an undated translation takes the English date and no date is invented", () => {
  const cwd = mkdtempSync(join(tmpdir(), "llms-dates-"));
  try {
    const articles = join(cwd, "src/content/articles/immigration");
    const output = join(cwd, "public");
    mkdirSync(articles, { recursive: true });
    mkdirSync(output);
    writeFileSync(join(output, "llms.txt"), "# Directory\n");
    for (const [file, title, extra] of [
      ["dated.mdx", "Dated EN", "publishedAt: '2026-03-28'\n"],
      ["dated.id.mdx", "Undated ID", ""],
      ["newer.mdx", "Newer EN", "publishedAt: '2026-05-01'\n"],
      ["newer.id.mdx", "Newer ID", "publishedAt: '2026-05-02'\n"],
      ["bare.mdx", "Bare EN", ""],
      ["bare.id.mdx", "Bare ID", ""],
    ]) {
      writeFileSync(
        join(articles, file),
        `---\ntitle: ${title}\n${extra}---\nBody\n`,
      );
    }
    execFileSync(
      process.execPath,
      [require.resolve("tsx/cli"), join(app, "scripts/generate-llms-full.ts")],
      {
        cwd,
        env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
        timeout: 15000,
      },
    );
    const sections = (name: string) =>
      [
        ...readFileSync(join(output, name), "utf8").matchAll(
          /^TITLE: (.+)\n[^]*?^PUBLISHED: (.+)$/gm,
        ),
      ].map(([, title, published]) => [title, published]);
    expect(sections("llms-id.txt")).toEqual([
      ["Newer ID", "2026-05-02"],
      ["Undated ID", "2026-03-28"],
      ["Bare ID", "not stated"],
    ]);
    expect(sections("llms-full.txt")).toEqual([
      ["Newer EN", "2026-05-01"],
      ["Dated EN", "2026-03-28"],
      ["Bare EN", "not stated"],
    ]);
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

// The freshness block slices the first five canonical articles off an array built by
// walking readdirSync. The case that exposes the tie is SIX canonical articles sharing
// one publishedAt: without a second sort key the excluded one is whatever the filesystem
// enumerated last, and on this repo's own volume readdirSync returns names in lexical
// order — so a test that only shuffles CREATION order proves nothing, and a mutant that
// deletes the sort outright can still look green. These fixtures put each article in a
// different content folder, because the URL's category comes from the FOLDER while
// enumeration follows the folder NAME: `business_regulations` enumerates first and
// serves `/business/`, `tax-legal` enumerates last and serves `/taxes/`, so the
// enumeration order and the URL order genuinely disagree.
const SAME_DATE = "2026-09-06";
// [folder, slug, servedCategory]
const TIED: Array<[string, string, string]> = [
  ["business_regulations", "zeta", "business"],
  ["digital-nomad", "yankee", "living"],
  ["emerging_trends", "xray", "trends"],
  ["immigration", "whisky", "visas"],
  ["property", "victor", "property"],
  ["tax-legal", "uniform", "taxes"],
];
// Date must outrank URL: these are newer and zulu's URL sorts LAST of all eight.
const NEWEST: [string, string, string] = ["immigration", "zulu", "visas"];
// The SAME served category as NEWEST and the same date, from a DIFFERENT folder.
// `normalizeCategory` maps both `immigration/` and `visas/` onto `/visas/`, and
// `immigration` enumerates before `visas`, so the filesystem offers zulu first while
// the URLs order alpha first. Without this pair a tie-break that compares only the
// CATEGORY SEGMENT — `a.url.split("/")[3].localeCompare(...)` — returns 0 for every
// pair in TIED (six distinct categories, so it never has to break a real tie) and
// V8's stable sort quietly preserves the input order, which is the order the fixtures
// already wanted. That mutant survived the first version of this suite: the POST
// refuter named it on 2026-09-12, and this is the fixture that kills it.
const NEWEST_SAME_CATEGORY: [string, string, string] = [
  "visas",
  "alpha",
  "visas",
];

it.each([
  [TIED],
  [[...TIED].reverse()],
  [[TIED[3], TIED[0], TIED[5], TIED[1], TIED[4], TIED[2]]],
])(
  "freshness breaks a same-date tie by URL, not by filesystem order (creation order %#)",
  (creationOrder) => {
    const cwd = mkdtempSync(join(tmpdir(), "llms-freshness-"));
    try {
      const output = join(cwd, "public");
      mkdirSync(output, { recursive: true });
      mkdirSync(join(cwd, "data"));
      writeFileSync(
        join(output, "llms.txt"),
        "# Directory\n## Services\nKeep this section\n",
      );
      const write = (
        [folder, slug]: [string, string, string],
        date: string,
      ) => {
        const dir = join(cwd, "src/content/articles", folder);
        mkdirSync(dir, { recursive: true });
        writeFileSync(
          join(dir, `${slug}.mdx`),
          `---\ntitle: ${slug}\npublishedAt: '${date}'\n---\nBody for ${slug}\n`,
        );
      };
      for (const article of creationOrder) write(article, SAME_DATE);
      write(NEWEST, "2026-09-07");
      write(NEWEST_SAME_CATEGORY, "2026-09-07");
      execFileSync(
        require.resolve("tsx/cli"),
        [join(app, "scripts/generate-llms-full.ts")],
        {
          cwd,
          env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
          stdio: "pipe",
        },
      );
      const directory = readFileSync(join(output, "llms.txt"), "utf8");
      // The two newest first, IN URL ORDER — alpha before zulu, even though the
      // filesystem offers zulu first (immigration/ enumerates before visas/). Then the
      // tied 2026-09-06 articles whose URLs sort first: business < living < property <
      // taxes < trends < visas. Under bare filesystem order the survivors would be the
      // first five FOLDERS instead — business_regulations, digital-nomad,
      // emerging_trends, immigration, property — which keeps `xray` and `whisky`.
      // Under a category-only tie-break alpha and zulu compare equal and zulu leads.
      // This one assertion separates all three behaviours.
      expect(directory).toContain(
        [
          "## Recently Published & Updated (Freshness Signal)",
          "",
          "- [alpha](https://balizero.com/visas/alpha) (2026-09-07)",
          "- [zulu](https://balizero.com/visas/zulu) (2026-09-07)",
          "- [zeta](https://balizero.com/business/zeta) (2026-09-06)",
          "- [yankee](https://balizero.com/living/yankee) (2026-09-06)",
          "- [victor](https://balizero.com/property/victor) (2026-09-06)",
          "",
        ].join("\n"),
      );
      expect(directory).not.toContain("xray");
      expect(directory).not.toContain("whisky");
      expect(directory).not.toContain("uniform");
    } finally {
      rmSync(cwd, { recursive: true, force: true });
    }
  },
);

// The tie-break above compares `new Date(publishedAt).getTime()`, and every fixture it
// uses carries a bare date. So a mutant that replaces both `.getTime()` calls with
// `.setUTCHours(0, 0, 0, 0)` changes nothing there and survives — the POST refuter
// demonstrated exactly that on 2026-09-12, comparing 5,184 fixture pairs in memory and
// finding zero differences. A publication TIME is what separates the two functions, and
// this is the only fixture in the suite that has one.
//
// `aurora` lives in immigration/ and `borealis` in visas/, and both serve `/visas/`:
// the filesystem offers aurora first, the URLs order aurora first, the CATEGORY segment
// is equal — and the clock says borealis. Anything that loses the clock puts aurora on
// top, whether it rounds the day, drops the sort, or compares only the category.
it("freshness orders same-day articles by publication time, not by date alone", () => {
  const cwd = mkdtempSync(join(tmpdir(), "llms-freshness-time-"));
  try {
    const output = join(cwd, "public");
    mkdirSync(output, { recursive: true });
    mkdirSync(join(cwd, "data"));
    writeFileSync(
      join(output, "llms.txt"),
      "# Directory\n## Services\nKeep this section\n",
    );
    const write = (folder: string, slug: string, publishedAt: string) => {
      const dir = join(cwd, "src/content/articles", folder);
      mkdirSync(dir, { recursive: true });
      writeFileSync(
        join(dir, `${slug}.mdx`),
        `---\ntitle: ${slug}\npublishedAt: '${publishedAt}'\n---\nBody for ${slug}\n`,
      );
    };
    write("immigration", "aurora", "2026-09-08T09:00:00Z");
    write("visas", "borealis", "2026-09-08T18:00:00Z");
    execFileSync(
      require.resolve("tsx/cli"),
      [join(app, "scripts/generate-llms-full.ts")],
      {
        cwd,
        env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
        stdio: "pipe",
      },
    );
    const directory = readFileSync(join(output, "llms.txt"), "utf8");
    expect(directory).toContain(
      [
        "## Recently Published & Updated (Freshness Signal)",
        "",
        "- [borealis](https://balizero.com/visas/borealis) (2026-09-08)",
        "- [aurora](https://balizero.com/visas/aurora) (2026-09-08)",
        "",
      ].join("\n"),
    );
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

/**
 * The committed artifact, not the generator.
 *
 * public/llms.txt is what crawlers read, and it went stale: its freshness block
 * listed two articles TWICE (PP 20/2026 and CoreTax) while the generator that would
 * have rewritten it had long since stopped producing them. Every test in this file
 * exercised the generator against a temp fixture, so all of them stayed green while
 * the published file said something false.
 *
 * This one reads the file that ships.
 */
it("the committed llms.txt lists each URL once in the freshness block", () => {
  const llms = readFileSync(join(app, "public/llms.txt"), "utf8");
  const header = "## Recently Published & Updated (Freshness Signal)";
  const start = llms.indexOf(header);
  expect(
    start,
    `${header} missing from public/llms.txt`,
  ).toBeGreaterThanOrEqual(0);
  const after = llms.slice(start + header.length);
  const end = after.indexOf("\n## ");
  const block = end === -1 ? after : after.slice(0, end);

  const urls = [...block.matchAll(/\((https:\/\/[^)]+)\)/g)].map((m) => m[1]);
  expect(
    urls.length,
    "the freshness block lists no URLs at all",
  ).toBeGreaterThan(0);

  const counts = new Map<string, number>();
  for (const u of urls) counts.set(u, (counts.get(u) ?? 0) + 1);
  const duplicated = [...counts.entries()]
    .filter(([, n]) => n > 1)
    .map(([u, n]) => `${u} (${n}x)`);
  expect(
    duplicated,
    `public/llms.txt repeats these URLs in the freshness block — regenerate it with ` +
      `\`LLMS_GENERATE_ARTICLES_ONLY=1 npx tsx scripts/generate-llms-full.ts\`: ` +
      duplicated.join(", "),
  ).toEqual([]);
});

/**
 * And the generator rule that keeps it that way.
 *
 * `isCanonical` drops translations; it does NOT give one entry per URL. Thirteen
 * content folders collapse to six public segments — `tax/` and `tax-legal/` both
 * publish under `/taxes/` — so two canonical files sharing a slug across them emit
 * the same URL twice. That is reachable today, which is why the de-duplication is a
 * rule and not a tidy-up.
 */
it("the freshness block keeps one entry per URL, with the most recent date", () => {
  const cwd = mkdtempSync(join(tmpdir(), "llms-dup-"));
  try {
    const output = join(cwd, "public");
    mkdirSync(output, { recursive: true });
    mkdirSync(join(cwd, "data"), { recursive: true });
    // Two folders that collapse to the SAME public segment, same slug, two dates.
    for (const [folder, slug, date] of [
      ["tax", "shared-slug", "2026-07-25"],
      ["tax-legal", "shared-slug", "2026-08-30"],
      // A third, DISTINCT article, newer than both halves of the duplicate, so the
      // ordering assertion below has something to order.
      ["tax", "newest-one", "2026-09-09"],
    ] as const) {
      const dir = join(cwd, "src/content/articles", folder);
      mkdirSync(dir, { recursive: true });
      writeFileSync(
        join(dir, `${slug}.mdx`),
        `---\ntitle: ${slug} from ${folder}\npublishedAt: '${date}'\n---\nBody\n`,
      );
    }
    writeFileSync(
      join(output, "llms.txt"),
      "# Directory\n## Recently Published & Updated (Freshness Signal)\n\nold\n\n## Services\nKeep\n",
    );
    const { scripts } = JSON.parse(
      readFileSync(join(app, "package.json"), "utf8"),
    );
    void scripts;
    // process.execPath, not the resolved cli file as the executable: the resolved
    // entry is a plain .mjs with no exec bit, which fails EACCES on a clean checkout.
    // Two other call sites in this file take the risk; this one does not.
    execFileSync(
      process.execPath,
      [require.resolve("tsx/cli"), join(app, "scripts/generate-llms-full.ts")],
      {
        cwd,
        env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
        stdio: "pipe",
      },
    );

    const block = readFileSync(join(output, "llms.txt"), "utf8");
    const lines = block
      .split("\n")
      .filter((l) => l.includes("https://balizero.com/taxes/shared-slug"));
    expect(
      lines,
      `the shared URL should appear once, got:\n${lines.join("\n")}`,
    ).toHaveLength(1);
    // The most recent of the two dates wins.
    expect(lines[0]).toContain("(2026-08-30)");
    expect(lines[0]).toContain("shared-slug from tax-legal");

    // And the block stays ordered by date, with a third article newer than both
    // halves of the duplicate. De-duplicating keeps the FIRST sighting of a URL, which
    // is only the freshest because the array is sorted date-DESC upstream; this
    // asserts the property that dependency is there to provide, so losing the sort
    // shows up here rather than in a published file.
    const dates = [...block.matchAll(/\((\d{4}-\d{2}-\d{2})\)/g)].map(
      (m) => m[1],
    );
    expect(dates.length).toBeGreaterThan(1);
    expect(dates).toEqual([...dates].sort().reverse());
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

it("the freshness block honors updatedAt when an older published article is updated more recently", () => {
  const cwd = mkdtempSync(join(tmpdir(), "llms-updated-"));
  try {
    const output = join(cwd, "public");
    mkdirSync(output, { recursive: true });
    mkdirSync(join(cwd, "data"), { recursive: true });
    const dir = join(cwd, "src/content/articles/business");
    mkdirSync(dir, { recursive: true });

    const fixtures = [
      ["updated-pillar.mdx", "Updated Pillar", "2026-03-14", "'2026-12-15'"],
      // Unquoted YAML date: gray-matter parses this as a Date instance rather than string.
      ["unquoted-date.mdx", "Unquoted Date", "2026-03-10", "2026-12-14"],
      ["stale-update.mdx", "Stale Update", "2026-12-13", "'2026-11-01'"],
      ["bad-update.mdx", "Bad Update", "2026-12-12", "'not-a-date'"],
      ["future-update.mdx", "Future Update", "2026-12-11", "'2999-01-01'"],
    ] as const;

    for (const [file, title, pub, upd] of fixtures) {
      const updLine = upd ? `updatedAt: ${upd}\n` : "";
      writeFileSync(
        join(dir, file),
        `---\ntitle: ${title}\npublishedAt: '${pub}'\n${updLine}---\nBody for ${title}\n`,
      );
    }

    writeFileSync(
      join(output, "llms.txt"),
      "# Directory\n## Recently Published & Updated (Freshness Signal)\n\nold\n\n## Services\nKeep\n",
    );

    execFileSync(
      process.execPath,
      [require.resolve("tsx/cli"), join(app, "scripts/generate-llms-full.ts")],
      {
        cwd,
        env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
        stdio: "pipe",
      },
    );

    const directory = readFileSync(join(output, "llms.txt"), "utf8");
    expect(directory).toContain(
      [
        "## Recently Published & Updated (Freshness Signal)",
        "",
        "- [Updated Pillar](https://balizero.com/business/updated-pillar) (2026-12-15)",
        "- [Unquoted Date](https://balizero.com/business/unquoted-date) (2026-12-14)",
        "- [Stale Update](https://balizero.com/business/stale-update) (2026-12-13)",
        "- [Bad Update](https://balizero.com/business/bad-update) (2026-12-12)",
        "- [Future Update](https://balizero.com/business/future-update) (2026-12-11)",
        "",
      ].join("\n"),
    );

    const en = readFileSync(join(output, "llms-full.txt"), "utf8");
    expect(en).toContain("TITLE: Updated Pillar");
    expect(en).toContain("PUBLISHED: 2026-03-14");
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});

it("deduplicates cross-folder URL collisions in llms-full.txt and hides translations of noIndex bases", () => {
  const cwd = mkdtempSync(join(tmpdir(), "llms-dedupe-noindex-"));
  try {
    const output = join(cwd, "public");
    mkdirSync(output, { recursive: true });
    mkdirSync(join(cwd, "data"), { recursive: true });
    const taxDir = join(cwd, "src/content/articles/tax");
    const taxLegalDir = join(cwd, "src/content/articles/tax-legal");
    mkdirSync(taxDir, { recursive: true });
    mkdirSync(taxLegalDir, { recursive: true });

    writeFileSync(
      join(taxDir, "dup-guide.mdx"),
      "---\ntitle: Older Tax Dup\npublishedAt: '2026-05-01'\n---\nOld body\n",
    );
    writeFileSync(
      join(taxLegalDir, "dup-guide.mdx"),
      "---\ntitle: Newer Tax Legal Dup\npublishedAt: '2026-10-01'\n---\nNew body\n",
    );
    writeFileSync(
      join(taxDir, "hidden-base.mdx"),
      "---\ntitle: Hidden Base\npublishedAt: '2026-10-02'\nnoIndex: true\n---\nHidden EN\n",
    );
    writeFileSync(
      join(taxDir, "hidden-base.id.mdx"),
      "---\ntitle: Hidden Translation ID\npublishedAt: '2026-10-02'\n---\nHidden ID\n",
    );
    writeFileSync(join(output, "llms.txt"), "# Directory\n");

    execFileSync(
      process.execPath,
      [require.resolve("tsx/cli"), join(app, "scripts/generate-llms-full.ts")],
      {
        cwd,
        env: { ...process.env, LLMS_GENERATE_ARTICLES_ONLY: "1" },
        stdio: "pipe",
      },
    );

    const en = readFileSync(join(output, "llms-full.txt"), "utf8");
    const id = readFileSync(join(output, "llms-id.txt"), "utf8");
    expect(en.match(/^URL: https:\/\/balizero\.com\/taxes\/dup-guide$/gm)).toHaveLength(1);
    expect(en).toContain("TITLE: Newer Tax Legal Dup");
    expect(en).not.toContain("TITLE: Older Tax Dup");
    expect(id).not.toContain("Hidden Translation ID");
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
});
