import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { buildKbliCorpus } from "../src/lib/kbli-llms-corpus";
import {
  articleUrl,
  normalizeCategory,
  publicSlug,
} from "../src/lib/blog/categories";
import { isPublishedFrontmatter } from "../src/lib/blog/publication";

/**
 * AI Master Data Generator
 * 1. llms-full.txt (EN articles with prepended summaries)
 * 2. llms-id.txt (ID articles with prepended summaries)
 * 3. llms-kbli.txt (Structured KBLI 2025 master data)
 * 4. Updates llms.txt Freshness Signal
 */

const ARTICLES_PATH = path.join(process.cwd(), "src/content/articles");
const KBLI_DATA_PATH = path.join(
  process.cwd(),
  "data/KBLI_2025_FINAL_CLEAN.json",
);
const OUTPUT_EN = path.join(process.cwd(), "public/llms-full.txt");
const OUTPUT_ID = path.join(process.cwd(), "public/llms-id.txt");
const OUTPUT_KBLI = path.join(process.cwd(), "public/llms-kbli.txt");
const LLMS_TXT_PATH = path.join(process.cwd(), "public/llms.txt");
const ARTICLES_ONLY = process.env.LLMS_GENERATE_ARTICLES_ONLY === "1";
// The build sets ARTICLES_ONLY; a legacy FULL_ONLY=1 left in the environment
// must not stop it before the ID export and the freshness block.
const FULL_ONLY = process.env.LLMS_GENERATE_FULL_ONLY === "1" && !ARTICLES_ONLY;
const LOCALE_FILE = /\.(id|it|ru|fr)\.mdx$/;

function endOfBaliDayMs(nowMs: number = Date.now()): number {
  const baliCalendar = new Date(nowMs + 8 * 60 * 60 * 1000);
  return Date.UTC(
    baliCalendar.getUTCFullYear(),
    baliCalendar.getUTCMonth(),
    baliCalendar.getUTCDate(),
    23,
    59,
    59,
    999,
  );
}

function parseValidTime(
  value: unknown,
  maxValidMs: number = endOfBaliDayMs(),
): number | null {
  let t: number;
  if (value instanceof Date) {
    t = value.getTime();
  } else if (typeof value === "string" || typeof value === "number") {
    t = new Date(value).getTime();
  } else {
    return null;
  }
  // Ignore future placeholder timestamps (e.g. "2026-12-31") so they cannot
  // hijack the top slots of the llms.txt freshness block ahead of real updates.
  if (Number.isNaN(t) || t > maxValidMs) return null;
  return t;
}

/**
 * Returns the latest valid timestamp between publishedAt and updatedAt so
 * evergreen pillars updated after initial publication stay in llms.txt freshness.
 * An undated article sorts last: the day of the build is not a date it carries.
 */
function effectiveFreshnessAt(publishedAt: unknown, updatedAt: unknown): string {
  const pubTime = parseValidTime(publishedAt);
  const updTime = parseValidTime(updatedAt);
  if (pubTime !== null && updTime !== null) {
    return new Date(Math.max(pubTime, updTime)).toISOString();
  }
  if (pubTime !== null) return new Date(pubTime).toISOString();
  if (updTime !== null) return new Date(updTime).toISOString();
  return new Date(0).toISOString();
}

async function generate(): Promise<void> {
  console.log("🚀 Generating AI Master Data files...");

  // --- 1 & 2: Articles (EN & ID) ---
  const categories = fs.readdirSync(ARTICLES_PATH).filter((item) => {
    const itemPath = path.join(ARTICLES_PATH, item);
    return fs.statSync(itemPath).isDirectory() && !item.startsWith(".");
  });

  let enArticles: any[] = [];
  let idArticles: any[] = [];
  const skippedFrontmatterFiles: string[] = [];

  for (const category of categories) {
    const categoryPath = path.join(ARTICLES_PATH, category);
    const files = fs
      .readdirSync(categoryPath)
      .filter(
        (file) => file.endsWith(".mdx") && !file.includes(".sync-conflict-"),
      );

    const parsedFiles: {
      file: string;
      frontmatter: Record<string, any>;
      content: string;
    }[] = [];
    for (const file of files) {
      const filePath = path.join(categoryPath, file);
      const fileContents = fs.readFileSync(filePath, "utf8");
      let parsed: ReturnType<typeof matter>;
      try {
        parsed = matter(fileContents, {});
      } catch (error) {
        const message =
          error instanceof Error ? error.message.split("\n")[0] : String(error);
        const relativePath = path.relative(process.cwd(), filePath);
        skippedFrontmatterFiles.push(`${relativePath}: ${message}`);
        console.warn(`Skipping ${relativePath}: ${message}`);
        continue;
      }
      parsedFiles.push({
        file,
        frontmatter: parsed.data,
        content: parsed.content,
      });
    }

    const frontmatterByFile = new Map(
      parsedFiles.map(({ file, frontmatter }) => [file, frontmatter]),
    );

    // The site's rule (../src/lib/blog/publication): only published files
    // count, and a translation is hidden with its unpublished English article.
    const hiddenBases = new Set(
      parsedFiles
        .filter(
          ({ file, frontmatter }) =>
            !LOCALE_FILE.test(file) && !isPublishedFrontmatter(frontmatter),
        )
        .map(({ file }) => file),
    );

    for (const { file, frontmatter, content } of parsedFiles) {
      if (!isPublishedFrontmatter(frontmatter) || frontmatter.noIndex) continue;
      if (hiddenBases.has(file.replace(LOCALE_FILE, ".mdx"))) continue;

      // Category and slug both come from `../src/lib/blog/categories` — the same
      // table the site routes with. Deriving them from the folder name and the
      // raw filename here is what published ~1,600 dead URLs: see that file.
      // A translation without its own dates takes the English article's. The
      // fallback used to be the time of the build, printed as PUBLISHED.
      const base = frontmatterByFile.get(file.replace(LOCALE_FILE, ".mdx"));
      const publishedAt = frontmatter.publishedAt || base?.publishedAt;
      const articleData = {
        title: frontmatter.title,
        isCanonical: file === `${publicSlug(file)}.mdx`,
        category: normalizeCategory(category),
        url: articleUrl(category, file),
        publishedAt: publishedAt || "not stated",
        freshnessAt: effectiveFreshnessAt(
          publishedAt,
          frontmatter.updatedAt || base?.updatedAt,
        ),
        excerpt: frontmatter.excerpt || frontmatter.description || "",
        content: content.trim(),
      };

      if (file.endsWith(".id.mdx")) {
        idArticles.push(articleData);
      } else {
        enArticles.push(articleData);
      }
    }
  }

  if (skippedFrontmatterFiles.length > 0) {
    throw new Error(
      [
        `Refusing to generate AI exports with ${skippedFrontmatterFiles.length} malformed MDX frontmatter file(s).`,
        "Fix the source article frontmatter before publishing:",
        ...skippedFrontmatterFiles.map((file) => `- ${file}`),
      ].join("\n"),
    );
  }

  // Date DESC, then URL ASC. The tie-break is not cosmetic: the freshness block below
  // slices the first five canonical articles off this array, and the array is built by
  // walking readdirSync. Sorting on the date alone leaves same-date articles in
  // filesystem order, so with six canonical articles sharing one publishedAt the one
  // that gets dropped depends on the filesystem — and on a volume that happens to
  // enumerate in the order the freshness block wanted, a mutant with no sort at all
  // still looks correct. The second key makes the output a function of the content.
  const byFreshnessThenUrl = (
    a: { freshnessAt: string; url: string },
    b: { freshnessAt: string; url: string },
  ) => {
    const byDate =
      new Date(b.freshnessAt).getTime() - new Date(a.freshnessAt).getTime();
    return byDate !== 0 ? byDate : a.url.localeCompare(b.url);
  };
  enArticles.sort(byFreshnessThenUrl);
  idArticles.sort(byFreshnessThenUrl);

  const enHeader = `# Bali Zero - AI Deep-Ingestion Repository (EN)\n# Last updated: ${new Date().toISOString().split("T")[0]}\n\n`;
  let enContent = enHeader;
  enArticles.forEach((a) => {
    enContent += `\n---\nTITLE: ${a.title}\nCATEGORY: ${a.category}\nURL: ${a.url}\nPUBLISHED: ${a.publishedAt}\n\n### ZANTARA AI SUMMARY\n${a.excerpt}\n\nCONTENT:\n${a.content}\n`;
  });
  fs.mkdirSync(path.dirname(OUTPUT_EN), { recursive: true });
  fs.writeFileSync(OUTPUT_EN, enContent);

  if (FULL_ONLY) {
    console.log("✅ llms-full.txt generated successfully.");
    return;
  }

  const idHeader = `# Bali Zero - AI Deep-Ingestion Repository (ID)\n# Last updated: ${new Date().toISOString().split("T")[0]}\n\n`;
  let idContent = idHeader;
  idArticles.forEach((a) => {
    idContent += `\n---\nTITLE: ${a.title}\nCATEGORY: ${a.category}\nURL: ${a.url}\nPUBLISHED: ${a.publishedAt}\n\n### RINGKASAN AI ZANTARA\n${a.excerpt}\n\nKONTEN:\n${a.content}\n`;
  });
  fs.writeFileSync(OUTPUT_ID, idContent);

  // --- 3: KBLI Master Data ---
  if (!ARTICLES_ONLY && fs.existsSync(KBLI_DATA_PATH)) {
    console.log("📊 Generating llms-kbli.txt...");
    const rawData = JSON.parse(fs.readFileSync(KBLI_DATA_PATH, "utf-8"));
    const codes = rawData.data || rawData;

    // The row-building rules live in src/lib/kbli-llms-corpus.ts so they are
    // testable and so the committed artifact can be pinned against them. Three
    // defaults used to be inline here and each asserted something the dataset
    // does not say — see that file's header for what they published.
    // The header dates itself from the dataset's own version rather than a
    // typed month: the literal one stayed "March 2026" through the September
    // L2 re-ingestion.
    fs.writeFileSync(
      OUTPUT_KBLI,
      buildKbliCorpus(codes, rawData.metadata?.version ?? ""),
    );
  }

  // --- 4: llms.txt Freshness ---
  if (fs.existsSync(LLMS_TXT_PATH)) {
    let llmsTxt = fs.readFileSync(LLMS_TXT_PATH, "utf8");
    const freshnessHeader =
      "## Recently Published & Updated (Freshness Signal)";
    // `isCanonical` drops translations, which is NOT the same as one entry per URL:
    // 13 content folders collapse to 6 public segments (tax/ and tax-legal/ both
    // publish under /taxes/), so two canonical files sharing a slug across two of
    // those folders produce ONE url twice. The committed llms.txt carried exactly
    // that — the same two articles listed twice in this block — and the comment here
    // claimed each article appeared once. De-duplicate on the thing the block is a
    // list OF, keeping the most recent date when a url arrives more than once.
    const byUrl = new Map<string, (typeof enArticles)[number]>();
    for (const a of enArticles.filter((x) => x.isCanonical)) {
      // First wins, because the array is already sorted freshness-DESC (max of
      // publishedAt and updatedAt) above and the first sighting of a url is therefore
      // its most recent entry. Comparing dates here as well would be dead code that
      // LOOKS like the guarantee while the sort actually provides it.
      if (!byUrl.has(a.url)) byUrl.set(a.url, a);
    }
    // NO second sort here, deliberately. A reviewer proposed one, reasoning that
    // `Map.set` on an existing key updates the value without moving it, so a
    // de-duplication that kept a LATER-arriving entry could leave it at an older
    // position and let `slice(0, 5)` drop the newest article. That is true of a
    // last-wins de-duplication; this one is first-wins over an array already sorted
    // freshness-DESC, so the case cannot arise — and the probe confirmed it: removing a
    // re-sort left every test green, i.e. it was code no test could redden.
    //
    // What the reviewer was right about is the COUPLING: these five lines depend on
    // the sort eighty lines above. That dependency is written here rather than
    // defended with unprovable code, and the sort itself already carries a comment
    // explaining why its tie-break is load-bearing.
    const latest5 = [...byUrl.values()]
      .slice(0, 5)
      .map(
        (a) =>
          `- [${a.title}](${a.url}) (${new Date(a.freshnessAt).toISOString().split("T")[0]})`,
      )
      .join("\n");
    const newFreshnessSection = `${freshnessHeader}\n\n${latest5}\n\n`;

    if (llmsTxt.includes(freshnessHeader)) {
      const lines = llmsTxt.split("\n");
      const startIndex = lines.findIndex((l) => l.startsWith(freshnessHeader));
      let endIndex = lines.findIndex(
        (l, i) => i > startIndex && l.startsWith("##"),
      );
      if (endIndex === -1) endIndex = lines.length;
      lines.splice(
        startIndex,
        endIndex - startIndex,
        newFreshnessSection.trim() + "\n",
      );
      llmsTxt = lines.join("\n");
    } else {
      const titleEnd = llmsTxt.indexOf("\n") + 1;
      llmsTxt =
        llmsTxt.slice(0, titleEnd) +
        "\n" +
        newFreshnessSection +
        llmsTxt.slice(titleEnd);
    }
    fs.writeFileSync(LLMS_TXT_PATH, llmsTxt);
  }

  console.log("✅ All AI Master Data files generated successfully.");
}

generate().catch((error) => {
  console.error(error);
  process.exit(1);
});
