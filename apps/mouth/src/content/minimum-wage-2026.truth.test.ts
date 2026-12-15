import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesDir = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const unit = "(?:M\\b|juta|million|milion|млн|миллион)";
const join = "(?:[-–—]|to|and|through|sampai|hingga|dan|a|e|à|et|до|и)";
const re = (source: string) => new RegExp(source, "iu");

const minimumWage =
  /\bUM(?:P|K|R|SP|SK)\b|minimum (?:wage|salary|pay)\b|(?:upah|gaji) minimum|(?:salari[oa]|stipendi[oa]) minim|salaires? minimum|минимальн\p{L}* (?:заработн\p{L}* плат|зарплат|оклад)/iu;
// UMK also means "Usaha Mikro dan Kecil": a micro-enterprise line is no wage line.
const microEnterprise = /micro|mikro|микро/iu;
const baliAmount = re("(?<![\\d.,])2[.,]9\\s*" + unit);
const baliTableAmount = re(
  "^\\s*\\|\\s*Bali\\b[^|]*\\|[^|]*\\b(?:IDR|Rp)\\s*2[.,]9\\s*" + unit,
);
const denpasarBadungRange = re(
  "(?<![\\d.,])3[.,]2\\s*" +
    unit +
    "?\\s*" +
    join +
    "\\s*(?:(?:IDR|Rp)\\s*)?3[.,]5(?![\\d%])",
);
const nationalRange = re(
  "(?<![\\d.,])2\\s*" +
    unit +
    "?\\s*" +
    join +
    "\\s*(?:(?:IDR|Rp)\\s*)?5\\s*" +
    unit,
);
const provincialUmk =
  /(?:provincial|provinsi|provinciale|провинциальн\p{L}*)\s*(?:minimum(?: wage)?|минимум)?\s*\(UMK\)/iu;

const isWageLine = (line: string) =>
  minimumWage.test(line) && !microEnterprise.test(line);

const staleNumericClaim = (line: string) =>
  baliTableAmount.test(line) ||
  (isWageLine(line) &&
    [baliAmount, denpasarBadungRange, nationalRange, provincialUmk].some(
      (pattern) => pattern.test(line),
    ));

const staleWrittenNumberClaim = (line: string) => {
  if (!isWageLine(line)) return false;
  return [
    /(?:two point nine million|dua koma sembilan juta|due virgola nove milioni|deux virgule neuf millions|два (?:целых|запятая) девять миллион\p{L}*)/iu,
    /(?:three point two[^\n]{0,30}three point five million|tiga koma dua[^\n]{0,30}tiga koma lima juta|tre virgola due[^\n]{0,30}tre virgola cinque milioni|trois virgule deux[^\n]{0,30}trois virgule cinq millions|три (?:целых|запятая) две[^\n]{0,30}три (?:целых|запятая) пять миллион\p{L}*)/iu,
    /(?:two (?:to|through) five million|dua (?:sampai|hingga) lima juta|da due a cinque milioni|deux à cinq millions|от двух до пяти миллион\p{L}*)/iu,
  ].some((pattern) => pattern.test(line));
};

const staleMinimumWageClaim = (line: string) =>
  staleNumericClaim(line) || staleWrittenNumberClaim(line);

const numberedHits = (file: string) =>
  fs
    .readFileSync(file, "utf8")
    .split("\n")
    .flatMap((line, index) =>
      staleMinimumWageClaim(line)
        ? [`${path.relative(articlesDir, file)}:${index + 1}: ${line}`]
        : [],
    );

const allArticleFiles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const entryPath = path.join(dir, entry.name);
    if (entry.isDirectory()) return allArticleFiles(entryPath);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [entryPath] : [];
  });

const localeCases = [
  {
    suffix: "",
    language: "en",
    ump: "3,207,459",
    badung: "3,791,002.57",
    denpasar: "3,499,878.78",
    gianyar: "3,316,798.48",
    tabanan: "3,287,678.87",
  },
  {
    suffix: ".id",
    language: "id",
    ump: "3.207.459",
    badung: "3.791.002,57",
    denpasar: "3.499.878,78",
    gianyar: "3.316.798,48",
    tabanan: "3.287.678,87",
  },
  {
    suffix: ".it",
    language: "it",
    ump: "3.207.459",
    badung: "3.791.002,57",
    denpasar: "3.499.878,78",
    gianyar: "3.316.798,48",
    tabanan: "3.287.678,87",
  },
  {
    suffix: ".fr",
    language: "fr",
    ump: "3 207 459",
    badung: "3 791 002,57",
    denpasar: "3 499 878,78",
    gianyar: "3 316 798,48",
    tabanan: "3 287 678,87",
  },
  {
    suffix: ".ru",
    language: "ru",
    ump: "3 207 459",
    badung: "3 791 002,57",
    denpasar: "3 499 878,78",
    gianyar: "3 316 798,48",
    tabanan: "3 287 678,87",
  },
] as const;

const targetFile = (slug: string, suffix: string) =>
  path.join(articlesDir, "business", `${slug}${suffix}.mdx`);
const collapsed = (raw: string) => raw.replace(/\s+/g, " ");

describe("minimum-wage stale-claim detector", () => {
  it.each([
    ["en", "The minimum wage in Bali is around IDR 2.9 million per month"],
    ["id", "UMP Bali sekitar Rp2,9 juta per bulan"],
    ["it", "Salario minimo tra tre virgola due e tre virgola cinque milioni"],
    ["fr", "Salaire minimum provincial (UMK) : deux à cinq millions IDR"],
    ["ru", "Минимальная зарплата на Бали около 2,9 млн IDR"],
  ])("rejects the %s culprit: %s", (_language, sample) => {
    expect(staleMinimumWageClaim(sample)).toBe(true);
  });

  it.each([
    ["en", "Villa cleaning in Badung: IDR 2-5M per month"],
    ["id", "Biaya notaris di Denpasar Rp2-5 juta"],
    ["it", "Affitto minimo a Badung: 2-5 milioni al mese"],
    ["fr", "Soins dentaires : 2-5M IDR"],
    ["ru", "UMP Бали на 2026 год: 3 207 459 IDR в месяц"],
  ])("spares the %s innocent: %s", (_language, sample) => {
    expect(staleMinimumWageClaim(sample)).toBe(false);
  });
});

describe("the 2026 Bali wage corrections stay present in every locale", () => {
  it.each(localeCases)(
    "labor-law-guide$language has the sourced Bali row and explanation",
    ({ suffix, ump, badung, denpasar, gianyar, tabanan }) => {
      const file = targetFile("labor-law-guide", suffix);
      const raw = fs.readFileSync(file, "utf8");
      expect(numberedHits(file)).toEqual([]);
      expect(raw).toMatch(/^\|[^|]+\|\s*UMP 2026\s*\|$/mu);
      expect(raw).toMatch(
        new RegExp(
          `^\\|\\s*Bali \\(UMP\\)[^\\n]*${ump.replaceAll(".", "\\.")}[^\\n]*\\|$`,
          "mu",
        ),
      );
      expect(raw).not.toMatch(
        /^\|\s*(?:DKI Jakarta|Surabaya|Bandung|Semarang)\s*\|/mu,
      );
      expect(raw).toContain("1011/03-M/HK/2025");
      expect(raw).toContain("1021/03-M/HK/2025");
      expect(raw).toContain(badung);
      expect(raw).toContain(denpasar);
      expect(raw).toContain(gianyar);
      expect(raw).toContain(tabanan);
      expect(raw).not.toMatch(/\bUMR\b/u);
    },
  );

  it.each(localeCases)(
    "hiring-indonesian-employees$language has only the sourced FAQ values",
    ({ suffix }) => {
      const file = targetFile("hiring-indonesian-employees", suffix);
      const raw = fs.readFileSync(file, "utf8");
      const prose = collapsed(raw);
      const [ump, badung, denpasar, gianyar, tabanan] =
        suffix === ".it"
          ? [
              "3.207.459",
              "3.791.002,57",
              "3.499.878,78",
              "3.316.798,48",
              "3.287.678,87",
            ]
          : [
              "3,207,459",
              "3,791,002.57",
              "3,499,878.78",
              "3,316,798.48",
              "3,287,678.87",
            ];
      expect(numberedHits(file)).toEqual([]);
      expect(prose).toContain(ump);
      expect(prose).toContain(badung);
      expect(prose).toContain(denpasar);
      expect(prose).toContain(gianyar);
      expect(prose).toContain(tabanan);
      expect(prose).not.toMatch(/\bUMR\b/u);
      expect(prose).toContain("1011/03-M/HK/2025");
      expect(prose).toContain("1021/03-M/HK/2025");
      expect(prose).not.toContain(
        "Employers must pay at least UMK for full-time employees.",
      );
      expect(prose).not.toContain(
        "devono pagare almeno l'UMK per i dipendenti a tempo pieno.",
      );
    },
  );

  it.each(localeCases)(
    "manufacturing-business-guide$language uses UMP for the provincial wage",
    ({ suffix, ump }) => {
      const file = targetFile("manufacturing-business-guide", suffix);
      const raw = fs.readFileSync(file, "utf8");
      expect(numberedHits(file)).toEqual([]);
      expect(raw).toContain(ump);
      expect(raw).toMatch(
        /(?:UMP[^\n|]{0,20}(?:provinc|provinsi|провинц)|(?:provinc|provinsi|провинц)[^\n|]{0,20}UMP)/iu,
      );
      expect(raw).toMatch(
        /(?:UMK[^\n|]{0,30}(?:regency|city|kabupaten|kota|città|ville|округ|город)|(?:regency|city|kabupaten|kota|città|ville|округ|город)[^\n|]{0,30}UMK)/iu,
      );
    },
  );
});

it("finds no stale 2026 minimum-wage claim anywhere in the article corpus", () => {
  const hits = allArticleFiles(articlesDir).flatMap(numberedHits);
  expect(hits).toEqual([]);
});

it.each(["", ".id", ".it", ".fr", ".ru"])(
  "tech-startup-guide%s gives no unsourced minimum wage for Jakarta",
  (locale) => {
    const raw = fs.readFileSync(
      path.join(articlesDir, "business/tech-startup-guide" + locale + ".mdx"),
      "utf8",
    );
    expect(raw).not.toMatch(/Jakarta ~/u);
  },
);
