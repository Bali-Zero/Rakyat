import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources of record (read for FIX-1212 on 2026-12-15):
// - SKTT: UU 24/2013 art. 79A together with UU 23/2006 arts. 20 and 59.
//   Issuing an SKTT carries no government fee; the Bali Zero price list sets
//   the SKTT service at IDR 1,500,000.
// - E33G: Permenkumham 22/2023 arts. 105(10)(e), 113(1) and 114(1).
//   One grant is at most 1 year; extensions require immigration approval,
//   cannot exceed the first grant and have a legal cap of 6 years in total.
const articles =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");

const articleFiles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) return articleFiles(fullPath);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [fullPath] : [];
  });

const sktt = /SKTT|Surat Keterangan Tempat Tinggal/iu;
const oldSkttRange =
  /100[ ,.]?(?:000|K|rb|ribu)?\s*(?:[-–—]|to|and|hingga|sampai|a|e|à|et|до|и)\s*(?:IDR|Rp)?\s*200[ ,.]?(?:000|K|rb|ribu)/iu;
const costLine =
  /^\s*(?:[-*]\s*)?(?:\*\*)?(?:Cost|Biaya|Costo|Coût|Стоимость)(?:\*\*)?\s*:/iu;

const skttViolations = (raw: string) => {
  const lines = raw.split("\n");
  return lines.flatMap((line, index) => {
    const sameLine = sktt.test(line) && oldSkttRange.test(line);
    const skttAbove = lines
      .slice(Math.max(0, index - 7), index)
      .some((candidate) => sktt.test(candidate));
    const blockLine =
      costLine.test(line) && oldSkttRange.test(line) && skttAbove;
    return sameLine || blockLine ? [`${index + 1}: ${line}`] : [];
  });
};

const wrongE33gLabel = new RegExp(
  [
    "(?:Second Home(?: Visa)?|Visa Rumah Kedua|Secondo Visto per la Casa|(?:visa|visto) Second Home)\\s*(?:atau|o|ou|или|/|\\()\\s*(?:visa |visto )?E33G",
    "E33G\\s*[(/]\\s*(?:Second Home|Visa Rumah Kedua)",
    "(?:nomad|nomade|кочевник)[^.\\n(]{0,30}\\((?:Second Home|Visa Rumah Kedua|Visa Seconde Résidence|Виза второго дома)(?: Visa)?\\)|E33G\\s+(?:Second Home|Visa Rumah Kedua)|(?:Second Home|Kediaman Kedua|Rumah Kedua)(?: Visa)?\\s+E33G|(?:officially the|ufficialmente il|secara resmi)\\s+(?:Second Home|Visa Kedua Rumah|Visa Rumah Kedua)",
  ].join("|"),
  "iu",
);
const e33g = /E33G/iu;
const wrongOneYear =
  /maximum of 12 months|maksimum 12 bulan|massimo di 12 mesi|12 mois maximum|максимум 12 месяцев|multi-year issuance|penerbitan multi-tahun|emissione pluriennale|emissione plurienale/iu;
const wrongShortStay =
  /E33G e-visa for short stays|e-visa E33G untuk tinggal singkat|e-visa E33G per soggiorni brevi/iu;
const sixYears = /6\s+(?:years|tahun|anni|ans|лет)(?!\p{L})/iu;
const approval = /approval|persetujuan|approvazione|approbation|одобрени/iu;
const unqualifiedTaxThreshold =
  /more than 183 days(?!\s+within 12 months counted from arrival)|lebih dari 183 hari(?!\s+dalam jangka waktu 12 bulan sejak kedatangan)|più di 183 giorni(?!\s+in 12 mesi contati dall['’]arrivo)|plus de 183 jours(?!\s+sur 12 mois comptés à partir de l['’]arrivée)|более 183 дней(?!\s+в течение 12 месяцев с даты прибытия)/iu;
const approvalTargets = new Set([
  "indonesias-digital-nomad-kitas-the-full-legal-picture-for-2025",
  "bali-digital-nomad-visa-how-to-apply-simify",
]);

const e33gViolations = (file: string, raw: string) => {
  const base = path
    .basename(file)
    .replace(/\.(?:id|it|fr|ru)\.mdx$|\.mdx$/, "");
  return raw.split("\n").flatMap((line, index) => {
    const label = wrongE33gLabel.test(line);
    const validity =
      e33g.test(line) && wrongOneYear.test(line) && !approval.test(line);
    const shortStay = wrongShortStay.test(line);
    const missingApproval =
      approvalTargets.has(base) &&
      e33g.test(line) &&
      sixYears.test(line) &&
      !approval.test(line);
    const missingTaxPeriod =
      base === "bali-digital-nomad-visa-how-to-apply-simify" &&
      unqualifiedTaxThreshold.test(line);
    return label || validity || shortStay || missingApproval || missingTaxPeriod
      ? [`${index + 1}: ${line}`]
      : [];
  });
};

const localeCases = [
  {
    locale: "en",
    suffix: "",
    skttBad: "SKTT registration: IDR 100,000-200,000",
    skttGood:
      "SKTT registration: no government fee; Bali Zero service IDR 1,500,000",
    skttRangeBad: "SKTT costs between IDR 100,000 and 200,000.",
    skttRangeGood: "Bookkeeping costs between IDR 100,000 and 200,000.",
    fee: "no government fee",
    e33gBad: "(officially the Second Home Visa or E33G visa)",
    e33gGood: "(officially the E33G remote worker visa)",
    labelVariantBad: "the E33G Second Home Visa",
    labelVariantGood: "the E33G remote worker visa",
    oneYearBad: "E33G is valid for a maximum of 12 months.",
    oneYearGood:
      "Each E33G grant is valid for a maximum of 12 months; extensions need approval.",
    taxPeriodBad:
      "Staying more than 183 days makes the holder an Indonesian tax resident.",
    taxPeriodGood:
      "Staying more than 183 days within 12 months counted from arrival in Indonesia makes the holder an Indonesian tax resident.",
    validityBad: "E33G is renewable up to 6 years in total.",
    validityGood:
      "E33G extensions are subject to immigration approval, within a legal cap of 6 years in total.",
  },
  {
    locale: "id",
    suffix: ".id",
    skttBad: "Registrasi SKTT: IDR 100,000-200,000",
    skttGood:
      "Registrasi SKTT: tanpa biaya pemerintah; layanan Bali Zero IDR 1,500,000",
    skttRangeBad: "Biaya SKTT Rp100.000 hingga Rp200.000.",
    skttRangeGood: "Biaya pembukuan Rp100.000 hingga Rp200.000.",
    fee: "tanpa biaya pemerintah",
    e33gBad: "(secara resmi Visa Second Home atau visa E33G)",
    e33gGood: "(secara resmi visa E33G untuk pekerja jarak jauh)",
    labelVariantBad: "Visa Kediaman Kedua E33G",
    labelVariantGood: "visa E33G untuk pekerja jarak jauh",
    oneYearBad: "E33G berlaku maksimum 12 bulan.",
    oneYearGood:
      "E33G berlaku maksimum 12 bulan; perpanjangan memerlukan persetujuan.",
    taxPeriodBad:
      "Tinggal lebih dari 183 hari menjadikan pemegang sebagai wajib pajak Indonesia.",
    taxPeriodGood:
      "Tinggal lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan menjadikan pemegang sebagai wajib pajak Indonesia.",
    validityBad: "E33G dapat diperpanjang hingga total 6 tahun.",
    validityGood:
      "Perpanjangan E33G memerlukan persetujuan imigrasi, dengan batas hukum 6 tahun secara keseluruhan.",
  },
  {
    locale: "it",
    suffix: ".it",
    skttBad: "Registrazione SKTT: IDR 100,000-200,000",
    skttGood:
      "Registrazione SKTT: nessuna tassa governativa; servizio Bali Zero IDR 1,500,000",
    skttRangeBad: "Costo SKTT: Rp 100.000 - Rp 200.000.",
    skttRangeGood: "Costo contabilità: Rp 100.000 - Rp 200.000.",
    fee: "nessuna tassa governativa",
    e33gBad: "(ufficialmente il Secondo Visto per la Casa o visto E33G)",
    e33gGood: "(ufficialmente il visto E33G per lavoratori da remoto)",
    labelVariantBad: "Visto Second Home E33G",
    labelVariantGood: "visto E33G per lavoratori da remoto",
    oneYearBad: "E33G ha un massimo di 12 mesi.",
    oneYearGood:
      "E33G ha un massimo di 12 mesi; le proroghe richiedono approvazione.",
    taxPeriodBad:
      "Risiedere più di 183 giorni rende il titolare residente fiscale in Indonesia.",
    taxPeriodGood:
      "Risiedere più di 183 giorni in 12 mesi contati dall’arrivo rende il titolare residente fiscale in Indonesia.",
    validityBad: "E33G è rinnovabile fino a un totale di 6 anni.",
    validityGood:
      "Le proroghe E33G sono soggette ad approvazione dell'immigrazione, entro un limite di legge di 6 anni complessivi.",
  },
  {
    locale: "fr",
    suffix: ".fr",
    skttBad: "Enregistrement SKTT : IDR 100 000-200 000",
    skttGood:
      "Enregistrement SKTT : aucun frais gouvernemental ; service Bali Zero IDR 1 500 000",
    skttRangeBad: "Coût SKTT : entre IDR 100 000 et 200 000.",
    skttRangeGood: "Coût comptable : entre IDR 100 000 et 200 000.",
    fee: "aucun frais gouvernemental",
    e33gBad: "(officiellement le visa Second Home ou E33G)",
    e33gGood: "(officiellement le visa E33G pour travailleurs à distance)",
    labelVariantBad: "Visa Nomade Digital (Visa Seconde Résidence)",
    labelVariantGood: "visa E33G pour travailleurs à distance",
    oneYearBad: "E33G est valable 12 mois maximum.",
    oneYearGood:
      "E33G est valable 12 mois maximum ; les prolongations requièrent une approbation.",
    taxPeriodBad:
      "Résider plus de 183 jours rend le titulaire résident fiscal indonésien.",
    taxPeriodGood:
      "Résider plus de 183 jours sur 12 mois comptés à partir de l’arrivée rend le titulaire résident fiscal indonésien.",
    validityBad: "E33G est renouvelable jusqu'à 6 ans au total.",
    validityGood:
      "Les prolongations E33G sont soumises à l'approbation de l'immigration, dans la limite légale de 6 ans au total.",
  },
  {
    locale: "ru",
    suffix: ".ru",
    skttBad: "Регистрация SKTT: IDR 100,000–200,000",
    skttGood:
      "Регистрация SKTT: государственный сбор не взимается; услуга Bali Zero IDR 1,500,000",
    skttRangeBad: "Стоимость SKTT: от 100 000 до 200 000.",
    skttRangeGood: "Стоимость бухгалтерии: от 100 000 до 200 000.",
    fee: "государственный сбор не взимается",
    e33gBad: "(официально виза Second Home Visa или E33G)",
    e33gGood: "(официально виза E33G для удаленных работников)",
    labelVariantBad: "Виза цифрового кочевника (Виза второго дома)",
    labelVariantGood: "виза E33G для удаленных работников",
    oneYearBad: "E33G действует максимум 12 месяцев.",
    oneYearGood:
      "E33G действует максимум 12 месяцев; продление требует одобрения.",
    taxPeriodBad:
      "Проживание более 183 дней делает владельца налоговым резидентом Индонезии.",
    taxPeriodGood:
      "Проживание более 183 дней в течение 12 месяцев с даты прибытия делает владельца налоговым резидентом Индонезии.",
    validityBad: "E33G продлевается до 6 лет.",
    validityGood:
      "Продление E33G требует одобрения иммиграционной службы, общий предел — 6 лет.",
  },
] as const;

const shortStayCases = [
  {
    locale: "en",
    bad: "The E33G e-visa for short stays is available.",
    good: "The E33G remote worker visa is granted for up to 1 year.",
  },
  {
    locale: "id",
    bad: "Gunakan e-visa E33G untuk tinggal singkat.",
    good: "Visa E33G untuk pekerja jarak jauh diberikan paling lama 1 tahun.",
  },
  {
    locale: "it",
    bad: "Usa l'e-visa E33G per soggiorni brevi.",
    good: "Il visto E33G per lavoratori da remoto è rilasciato per un massimo di 1 anno.",
  },
] as const;

describe("SKTT price truth", () => {
  it.each(localeCases)("rejects the old $locale price", ({ skttBad }) => {
    expect(skttViolations(skttBad)).toHaveLength(1);
  });

  it.each(localeCases)("spares the corrected $locale price", ({ skttGood }) => {
    expect(skttViolations(skttGood)).toEqual([]);
  });

  it.each(localeCases)(
    "rejects another unsupported $locale price form",
    ({ skttRangeBad }) => {
      expect(skttViolations(skttRangeBad)).toHaveLength(1);
    },
  );

  it.each(localeCases)(
    "spares the same $locale range outside an SKTT claim",
    ({ skttRangeGood }) => {
      expect(skttViolations(skttRangeGood)).toEqual([]);
    },
  );

  it("rejects a 100K-200K cost line within an SKTT block", () => {
    expect(skttViolations("### SKTT\nCost: IDR 100,000-200,000")).toHaveLength(
      1,
    );
  });

  it("spares the same cost below a non-SKTT heading", () => {
    expect(skttViolations("### Checkbook\nCost: IDR 100,000-200,000")).toEqual(
      [],
    );
  });

  it.each(localeCases)(
    "keeps the sourced $locale correction in all three SKTT guides",
    ({ suffix, fee }) => {
      for (const slug of [
        "e25b-director-kitas-guide",
        "e31b-spouse-dependent-kitas-guide",
        "e31e-child-dependent-kitas-guide",
      ]) {
        const raw = fs.readFileSync(
          path.join(articles, "immigration", `${slug}${suffix}.mdx`),
          "utf8",
        );
        const corrected = raw
          .split("\n")
          .filter(
            (line) =>
              sktt.test(line) &&
              fee.length > 0 &&
              line.includes(fee) &&
              /1[ ,.\u00a0\u202f]?500[ ,.\u00a0\u202f]?000/u.test(line),
          );
        expect(corrected.length).toBeGreaterThanOrEqual(1);
      }
    },
  );
});

describe("E33G label and validity truth", () => {
  it.each(localeCases)("rejects the old $locale label", ({ e33gBad }) => {
    expect(e33gViolations("fixture.mdx", e33gBad)).toHaveLength(1);
  });

  it.each(localeCases)("spares the corrected $locale label", ({ e33gGood }) => {
    expect(e33gViolations("fixture.mdx", e33gGood)).toEqual([]);
  });

  it.each(localeCases)(
    "rejects another wrong $locale label form",
    ({ labelVariantBad }) => {
      expect(e33gViolations("fixture.mdx", labelVariantBad)).toHaveLength(1);
    },
  );

  it.each(localeCases)(
    "spares another corrected $locale label form",
    ({ labelVariantGood }) => {
      expect(e33gViolations("fixture.mdx", labelVariantGood)).toEqual([]);
    },
  );

  it.each(localeCases)(
    "rejects an unqualified $locale 12-month claim",
    ({ oneYearBad }) => {
      expect(e33gViolations("fixture.mdx", oneYearBad)).toHaveLength(1);
    },
  );

  it.each(localeCases)(
    "spares a qualified $locale 12-month claim",
    ({ oneYearGood }) => {
      expect(e33gViolations("fixture.mdx", oneYearGood)).toEqual([]);
    },
  );

  it.each(shortStayCases)("rejects the $locale short-stay claim", ({ bad }) => {
    expect(e33gViolations("fixture.mdx", bad)).toHaveLength(1);
  });

  it.each(shortStayCases)(
    "spares the corrected $locale one-year claim",
    ({ good }) => {
      expect(e33gViolations("fixture.mdx", good)).toEqual([]);
    },
  );

  it.each(localeCases)(
    "rejects an unqualified $locale 183-day claim in simify",
    ({ suffix, taxPeriodBad }) => {
      const file = `bali-digital-nomad-visa-how-to-apply-simify${suffix}.mdx`;
      expect(e33gViolations(file, taxPeriodBad)).toHaveLength(1);
    },
  );

  it.each(localeCases)(
    "spares a qualified $locale 183-day claim in simify",
    ({ suffix, taxPeriodGood }) => {
      const file = `bali-digital-nomad-visa-how-to-apply-simify${suffix}.mdx`;
      expect(e33gViolations(file, taxPeriodGood)).toEqual([]);
    },
  );

  it.each(localeCases)(
    "rejects an approval-free $locale six-year claim",
    ({ suffix, validityBad }) => {
      const file = `bali-digital-nomad-visa-how-to-apply-simify${suffix}.mdx`;
      expect(e33gViolations(file, validityBad)).toHaveLength(1);
    },
  );

  it.each(localeCases)(
    "spares a qualified $locale six-year claim",
    ({ suffix, validityGood }) => {
      const file = `bali-digital-nomad-visa-how-to-apply-simify${suffix}.mdx`;
      expect(e33gViolations(file, validityGood)).toEqual([]);
    },
  );

  it("spares the legal category relationship", () => {
    expect(
      e33gViolations(
        "fixture.mdx",
        "E33G KITAS sits under the broader Second Home (rumah kedua) visa category.",
      ),
    ).toEqual([]);
  });

  it("spares distinct Second Home and E33G product lists", () => {
    expect(
      e33gViolations(
        "fixture.mdx",
        "E33 Second Home Visa, E33G Remote Worker KITAS and E28A are three products.",
      ),
    ).toEqual([]);
  });

  it("spares a choice between Second Home and E33G", () => {
    expect(
      e33gViolations(
        "fixture.mdx",
        "Choose Second Home or E33G depending on your circumstances.",
      ),
    ).toEqual([]);
  });

  it("rejects the misspelled Italian multi-year claim", () => {
    expect(
      e33gViolations("fixture.it.mdx", "E33G prevede emissione plurienale."),
    ).toHaveLength(1);
  });

  it("spares a qualified mention of the Italian typo", () => {
    expect(
      e33gViolations(
        "fixture.it.mdx",
        "E33G non prevede emissione plurienale; ogni proroga richiede approvazione.",
      ),
    ).toEqual([]);
  });
});

describe("the complete article corpus", () => {
  const files = articleFiles(articles);

  it("contains no unsupported SKTT price", () => {
    const hits = files.flatMap((file) =>
      skttViolations(fs.readFileSync(file, "utf8")).map(
        (hit) => `${path.relative(articles, file)}:${hit}`,
      ),
    );
    expect(hits).toEqual([]);
  });

  it("contains no wrong E33G label or validity claim", () => {
    const hits = files.flatMap((file) =>
      e33gViolations(file, fs.readFileSync(file, "utf8")).map(
        (hit) => `${path.relative(articles, file)}:${hit}`,
      ),
    );
    expect(hits).toEqual([]);
  });
});
