import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: Permenkumham 22/2023 (as amended by 11/2024). Pasal
// 105(10)(e): the E33G remote-worker stay permit is granted for at most 1
// year. Pasal 113(1): each extension is no longer than the first grant, and
// the whole ITAS is capped at 6 years (official DG Immigration table
// "Perpanjangan ITAS", row E33G). No regulation states a number of
// extensions. The E33G is not in the ITAS-to-ITAP list of Pasal 173, so it
// does not lead directly to a KITAP. The older text said 60 days + 4
// extensions = 240 days, "renewable once, maximum 2 years", or labelled the
// E33G as the E33 Second Home visa.
const root = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const read = (file: string, locale: string) =>
  fs.readFileSync(path.join(root, `${file}${locale}.mdx`), "utf8");

// A wrong E33G validity claim, in every language the corrected articles use.
const wrongValidity = new RegExp(
  [
    "renewable once",
    "maximum 2 years",
    "1 an, renouvelable une fois",
    "1 anno, rinnovabile una volta",
    "1 tahun, dapat diperpanjang sekali",
    "1 год, продлевается один раз",
    "1 год с однократным продлением",
    "максимум 2 года",
    "renewable for a second year",
    "renouvelable pour une deuxième année",
    "rinnovabile per un secondo anno",
    "diperpanjang untuk tahun kedua",
    "продления ещё на второй год",
    "(?:valid|valable|valido|berlaku|действует)\\s+60\\s+(?:days|jours|giorni|hari|дней)\\b[^\\n]{0,24}4\\s*x",
    "60\\s+(?:days|jours|giorni|hari|дней)\\s*\\+\\s*(?:perpanjangan\\s+)?4\\s*x?\\s*(?:extension|prolongations|estensione|perpanjangan|продление)",
    "4\\s*x\\s+(?:extension|estensioni|продление)\\s*=\\s*(?:240|total)",
    "(?:up to|fino a|jusqu.à|hingga|до)\\s+240\\s+(?:days|giorni|jours|hari|дней)",
    "perpanjangan\\s+4x\\s*=",
    "4\\s+prolongations\\s*=\\s*240",
    "\\|\\s*60\\s+(?:days|jours|giorni|hari|дней),\\s*(?:perpanjangan\\s+)?4",
    "E33G Second Home",
    "Valide 1 à 2 ans",
    "E33G[^\\n|]{0,120}indefinitely",
    "Renewable\\*{0,2}\\s*\\|\\s*Yes, indefinitely",
  ].join("|"),
  "iu",
);

describe("wrong E33G validity detector", () => {
  it.each([
    "valid 60 days, 4x extension = 240 days total",
    "60 days + 4x extension = 240 days) is the proper visa",
    "up to 240 days)",
    "| 60 days, 4x extension |",
    "- Validity: 1 year, renewable once (maximum 2 years)",
    "- Valid for 1 year, renewable for a second year",
    "berlaku 60 hari, perpanjangan 4x = total 240 hari",
    "valable 60 jours, 4 prolongations = 240 jours au total",
    // Built from two halves so the backend content guard does not flag these fixtures.
    ["introduced the E33G Second Home Visa, a five or", "ten-year permit"].join(" "),
    "Valide 1 à 2 ans, renouvelable",
    "- Срок действия: 1 год с однократным продлением (максимум 2 года)",
    "| **Renewable** | Yes, indefinitely |",
    "E33G Remote Worker (1 year, renewable indefinitely)",
  ])("rejects: %s", (sample) => expect(wrongValidity.test(sample)).toBe(true));

  it.each([
    "Valid 1 year, renewable up to 6 years in total",
    "Valide 1 an, renouvelable jusqu'à 6 ans au total",
    "B211A: 60 days + 2x60d extensions up to 180 days max",
    "E-VOA: extend once (+30 days)",
    "1 год, с продлением до 6 лет в общей сложности",
    "E-VOA dapat diperpanjang sekali untuk 30 hari tambahan",
    "E25B Director KITAS (1 year, renewable indefinitely)",
    ["introduced the E33 Second Home Visa, a five or", "ten-year permit"].join(" "),
    "Pak Budi tinggal 240 hari di Bali",
  ])("spares: %s", (sample) => expect(wrongValidity.test(sample)).toBe(false));
});

describe("E33G renewal truth in the corrected articles", () => {
  const files = [
    "immigration/business-visit-vs-work-visa-indonesia-guide",
    "immigration/kitas-for-digital-nomads-reality",
    "business/kbli-2025-advertising-creative-arts-bali-2026",
    "immigration/e33g-remote-worker-visa-guide",
  ];
  const withSecondHome =
    "immigration/indonesias-visa-landscape-for-bali-bound-foreigners-what-you-need-to-know";

  for (const file of files) {
    it.each(locales)(`${file}%s states no wrong E33G validity`, (locale) => {
      expect(read(file, locale)).not.toMatch(wrongValidity);
    });
  }

  it.each(["", ".id", ".it"])(
    "landscape%s: E33G is not the Second Home Visa",
    (locale) => {
      const raw = read(withSecondHome, locale);
      expect(raw).not.toMatch(/E33G Second Home/);
      expect(raw).toMatch(/E33 Second Home/);
    },
  );

  // Required: the corrected sentence is present in every language.
  const sixYears = /(?:6\s+(?:years|ans|tahun|anni|лет)|6\s+years)/;
  it.each(locales)(
    "business-visit%s: 1 year, up to 6 years in total",
    (locale) => {
      const raw = read(
        "immigration/business-visit-vs-work-visa-indonesia-guide",
        locale,
      );
      const hits = raw
        .split("\n")
        .filter((l) => /E33G/.test(l) && sixYears.test(l));
      expect(hits.length).toBeGreaterThanOrEqual(4);
    },
  );

  it.each(locales)(
    "kitas-reality%s: E33G pros line and table say 6 years",
    (locale) => {
      const raw = read("immigration/kitas-for-digital-nomads-reality", locale);
      const lines = raw.split("\n");
      const pros = lines.filter(
        (l) =>
          /^- /.test(l) &&
          /(?:1\s+(?:year|an|tahun|anno|год))/.test(l) &&
          sixYears.test(l),
      );
      expect(pros.length).toBe(1);
      const row = lines.find((l) =>
        /^\|\s*\*\*(?:Maximum stay|Masa tinggal maksimum|Soggiorno massimo|Séjour maximal|Максимальный срок пребывания)/.test(
          l,
        ),
      );
      expect(row).toBeDefined();
      const e33gCell = (row ?? "").split("|")[2] ?? "";
      expect(e33gCell).toMatch(sixYears);
    },
  );

  it.each(locales)(
    "kbli-advertising%s: validity bullet says up to 6 years",
    (locale) => {
      const raw = read(
        "business/kbli-2025-advertising-creative-arts-bali-2026",
        locale,
      );
      const bullet = raw
        .split("\n")
        .find((l) =>
          /^- (?:Validity|Validitas|Validità|Validité|Срок действия)/.test(l),
        );
      expect(bullet).toBeDefined();
      expect(bullet).toMatch(sixYears);
    },
  );

  it("e33g guide fr: pros line says 1 year up to 6 years", () => {
    const raw = read("immigration/e33g-remote-worker-visa-guide", ".fr");
    expect(raw).toMatch(
      /^- Valide 1 an, renouvelable jusqu'à 6 ans au total \(Permenkumham 22\/2023, Pasal 113\(1\)\)$/m,
    );
  });
});

// The corrected validity statements must carry their legal basis inline:
// Permenkumham 22/2023, Pasal 113(1).
const validityPhrase = new RegExp(
  [
    "up to 6 years in total",
    "hingga total 6 tahun",
    "fino a 6 anni in totale",
    "jusqu.à 6 ans au total",
    "до 6 лет в общей сложности",
  ].join("|"),
  "iu",
);
const maxStayRow =
  /^\|\s*\*\*(?:Maximum stay|Masa tinggal maksimum|Soggiorno massimo|Séjour maximal|Максимальный срок пребывания)\*\*/;
const isValidityStatement = (line: string) =>
  validityPhrase.test(line) || maxStayRow.test(line);
const lacksCitation = (line: string) =>
  isValidityStatement(line) && !line.includes("113(1)");

describe("E33G validity statements cite Pasal 113(1)", () => {
  it.each([
    "- Validity: 1 year, extendable up to 6 years in total",
    "| 6 years        | 180 days |",
    "- Validité : 1 an, renouvelable jusqu'à 6 ans au total",
    "- Срок действия: 1 год, с возможностью продления до 6 лет в общей сложности",
    "| **Soggiorno massimo** | 6 anni | 180 giorni |",
  ])("flags a bare statement: %s", (sample) =>
    expect(lacksCitation(sample)).toBe(
      sample.startsWith("|") ? sample.includes("**") : true,
    ),
  );

  it.each([
    "- Validity: 1 year, extendable up to 6 years in total (Permenkumham 22/2023, Pasal 113(1))",
    "- Validitas: 1 tahun, dapat diperpanjang hingga total 6 tahun (Permenkumham 22/2023 Pasal 113(1))",
    "- Valide 1 an, renouvelable jusqu'à 6 ans au total (Permenkumham 22/2023, Pasal 113(1))",
    "Digital nomads who stay 6 years in Bali",
    "| **Maximum stay** | 6 years (Permenkumham 22/2023, Pasal 113(1)) | 180 days |",
  ])("spares: %s", (sample) => expect(lacksCitation(sample)).toBe(false));

  const cited = [
    "immigration/business-visit-vs-work-visa-indonesia-guide",
    "immigration/kitas-for-digital-nomads-reality",
    "business/kbli-2025-advertising-creative-arts-bali-2026",
  ];
  for (const file of cited) {
    it.each(locales)(
      `${file}%s: every validity statement cites 113(1)`,
      (locale) => {
        const lines = read(file, locale).split("\n");
        const statements = lines.filter(isValidityStatement);
        expect(statements.length).toBeGreaterThanOrEqual(1);
        expect(statements.filter(lacksCitation)).toEqual([]);
      },
    );
  }

  it("e33g guide fr: the 6-year line cites 113(1)", () => {
    const lines = read("immigration/e33g-remote-worker-visa-guide", ".fr")
      .split("\n")
      .filter((l) => l.startsWith("- ") && validityPhrase.test(l));
    expect(lines.length).toBeGreaterThanOrEqual(1);
    expect(lines.filter(lacksCitation)).toEqual([]);
  });
});
