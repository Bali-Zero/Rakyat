import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/obligations_catalog.yaml
// (rule lkpm_quarterly: "sanctions PP 28/2025 art. 355(2)") and the KBLI 2025
// dataset, whose OSS-RBA risk mapping is PP 28 Tahun 2025. PP 28/2025
// replaced PP 5/2021 as the current OSS-RBA rule. The historical remark that
// OSS was first established under PP 5/2021 is true and stays.
const slug =
  "bali-chamber-demands-oss-overhaul-targets-idr-10b-foreign-investment-floor";
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it"];
const wrongRule = /OSS-RBA[^()\n]{0,40}\(PP 5\/2021\)/i;
const rightRule = /OSS-RBA[^()\n]{0,40}\(PP 28\/2025\)/i;

describe("current OSS-RBA rule is PP 28/2025, not PP 5/2021", () => {
  it.each([
    "Under current OSS-RBA rules (PP 5/2021)",
    "Di bawah aturan OSS-RBA saat ini (PP 5/2021)",
    "Secondo le attuali regole OSS-RBA (PP 5/2021)",
  ])("rejects: %s", (sample) => expect(wrongRule.test(sample)).toBe(true));
  it.each([
    "Under current OSS-RBA rules (PP 28/2025)",
    "OSS (Online Single Submission), established under PP 5/2021",
    "Secondo le attuali regole OSS-RBA (PP 28/2025)",
    "Perka BKPM 5/2021 set the 10th",
  ])("spares: %s", (sample) => expect(wrongRule.test(sample)).toBe(false));
  it.each(locales)("%s names PP 28/2025 as the current OSS-RBA rule", (l) => {
    const raw = fs.readFileSync(path.join(root, `${slug}${l}.mdx`), "utf8");
    expect(raw).not.toMatch(wrongRule);
    expect(raw).toMatch(rightRule);
  });
});
