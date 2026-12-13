import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: Keputusan Menteri Keuangan 456/KMK.03/2024 (pajak.go.id),
// diktum KESATU: Coretax DJP is "mulai diimplementasikan sejak tanggal
// 1 Januari 2025" (enacted in Jakarta on 30 December 2024). It was not a
// phased rollout from 2026 and not a 2024-2026 launch window.
const root = path.join(process.cwd(), "src/content/articles");
const all = ["", ".id", ".it", ".fr", ".ru"];
// [category, slug, minimum right claims, language files that exist]
const articles = [
  ["business", "art-of-strategic-patience", 1, all],
  ["business", "accounting-software-indonesia", 2, all],
  ["tax", "coretax-npwp-problems-2026", 2, ["", ".id", ".it"]],
] as const;

// Wrong claims, scoped to the Coretax entity: within a short window after the
// word Coretax (a YAML-wrapped answer may break the line), a 2024-2026 launch
// window or a start on 1 January 2026.
const wrongDate = [
  "2024\\s*[-\u2013]\\s*2026",
  "2024\\s+(?:to|al|\u00e0|\u043f\u043e)\\s+2026",
  "(?:January 1,|1\u00b0 gennaio|1 Januari|1er janvier|1 \u044f\u043d\u0432\u0430\u0440\u044f)\\s+2026",
].join("|");
const rightDate =
  "(?:January 1, 2025|1 January 2025|1\u00b0 gennaio 2025|1 Januari 2025|1er janvier 2025|1 \u044f\u043d\u0432\u0430\u0440\u044f 2025)";
const scoped = (date: string) =>
  new RegExp(`core\\s?tax[\\s\\S]{0,260}?(?:${date})`, "giu");
// The date can also come first: "On 1 January 2026 DJP launched Coretax".
const dateFirst = new RegExp(
  `(?:${wrongDate})[^\\n]{0,80}?(?:lanciato|meluncurkan|launched)[^\\n]{0,20}?core\\s?tax`,
  "giu",
);
const wrongHits = (raw: string) => [
  ...(raw.match(scoped(wrongDate)) ?? []),
  ...(raw.match(dateFirst) ?? []),
];
const rightHits = (raw: string) => raw.match(scoped(rightDate))?.length ?? 0;

describe("Coretax DJP start date is 1 January 2025", () => {
  it.each([
    "CoreTax is DJP's new system launched in phases from 2024-2026.",
    "CoreTax lancé par phases de 2024 à 2026.",
    "CoreTax lanciato a fasi dal 2024 al 2026.",
    "Coretax is rolling out in phases since January 1, 2026",
    "Coretax system launched January 1, 2026 has widespread issues",
    "Il 1\u00b0 gennaio 2026, il DJP ha lanciato **Coretax**",
    "Coretax (diluncurkan 1 Januari 2026)",
    "Coretax mulai diterapkan sejak 1 Januari 2026.",
    "Coretax \u0432\u043d\u0435\u0434\u0440\u044f\u0435\u0442\u0441\u044f \u0441 1 \u044f\u043d\u0432\u0430\u0440\u044f 2026 \u0433\u043e\u0434\u0430",
  ])("rejects the wrong claim: %s", (sample) =>
    expect(wrongHits(sample).length).toBe(1),
  );
  it.each([
    "Coretax has been in use since January 1, 2025 (KMK 456/KMK.03/2024).",
    "Coretax est en service depuis le 1er janvier 2025.",
    "Integrazione CoreTax annunciata per il 2026",
    "Jurnal.id and Accurate have announced CoreTax integration for 2026.",
    "Il 1\u00b0 gennaio 2026 scade il termine OSS, Coretax non c'entra.",
    "KBLI 2025 transition window, deadline 1 January 2026 for OSS.",
  ])("spares: %s", (sample) => expect(wrongHits(sample).length).toBe(0));
  it.each(
    articles.flatMap(([category, slug, min, locales]) =>
      locales.map((locale) => [category, slug, locale, min] as const),
    ),
  )(
    "%s/%s%s names 1 January 2025 and never the wrong start",
    (category, slug, locale, min) => {
      const raw = fs.readFileSync(
        path.join(root, category, `${slug}${locale}.mdx`),
        "utf8",
      );
      expect(wrongHits(raw)).toEqual([]);
      expect(rightHits(raw)).toBeGreaterThanOrEqual(min);
    },
  );
});
