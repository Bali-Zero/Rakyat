import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: Keputusan Menteri Keuangan 456/KMK.03/2024 (pajak.go.id),
// diktum KESATU: Coretax DJP is "mulai diimplementasikan sejak tanggal
// 1 Januari 2025" (enacted in Jakarta on 30 December 2024). It was not a
// phased rollout from 2026, not a 2024-2026 launch window and not a January
// 2026 launch.
const root = path.join(process.cwd(), "src/content/articles");
const all = ["", ".id", ".it", ".fr", ".ru"];
type Mins = Record<string, number>;
// [category, slug, language files that exist, minimum right claims per file]
const articles: [string, string, string[], Mins][] = [
  [
    "business",
    "art-of-strategic-patience",
    all,
    { "": 1, ".id": 1, ".it": 1, ".fr": 1, ".ru": 1 },
  ],
  [
    "business",
    "accounting-software-indonesia",
    all,
    { "": 2, ".id": 2, ".it": 2, ".fr": 2, ".ru": 2 },
  ],
  [
    "business",
    "kbli-2025-great-transition",
    all,
    { "": 1, ".id": 1, ".it": 1, ".fr": 0, ".ru": 1 },
  ],
  [
    "business",
    "kbli-2025-wholesale-machinery-construction-bali",
    all,
    { "": 1, ".id": 1, ".it": 1, ".fr": 1, ".ru": 1 },
  ],
  [
    "tax",
    "coretax-npwp-problems-2026",
    ["", ".id", ".it"],
    { "": 2, ".id": 2, ".it": 2 },
  ],
  [
    "tax",
    "tax-compliance-checklist-pt-pma",
    ["", ".id", ".it"],
    { "": 0, ".id": 0, ".it": 0 },
  ],
  [
    "tax-legal",
    "indonesia-2025-tax-rules-for-investors-what-actually-changed",
    all,
    { "": 0, ".id": 1, ".it": 1, ".fr": 0, ".ru": 0 },
  ],
];

const month = "(?:January|Januari|gennaio|janvier|январе|января)";
const startVerb =
  "(?:launch\\p{L}*|rolled? out|rolling out|go(?:es)? live|went live|began|started|implement\\p{L}*|lanci\\p{L}+|partit\\p{L}|avviat\\p{L}+|diluncurkan|meluncur\\p{L}*|dimulai|diterapkan|déploy\\p{L}+|lancé\\p{L}*|démarr\\p{L}+|запущ\\p{L}+|внедр\\p{L}+)";
// Wrong claims, always scoped to the Coretax entity (a window before or after
// the word, because a YAML-wrapped answer may break the line).
// Patterns that carry their own start wording, so they bind to Coretax in
// either order.
const selfTied = [
  // a start verb near month-year 2026: "Launched in January 2026"
  startVerb + "[^.\\n]{0,50}?" + month + "\\s+2026",
  // "In 2026, the arrival of ..." and its translations
  "2026(?:\\s+(?:году|год))?,?\\s+(?:the\\s+)?(?:arrival|l'arrivée|l'arrivo|kehadiran|появление)",
  // undated "launched on 1 January" / "Mulai 1 Januari" / "partito il 1° gennaio"
  "(?:launched(?: on)?|partito il|lanciato il|mulai|dimulai pada|diluncurkan)\\s+1(?:°|er)?\\s+(?:gennaio|January|Januari|janvier)(?!\\s*\\d)",
].join("|");
const wrongDate = [
  // a 2024-2026 launch window
  "2024\\s*[-–]\\s*2026",
  "2024\\s+(?:to|al|à|по)\\s+2026",
  // a full date on 1 January 2026
  "(?:January 1,|1° gennaio|1 Januari|1er janvier|1 января)\\s+2026",
  // year-only after a start preposition: "since 2026", "dal 2026", "sejak 2026"
  "(?:since|from|dal|dall'|sejak|mulai|depuis|dès|с)\\s+(?:the year\\s+|tahun\\s+)?2026",
  selfTied,
].join("|");
const rightDate =
  "(?:January 1, 2025|1 January 2025|1° gennaio 2025|1 Januari 2025|1er janvier 2025|1 января 2025|(?:January|Januari|gennaio|janvier|январе) 2025)";
const near = (date: string) =>
  new RegExp(
    "core\\s?tax[\\s\\S]{0,260}?(?:" +
      date +
      ")|(?:" +
      date +
      ")[\\s\\S]{0,120}?core\\s?tax",
    "giu",
  );
// The date can also come first, but then only a start verb ties it to Coretax:
// "On 1 January 2026 DJP launched Coretax" (a bare date near Coretax is not a
// claim about its start).
const dateFirst = new RegExp(
  "(?:" + wrongDate + ")[^\\n]{0,80}?" + startVerb + "[^\\n]{0,20}?core\\s?tax",
  "giu",
);
const forward = (date: string) =>
  new RegExp("core\\s?tax[\\s\\S]{0,260}?(?:" + date + ")", "giu");
const backward = new RegExp(
  "(?:" + selfTied + ")[\\s\\S]{0,120}?core\\s?tax",
  "giu",
);
const wrongHits = (raw: string) => [
  ...(raw.match(backward) ?? []),
  ...(raw.match(forward(wrongDate)) ?? []),
  ...(raw.match(dateFirst) ?? []),
];
const rightHits = (raw: string) => raw.match(near(rightDate))?.length ?? 0;

describe("Coretax DJP start date is 1 January 2025", () => {
  it.each([
    "CoreTax is DJP's new system launched in phases from 2024-2026.",
    "CoreTax lancé par phases de 2024 à 2026.",
    "CoreTax lanciato a fasi dal 2024 al 2026.",
    "Coretax is rolling out in phases since January 1, 2026",
    "Coretax mulai diterapkan sejak 1 Januari 2026.",
    "Coretax внедряется с 1 января 2026 года",
    "Coretax system launched January 1, 2026 has widespread issues",
    "Il 1° gennaio 2026, il DJP ha lanciato **Coretax**",
    "Coretax (diluncurkan 1 Januari 2026)",
    "Launched in January 2026, the Coretax Administration System integrates all taxes",
    "Diluncurkan pada Januari 2026, Sistem Administrasi Coretax",
    "Lanciato nel gennaio 2026, il Sistema di amministrazione Coretax",
    "Lancé en janvier 2026, le système Coretax",
    "Запущенная в январе 2026 года, Система Coretax",
    "Yes, Coretax has been rolling out since 2026 and links KBLI codes",
    "Coretax dalam tahap implementasi sejak 2026",
    "Coretax e in fase di implementazione dal 2026",
    "Coretax est déployé depuis 2026",
    "Coretax внедряется с 2026 года",
    "In 2026, the arrival of the Core Tax Administration System (CTAS) ended it",
    "Nel 2026, l'arrivo del Core Tax Administration System ha posto fine",
    "Il sistema Coretax è partito il 1° gennaio — e sta creando problemi",
    "Sistem Coretax resmi dimulai pada 1 Januari — dan kini",
    "Sistem Coretax: Mulai 1 Januari, Menghadirkan Masalah",
    "Coretax launched on 1 January and caused chaos",
  ])("rejects the wrong claim: %s", (sample) =>
    expect(wrongHits(sample).length).toBeGreaterThan(0),
  );
  it.each([
    "Coretax has been in use since January 1, 2025 (KMK 456/KMK.03/2024).",
    "Coretax est en service depuis le 1er janvier 2025.",
    "Launched in January 2025, the Coretax Administration System",
    "Il sistema Coretax è partito il 1° gennaio 2025 — e sta creando problemi",
    "Sistem Coretax: Mulai 1 Januari 2025, Menghadirkan Masalah",
    "**Current status (2026):** CoreTax is being rolled out in phases.",
    "**Stato attuale (2026):** CoreTax viene implementato a fasi.",
    "File your 2025 SPT in 2026 through Coretax.",
    "Mulai tahun pajak 2025 (dilaporkan 2026), PT PMA wajib pakai CoreTax.",
    "Integrazione CoreTax annunciata per il 2026",
    "Jurnal.id and Accurate have announced CoreTax integration for 2026.",
    "Example timeline for January 2026 PPh 25: file through CoreTax.",
    "Il 1° gennaio 2026 scade il termine OSS, Coretax non c'entra.",
    "KBLI 2025 transition window, deadline 1 January 2026 for OSS.",
  ])("spares: %s", (sample) => expect(wrongHits(sample).length).toBe(0));
  it.each(
    articles.flatMap(([category, slug, locales, mins]) =>
      locales.map((locale) => [category, slug, locale, mins[locale]] as const),
    ),
  )(
    "%s/%s%s names the 2025 start and never a 2026 one",
    (category, slug, locale, min) => {
      const raw = fs.readFileSync(
        path.join(root, category, slug + locale + ".mdx"),
        "utf8",
      );
      expect(wrongHits(raw)).toEqual([]);
      expect(rightHits(raw)).toBeGreaterThanOrEqual(min);
    },
  );
});
