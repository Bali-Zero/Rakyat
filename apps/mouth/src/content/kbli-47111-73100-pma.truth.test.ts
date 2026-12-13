import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the KBLI 2025 record of apps/mouth/data/KBLI_2025_FINAL_CLEAN.json
// (pma_cap_verified) from Perpres 10/2021 Lampiran II:
//   47111 (minimarket) = TERBATAS, pma_max_asing 0, reserved for cooperatives
//   and MSMEs, so a PT PMA cannot hold it (pinned by src/lib/kbli-pma-cap.test.ts);
//   73100 (advertising) = TERBUKA, pma_max_asing 100, no 49% cap.
// GR 28/2025 lists licensing scales for 47111; it did not open the code to PMA.
const slug = "kbli-2025-great-transition";
const root = path.join(process.cwd(), "src/content/articles/business");
const locales = ["", ".id", ".it", ".fr", ".ru"];

// A line about 47111 / minimarkets that calls the code open to foreign capital.
const aboutMinimarket = /47111|minimarket/i;
const opensMinimarket =
  /open to PMA|technically open|technically opening|potentially open|open to large-scale|qualified opening|liberali[sz]ation|terbuka untuk usaha besar|secara teknis mulai terbuka|berpotensi terbuka|pembukaan bersyarat|liberalisasi|aperto alle|apertura qualificata|potenzialmente aperto|tecnicamente in apertura|liberalizzazione|libéralisation|открыт(?:а|о|ы|ый)?\s+для\s+(?:иностранн|PMA|крупного)|технически открываются|потенциально открыты|либерализация/iu;
// A line about advertising 73100 / ad agencies that puts a 49% cap on it.
const aboutAds = /73100|ad agency|agensi iklan|agenzia pubblicitaria/i;
const capsAdsAt49 = /49\s?%/u;

const wrongMinimarket = (line: string) =>
  aboutMinimarket.test(line) && opensMinimarket.test(line);
const wrongAds = (line: string) =>
  aboutAds.test(line) && capsAdsAt49.test(line);
const minimarketRight = (line: string) =>
  /47111/.test(line) && /(?<![\d.])0\s?%/.test(line);
const adsRight = (line: string) =>
  /73100/.test(line) && /(?<![\d.])100\s?%/.test(line);

const read = (locale: string) =>
  fs.readFileSync(path.join(root, `${slug}${locale}.mdx`), "utf8").split("\n");

describe("KBLI 47111 is closed to PMA and 73100 has no 49% cap", () => {
  it.each([
    'answer: "KBLI 47111 is now technically open to PMA under GR 28/2025."',
    "Minimarkets (47111): now potentially open to PMA, KKPR required",
    "KBLI 47111 kini terbuka untuk usaha besar, termasuk PMA",
    "KBLI 47111 è ora aperto alle imprese di grande scala",
    "KBLI 47111 теперь открыт для крупного бизнеса",
    "the liberalization of sectors such as minimarkets (KBLI 47111)",
  ])("rejects an opening of 47111: %s", (s) =>
    expect(wrongMinimarket(s)).toBe(true),
  );
  it.each([
    "KBLI 47111 is reserved for cooperatives and MSMEs (0% foreign ownership)",
    "Boutiques (47192) are generally 100% open to foreign investment",
    "Liberalization of the e-commerce sector (47901)",
    "KBLI 47111 riservato a cooperative e MSME, 0% di proprietà straniera",
  ])("spares: %s", (s) => expect(wrongMinimarket(s)).toBe(false));

  it.each([
    "- **Advertising (KBLI 73100):** Strictly limited to **49% foreign ownership**",
    '- "Ad Agency" activities (73100): **Restricted to 49%** foreign ownership',
    "Kegiatan Agensi Iklan (73100): Dibatasi hingga 49% kepemilikan asing",
    "Attività di Agenzia pubblicitaria (73100): limitate al 49%",
  ])("rejects a 49 percent cap on advertising: %s", (s) =>
    expect(wrongAds(s)).toBe(true),
  );
  it.each([
    "- **Advertising (KBLI 73100):** Open to **100% foreign ownership**",
    "Minimum capital for a PT PMA is 49% of nothing here (KBLI 47192)",
    "- Stati Uniti 49% quota (KBLI 74192 design)",
  ])("spares: %s", (s) => expect(wrongAds(s)).toBe(false));

  it.each(locales)("%s never opens 47111 and never caps 73100 at 49%", (l) => {
    const lines = read(l);
    expect(lines.filter(wrongMinimarket)).toEqual([]);
    expect(lines.filter(wrongAds)).toEqual([]);
  });

  it.each(locales)("%s states 47111 at zero percent foreign ownership", (l) => {
    expect(read(l).filter(minimarketRight).length).toBeGreaterThanOrEqual(
      l === ".fr" ? 1 : 3,
    );
  });

  it.each(locales.filter((l) => l !== ".fr"))(
    "%s states 73100 at full foreign ownership",
    (l) => {
      expect(read(l).filter(adsRight).length).toBeGreaterThanOrEqual(2);
    },
  );
});
