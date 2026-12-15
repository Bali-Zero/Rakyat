import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import {
  getLatestDailyEditorial,
  type DailyEditorial,
} from "@/lib/editorial/daily";

const DATED_FILE = /^\d{4}-\d{2}-\d{2}\.json$/;

function resolveContentDir(): string | null {
  const candidates = [
    join(process.cwd(), "src", "content", "daily-editorial"),
    join(process.cwd(), "apps", "mouth", "src", "content", "daily-editorial"),
  ];
  for (const dir of candidates) {
    try {
      readdirSync(dir);
      return dir;
    } catch {
      /* continue */
    }
  }
  return null;
}

export function getEditorialArchive(): DailyEditorial[] {
  const dir = resolveContentDir();
  const latest = getLatestDailyEditorial();
  if (!dir) return [latest];
  const entries: DailyEditorial[] = [];
  for (const file of readdirSync(dir)) {
    if (!DATED_FILE.test(file)) continue;
    try {
      const parsed = JSON.parse(
        readFileSync(join(dir, file), "utf-8"),
      ) as DailyEditorial;
      if (parsed?.date && parsed?.title) {
        entries.push(parsed);
      }
    } catch {
      /* skip malformed file */
    }
  }
  if (!entries.length) return [latest];
  entries.sort((a, b) => b.date.localeCompare(a.date));
  return entries;
}

export function sourceArticleExists(category: string, slug: string): boolean {
  const cleanCat = category.replace(/[^a-z0-9-]/gi, "");
  const cleanSlug = slug.replace(/[^a-z0-9-]/gi, "");
  if (!cleanCat || !cleanSlug) return false;
  const candidates = [
    join(
      process.cwd(),
      "src",
      "content",
      "articles",
      cleanCat,
      `${cleanSlug}.mdx`,
    ),
    join(
      process.cwd(),
      "apps",
      "mouth",
      "src",
      "content",
      "articles",
      cleanCat,
      `${cleanSlug}.mdx`,
    ),
  ];
  return candidates.some((p) => existsSync(p));
}
