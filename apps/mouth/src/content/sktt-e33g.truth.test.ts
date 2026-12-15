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
  /100[ ,.\u00a0\u202f]?000\s*[-–—]\s*200[ ,.\u00a0\u202f]?000|100\s*[-–]\s*200\s*(?:K|rb|ribu)\b/iu;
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
    "(?:Second Home(?: Visa)?|Visa Rumah Kedua|Secondo Visto per la Casa|(?:visa|visto) Second Home)\\s*(?:,|or|atau|o|ou|или|/|\\()\\s*(?:visa |visto )?E33G",
    "E33G\\s*[(/]\\s*(?:Second Home|Visa Rumah Kedua)",
  ].join("|"),
  "iu",
);
const e33g = /E33G/iu;
const wrongOneYear =
  /maximum of 12 months|maksimum 12 bulan|massimo di 12 mesi|multi-year issuance|penerbitan multi-tahun|emissione pluriennale/iu;
const sixYears = /6\s+(?:years|tahun|anni|ans|лет)(?!\p{L})/iu;
const approval = /approval|persetujuan|approvazione|approbation|одобрени/iu;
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
    const validity = e33g.test(line) && wrongOneYear.test(line);
    const missingApproval =
      approvalTargets.has(base) &&
      e33g.test(line) &&
      sixYears.test(line) &&
      !approval.test(line);
    return label || validity || missingApproval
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
    fee: "no government fee",
    e33gBad: "(officially the Second Home Visa or E33G visa)",
    e33gGood: "(officially the E33G remote worker visa)",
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
    fee: "tanpa biaya pemerintah",
    e33gBad: "(secara resmi Visa Second Home atau visa E33G)",
    e33gGood: "(secara resmi visa E33G untuk pekerja jarak jauh)",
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
    fee: "nessuna tassa governativa",
    e33gBad: "(ufficialmente il Secondo Visto per la Casa o visto E33G)",
    e33gGood: "(ufficialmente il visto E33G per lavoratori da remoto)",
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
    fee: "aucun frais gouvernemental",
    e33gBad: "(officiellement le visa Second Home ou E33G)",
    e33gGood: "(officiellement le visa E33G pour travailleurs à distance)",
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
    fee: "государственный сбор не взимается",
    e33gBad: "(официально виза Second Home Visa или E33G)",
    e33gGood: "(официально виза E33G для удаленных работников)",
    validityBad: "E33G продлевается до 6 лет.",
    validityGood:
      "Продление E33G требует одобрения иммиграционной службы, общий предел — 6 лет.",
  },
] as const;

describe("SKTT price truth", () => {
  it.each(localeCases)("rejects the old $locale price", ({ skttBad }) => {
    expect(skttViolations(skttBad)).toHaveLength(1);
  });

  it.each(localeCases)("spares the corrected $locale price", ({ skttGood }) => {
    expect(skttViolations(skttGood)).toEqual([]);
  });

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
