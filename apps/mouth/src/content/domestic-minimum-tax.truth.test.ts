import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule: the DJP page on the global minimum tax
// (https://pajak.go.id/id/pajak-internasional/globe): PMK 136/2024 applies the
// domestic minimum top-up tax (DMTT) since 1 January 2025; and the DJP press
// release on PMK 69/2024: the holder of a tax holiday in scope pays it too.
// So no page may say that Indonesia still has to decide on its own minimum
// top-up tax, or that the difference on an Indonesian holiday goes to the
// parent's country.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);
const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );

const tax = "(?:Q?DMTT|Domestic Minimum Top-up Tax)";
const stillToCome = new RegExp(
  [
    `(?:does not|doesn't) (?:yet )?(?:enact|have)[^.]{0,60}${tax}`,
    `eventual ${tax} decision`,
    `${tax} scenarios?\\b`,
    `(?:tidak|belum) (?:memberlakukan|memiliki)[^.]{0,60}${tax}`,
    `Keputusan ${tax}`,
    `skenario ${tax}`,
    `non (?:introduce|ha)[^.]{0,60}${tax}`,
    `(?:eventuale decisione|scenario)[^.]{0,40}${tax}`,
  ].join("|"),
  "iu",
);
const topUp =
  "(?:top-up tax|pajak tambahan|imposta integrativa|impôt complémentaire|дополнительн\\p{L}* налог\\p{L}*)";
const abroad =
  "(?:home jurisdiction|parent jurisdiction|parent country|jurisdiction of the parent|yurisdiksi asal|yurisdiksi induk|negara induk|giurisdizione di origine|giurisdizione della capogruppo|Paese della capogruppo|juridiction d'origine|juridiction mère|pays parent|стране происхождения|стране материнской|юрисдикции материнской)";
const indonesianRate =
  "(?:in Indonesia|low Indonesian|low-tax jurisdictions|di Indonesia|tarif pajak efektif Indonesia|pajak rendah|effettiva indonesiana|bassa imposizione|en Indonésie|faible fiscalité|в Индонезии|низким налогообложением)";
const paidAbroad = (sentence: string) =>
  new RegExp(topUp, "iu").test(sentence) &&
  new RegExp(abroad, "iu").test(sentence) &&
  new RegExp(indonesianRate, "iu").test(sentence) &&
  !/PMK[ -]?136|top-up tax (?:payment )?in Indonesia|pajak tambahan di Indonesia|imposta integrativa in Indonesia/iu.test(
    sentence,
  );
const wrong = (sentence: string) =>
  stillToCome.test(sentence) || paidAbroad(sentence);

const sentences = (raw: string) =>
  raw
    .split("\n")
    .flatMap((line, i) =>
      line
        .split(/(?<=[.!?])["'”»)*]*\s+(?=[\p{Lu}\d*"'“«])/u)
        .map((text) => ({ line: i + 1, text })),
    );

describe("Indonesia has its own minimum top-up tax since 2025", () => {
  it.each([
    "If Jakarta does not enact its own Qualified Domestic Minimum Top-up Tax (QDMTT), it cedes revenue to other jurisdictions.",
    "Indonesia's eventual QDMTT decision will be the variable that matters most.",
    "Keputusan QDMTT Indonesia pada akhirnya akan menjadi variabel terpenting.",
    "Se Jakarta non introduce una propria Qualified Domestic Minimum Top-up Tax (QDMTT), cede entrate.",
    'A 0% Tax Holiday in Indonesia would trigger a "Top-Up Tax" in their home jurisdiction to reach the 15% global minimum.',
    "Low Indonesian effective tax rate may trigger parent country top-up tax",
    "Un congé fiscal de 0 % en Indonésie déclencherait un « impôt complémentaire » dans leur juridiction d'origine.",
    'Налоговые каникулы в Индонезии приведут к "дополнительному налогу" в их стране происхождения.',
  ])("catches: %s", (text) => {
    expect(wrong(text)).toBe(true);
  });
  it.each([
    "PMK 136/2024 introduces a Qualified Domestic Minimum Top-Up Tax (QDMTT) applicable from 1 January 2025.",
    "The QDMTT means Indonesia collects the top-up rather than the parent's jurisdiction.",
    "The Income Inclusion Rule (IIR) empowers a parent company's jurisdiction to levy a top-up tax when a subsidiary is taxed below the 15% floor.",
    "Any investment structure inside a large group should include the DMTT in its financial model.",
    "Tidak ada pajak tambahan (pajak ini bersifat final)",
    "The group faces either a top-up tax payment in Indonesia or equivalent exposure in its home jurisdiction.",
  ])("spares: %s", (text) => {
    expect(wrong(text)).toBe(false);
  });

  it("no article says it is still to come or paid abroad", () => {
    const offenders = files.flatMap((rel) =>
      sentences(fs.readFileSync(path.join(articlesDir, rel), "utf8"))
        .filter(({ text }) => wrong(text))
        .map(({ line, text }) => `${rel}:${line}: ${text.slice(0, 170)}`),
    );
    expect(offenders).toEqual([]);
  });

  it.each(["", ".id", ".it"])(
    "the tax holiday page names the rule in force (%s)",
    (lang) => {
      const raw = fs.readFileSync(
        path.join(
          articlesDir,
          `tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives${lang}.mdx`,
        ),
        "utf8",
      );
      expect(raw).toContain("PMK 136/2024");
      expect(raw).toContain("DMTT");
    },
  );
});
