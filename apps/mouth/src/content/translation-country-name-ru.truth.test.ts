import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Russian twins wrote the country name in Latin script ("в Indonesia",
// "из Indonesia") because the translator prompt kept it untranslated. Russian
// prose writes «Индонезия», declined. Institution, brand and language names
// that contain "Indonesia" (Bank Indonesia, Bahasa Indonesia, All Indonesia,
// Indonesia Stock Exchange, ...) and English lines stay as written.
const root = path.join(process.cwd(), "src/content/articles");
const categories = ["immigration", "digital-nomad"];
const russianLatin = new RegExp(
  [
    "(?<!\\p{L})(?:в|во|из|по|до|для|об|о|к|с|со|на|и|между|покинуть|посетить|посещения|въезда|въезд|прибытия)\\s+Indonesia(?!\\p{L})(?!\\s+[A-Z][a-z])",
    "(?<![A-Za-z]\\s)(?<!\\p{L})Indonesia\\s+[а-яё]",
  ].join("|"),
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
  ])("spares: %s", (s) => expect(russianLatin.test(s)).toBe(false));

  it("covers the batch", () => expect(files.length).toBeGreaterThan(100));
  it.each(files)("%s has no Latin country name in Russian prose", (f) => {
    const text = body(fs.readFileSync(path.join(root, f), "utf8"));
    const hits = text.split("\n").filter((l) => russianLatin.test(l));
    expect(hits).toEqual([]);
  });
});
