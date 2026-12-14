import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Russian twins wrote the country name in Latin script ("в Indonesia",
// "из Indonesia") because the translator prompt kept it untranslated. Russian
// prose writes «Индонезия», declined. Institution, brand and language names
// that contain "Indonesia" (Bank Indonesia, Bahasa Indonesia, All Indonesia,
// Indonesia Stock Exchange, ...) and English lines stay as written.
const root = path.join(process.cwd(), "src/content/articles");
const categories = ["immigration", "digital-nomad", "business", "bali_news", "business_regulations", "emerging_trends", "lifestyle", "property", "tax-legal", "tech"];
const russianLatin = new RegExp(
  [
    "(?<!\\p{L})(?:в|во|из|по|до|для|об|о|к|с|со|на|и|между|покинуть|посетить|посещения|въезда|въезд|прибытия)\\s+Indonesia(?!\\p{L})(?!\\s+[A-Z][a-z])",
    "(?<![A-Za-z]\\s)(?<!\\p{L})Indonesia\\s+[а-яё]",
    // a Russian word right before the name: "граждан Indonesia"
    "[а-яё]\\s+Indonesia(?!\\p{L})(?!\\s+[A-Z][a-z])",
  ].join("|"),
  "u",
);
// A wrong case after a fixed governor: "покинуть Индонезии", "по Индонезию",
// "в Индонезия". Each of these is ungrammatical in any sentence.
const wrongCase = new RegExp(
  "(?<!\\p{L})(?:покинуть|покидать|покинули|покидают|покинет|покидаете|покиньте|посетить|посетили|посещать)\\s+Индонезии(?!\\p{L})|(?<!\\p{L})по\\s+(?:всей\\s+)?Индонезию(?!\\p{L})|(?<!\\p{L})(?:в|во|из|для|до|после|без|о|об|при|с|со|по|к|на)\\s+Индонезия(?!\\p{L})|[A-Z][a-z]+,\\s+Индонезии(?!\\p{L})",
  "u",
);
const body = (raw: string) => raw.replace(/^---\s*\n[\s\S]*?\n---\s*\n/, "");
const files = categories.flatMap((c) =>
  fs
    .readdirSync(path.join(root, c))
    .filter((f) => f.endsWith(".ru.mdx"))
    .map((f) => path.join(c, f)),
);

describe("Russian twins write the country as Индонезия", () => {
  it.each([
    "Жизнь в Indonesia",
    "выезд из Indonesia",
    "покинуть Indonesia до",
    "Indonesia не имеет соглашения",
    "между Австралией и Indonesia.",
    "как для граждан Indonesia, хотя",
  ])("flags Latin country name in Russian: %s", (s) =>
    expect(russianLatin.test(s)).toBe(true),
  );
  it.each([
    "в Индонезии",
    "въезд в Индонезию",
    "через All Indonesia и информация",
    "на Bahasa Indonesia",
    "Directorate General of Immigration Indonesia имеет планы",
    "Indonesia Stock Exchange (Bursa Efek Indonesia / IDX), соответствуют",
    "living in Indonesia",
    "через Into The Light Indonesia",
    "клиника Bank Indonesia",
  ])("spares: %s", (s) => expect(russianLatin.test(s)).toBe(false));

  it.each([
    "покинуть Индонезии в течение 7 дней",
    "во время путешествия по Индонезию",
    "въезд в Индонезия",
    "в Jakarta, Индонезии",
  ])("flags a wrong case: %s", (s) => expect(wrongCase.test(s)).toBe(true));
  it.each([
    "покинуть Индонезию",
    "по всей Индонезии",
    "на Bali, Индонезия",
    "правительство Республики Индонезия",
    "посетить Индонезию",
    "в Jakarta, Индонезия",
  ])("spares a right case: %s", (s) => expect(wrongCase.test(s)).toBe(false));

  it("covers the batch", () => expect(files.length).toBeGreaterThan(100));
  it.each(files)("%s has no Latin country name and no wrong case in Russian prose", (f) => {
    const text = body(fs.readFileSync(path.join(root, f), "utf8"));
    const hits = text
      .split("\n")
      .filter((l) => russianLatin.test(l) || wrongCase.test(l));
    expect(hits).toEqual([]);
  });
});
