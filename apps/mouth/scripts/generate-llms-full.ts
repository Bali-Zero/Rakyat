import fs from "fs";
import path from "path";
import { buildKbliCorpus } from "../src/lib/kbli-llms-corpus";
import {
  collectLlmsArticles,
  formatLlmsCorpus,
} from "../src/lib/seo/llms-corpus";

/**
 * AI Master Data Generator
 * 1. llms-full.txt (English canonical articles with prepended summaries)
 * 2. llms-id.txt (Indonesian articles with canonical /id/ URLs and prepended summaries)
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

async function generate(): Promise<void> {
  console.log("🚀 Generating AI Master Data files...");

  const { enArticles, idArticles, skippedFrontmatterFiles } =
    collectLlmsArticles(ARTICLES_PATH);

  if (skippedFrontmatterFiles.length > 0) {
    throw new Error(
      [
        `Refusing to generate AI exports with ${skippedFrontmatterFiles.length} malformed MDX frontmatter file(s).`,
        "Fix the source article frontmatter before publishing:",
        ...skippedFrontmatterFiles.map((file) => `- ${file}`),
      ].join("\n"),
    );
  }

  const today = new Date().toISOString().split("T")[0];
  const enContent = formatLlmsCorpus(
    enArticles,
    [
      "# Bali Zero - AI Deep-Ingestion Repository (EN)",
      `# Last updated: ${today}`,
    ],
    {
      summaryHeading: "ZANTARA AI SUMMARY",
      contentLabel: "CONTENT",
    },
  );
  fs.mkdirSync(path.dirname(OUTPUT_EN), { recursive: true });
  fs.writeFileSync(OUTPUT_EN, enContent);

  if (FULL_ONLY) {
    console.log("✅ llms-full.txt generated successfully.");
    return;
  }

  const idContent = formatLlmsCorpus(
    idArticles,
    [
      "# Bali Zero - AI Deep-Ingestion Repository (ID)",
      `# Last updated: ${today}`,
    ],
    {
      summaryHeading: "RINGKASAN AI ZANTARA",
      contentLabel: "KONTEN",
    },
  );
  fs.writeFileSync(OUTPUT_ID, idContent);

  // --- 3: KBLI Master Data ---
  if (!ARTICLES_ONLY && fs.existsSync(KBLI_DATA_PATH)) {
    console.log("📊 Generating llms-kbli.txt...");
    const rawData = JSON.parse(fs.readFileSync(KBLI_DATA_PATH, "utf-8"));
    const codes = rawData.data || rawData;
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
    const latest5 = enArticles
      .filter((x) => x.isCanonical)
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
