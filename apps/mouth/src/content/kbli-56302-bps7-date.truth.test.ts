import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articles = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const TITLE_BAR =
  /(?:\b(?:[Bb]ars?|Бар|бар)\s*\(56302\)|56302\s*\((?:[Bb]ar|Бар|бар)(?:\/lounge|\/лаунж)?\)|\(56301\/56302\)|56302\s+(?:bar\/lounge|бар\/лаунж)|\*\*56302\*\*\s*\|\s*Kegiatan Tempat Minum|(?:Bar|Бар) \/ [^|\n]+\|\s*56302\s*\||\*\*(?:Bar|Бар) \/ [^*]+\*\*\s*\|\s*56302|56302\s*\|\s*(?:Bars and nightclubs|Bar dan klub malam|Bar e discoteche|Bars et boîtes de nuit|Бары и ночные клубы)|\*\*56302\s?:?\*\*\s*(?:Bars\/nightclubs|Bar\/klub malam|Bar\/nightclub|Les bars\/boîtes|Бары\/ночные)|bars?\/(?:nightclubs?|klub malam)\s+(?:use|menggunakan)\s+56302|bar\/nightclub il 56302|(?:Bar\/lounge code|Kode bar\/lounge|Il codice bar\/lounge|Le code bar\/lounge|Код бара\/лаунжа) \(56302\))/u;
const RISK_LOW =
  /(?:\*\*56302\*\*[^\n]*\|\s*Rendah \((?:Low|Basso)\)|\|[^|\n]*\|\s*56302\s*\|\s*(?:Low|Rendah|Basso|Faible|Низкий)\s*\||56302[^\n]*\*\*Rendah \((?:Low|Basso|Faible)\)\*\*|(?:Codes?|Kode|Codici|Коды)\s*:\s*56290, 56302|\(56290, 56302, 56303)/u;
const CAP_CLAIMED =
  /(?:56302[^\n]*(?:allows 100% foreign|memperbolehkan kepemilikan asing 100%|consente il 100%|autorise 100 %|допускает 100%)|\*\*56302\*\*[^\n]*67%|56101 – 56302|56302 — [^\n]*(?:National: open|Nasional: terbuka|Nazionale: aperto)|56302 \((?:Nightclub|Kelab Malam|Discoteca)\)\*\*, (?:also open|juga terbuka|anch'esso aperto)|(?:PMA Access|Akses PMA|Accesso PMA|Accès PMA|Доступ для PMA)\s?: (?:Open|Terbuka|Aperto|Ouvert|Открыт) \((?:large enterprise|usaha besar|grande impresa|grande entreprise|крупное предприятие)\) — (?:HIGH RISK|RISIKO TINGGI|ALTO RISCHIO|RISQUE ÉLEVÉ|ВЫСОКИЙ РИСК)|^\|\s*56302\s*\|[^|\n]*\|\s*✅)/u;
const FEBRUARY_2025 =
  /KBLI 2025[^\n]{0,40}(?:February 2025|Februari 2025|febbraio 2025|février 2025|феврале 2025)/u;
const GARBLED_EFFECTIVE_DATE =
  /(?:in force|en vigueur|entrée en vigueur|вступает в силу|вступивш\w+ в силу|efektif|in vigore e)\s+(?:the (?:now-)?closed|la fenêtre|закрыт|jendela|la finestra)/u;
// HOLDER DECISION: these direct 18 December in-force claims remain valid.
const DIRECT_DAY_18 =
  /(?:effective|in force|berlaku|efektif|efficac\w+|vigore|vigueur|вступ[\p{L}]*|действует)[^\n.]{0,40}\b(?:December 18, 2025|18 (?:December|Desember|dicembre|décembre|декабря) 2025)|^\|\s*\*\*(?:December 18, 2025|18 Desember 2025|18 dicembre 2025|18 décembre 2025|18 декабря 2025 года)\*\*/u;
const isHolderApprovedDirectDate = (line: string) =>
  DIRECT_DAY_18.test(line) &&
  /BPS|KBLI 2025|OSS/u.test(line) &&
  !/PP 28\/2025|Permenkum/u.test(line);

const detectors = {
  "q8.titleBar": TITLE_BAR,
  "q8.riskLow": RISK_LOW,
  "q8.capClaimed": CAP_CLAIMED,
  "q39.feb": FEBRUARY_2025,
  "q39.garbled": GARBLED_EFFECTIVE_DATE,
} as const;

const walkMdx = (dir: string): string[] =>
  fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((entry) => {
      const absolute = path.join(dir, entry.name);
      return entry.isDirectory()
        ? walkMdx(absolute)
        : entry.isFile() && entry.name.endsWith(".mdx")
          ? [absolute]
          : [];
    })
    .sort();

const violations = () =>
  walkMdx(articles).flatMap((file) =>
    fs
      .readFileSync(file, "utf8")
      .split("\n")
      .flatMap((line, index) =>
        Object.entries(detectors).flatMap(([rule, detector]) =>
          detector.test(line)
            ? [
                `${path.relative(articles, file)}:${index + 1} [${rule}] ${line}`,
              ]
            : [],
        ),
      ),
  );

describe("KBLI 56302 and BPS 7/2025 detectors", () => {
  const cases = [
    {
      rule: "q8.titleBar",
      detector: TITLE_BAR,
      guilty: [
        "56302 (Bar)",
        "Bar (56302) dan klub malam",
        "I bar (56302) e i nightclub",
        "Le code bar/lounge (56302)",
        "56302 (Бар)",
      ],
      innocent: [
        "Bars (56301) and nightclubs (56302)",
        "56302 (klub malam)",
        "56302 (nightclub)",
        "56302 (boîte de nuit)",
        "56302 (ночной клуб)",
      ],
    },
    {
      rule: "q8.riskLow",
      detector: RISK_LOW,
      guilty: [
        "| Bar / Nightclub | 56302 | Low | NIB only |",
        "Kode: 56290, 56302",
        "| Nightclub | 56302 | Basso | Solo NIB |",
        "| Boîte de nuit | 56302 | Faible | NIB uniquement |",
        "| Ночной клуб | 56302 | Низкий | Только NIB |",
      ],
      innocent: [
        "| Nightclub | 56302 | Medium-High | NIB + Sertifikat Standar |",
        "| Klub Malam | 56302 | Menengah Tinggi | NIB + Sertifikat Standar |",
        "| Nightclub | 56302 | Menengah Tinggi | NIB + Sertifikat Standar |",
        "| Boîte de nuit | 56302 | Menengah Tinggi | NIB + Sertifikat Standar |",
        "| Ночной клуб | 56302 | Menengah Tinggi | NIB + Sertifikat Standar |",
      ],
    },
    {
      rule: "q8.capClaimed",
      detector: CAP_CLAIMED,
      guilty: [
        "56302 allows 100% foreign ownership",
        "56302 memperbolehkan kepemilikan asing 100%",
        "56302 consente il 100% di proprietà straniera",
        "56302 autorise 100 % de propriété étrangère",
        "56302 допускает 100% иностранное владение",
      ],
      innocent: [
        "56302 foreign-ownership ceiling is not verified: check OSS",
        "56302 batas kepemilikan asing belum diverifikasi: periksa di OSS",
        "56302 tetto di proprietà straniera non verificato: controllare su OSS",
        "56302 plafond de propriété étrangère non vérifié : à contrôler sur OSS",
        "56302 предел иностранного владения не проверен: сверьтесь с OSS",
      ],
    },
    {
      rule: "q39.feb",
      detector: FEBRUARY_2025,
      guilty: [
        "KBLI 2025, effective February 2025",
        "KBLI 2025 berlaku efektif pada Februari 2025",
        "KBLI 2025 in vigore da febbraio 2025",
        "KBLI 2025 entré en vigueur en février 2025",
        "KBLI 2025, вступающий в силу в феврале 2025 года",
      ],
      innocent: [
        "KBLI 2025, effective December 2025 (17-18 December)",
        "KBLI 2025 berlaku efektif Desember 2025 (17-18 Desember)",
        "KBLI 2025 in vigore da dicembre 2025 (17-18 dicembre)",
        "KBLI 2025 en vigueur depuis décembre 2025 (17-18 décembre)",
        "KBLI 2025 действует с декабря 2025 года (17-18 декабря)",
      ],
    },
    {
      rule: "q39.garbled",
      detector: GARBLED_EFFECTIVE_DATE,
      guilty: [
        "in force the now-closed June 2026 transition window",
        "efektif jendela transisi Juni 2026 yang sudah ditutup",
        "in vigore e la finestra di transizione di giugno 2026 è ormai chiusa",
        "en vigueur la fenêtre de transition de juin 2026 désormais fermée",
        "вступает в силу закрытое переходное окно июня 2026 года",
      ],
      innocent: [
        "in force since December 18, 2025",
        "berlaku efektif sejak 18 Desember 2025",
        "in vigore dal 18 dicembre 2025",
        "en vigueur depuis le 18 décembre 2025",
        "вступившим в силу 18 декабря 2025 года",
      ],
    },
  ] as const;

  it.each(cases)(
    "flags guilty $rule examples in all five languages",
    (testCase) => {
      for (const sample of testCase.guilty) {
        expect(testCase.detector.test(sample), sample).toBe(true);
      }
    },
  );

  it.each(cases)(
    "spares innocent $rule examples in all five languages",
    (testCase) => {
      for (const sample of testCase.innocent) {
        expect(testCase.detector.test(sample), sample).toBe(false);
      }
    },
  );
});

describe("KBLI 56302 and BPS 7/2025 article truth", () => {
  it("has no guilty claim in any article locale", () => {
    expect(violations()).toEqual([]);
  });

  it("keeps the corrected date and risk positive controls", () => {
    const brand = fs.readFileSync(
      path.join(articles, "business/kbli-2025-brand-positioning-strategy.mdx"),
      "utf8",
    );
    const foodAndBeverage = fs.readFileSync(
      path.join(articles, "business/kbli-2025-food-beverage-fnb.mdx"),
      "utf8",
    );

    expect(brand).toContain("December 2025 (17-18 December)");
    expect(
      foodAndBeverage.split("\n").find((line) => line.includes("**56302**")),
    ).toContain("Menengah Tinggi");
  });

  it.each([
    "KBLI 2025 (BPS Reg. 7/2025, effective December 18, 2025)",
    "KBLI 2025 berlaku efektif sejak 18 Desember 2025",
    "KBLI 2025 in vigore dal 18 dicembre 2025",
    "KBLI 2025 en vigueur depuis le 18 décembre 2025",
    "KBLI 2025 вступившим в силу 18 декабря 2025 года",
  ])("recognizes the holder-approved direct date: %s", (sample) => {
    expect(isHolderApprovedDirectDate(sample)).toBe(true);
  });

  it.each([
    "PP 28/2025 came into effect on December 18, 2025",
    "Permenkum 49/2025, in force since 17 December 2025",
    "Six months from 18 December 2025 is June 2026",
    "When BPS released Regulation No. 7 of 2025 on December 18, 2025",
    "Peraturan BPS 7/2025 diundangkan pada 18 Desember 2025",
  ])("does not confuse a different date claim: %s", (sample) => {
    expect(isHolderApprovedDirectDate(sample)).toBe(false);
  });

  it("preserves all 31 holder-approved direct-date lines", () => {
    const directDates = walkMdx(articles).flatMap((file) =>
      fs
        .readFileSync(file, "utf8")
        .split("\n")
        .filter(isHolderApprovedDirectDate),
    );

    expect(directDates).toHaveLength(31);
  });
});
