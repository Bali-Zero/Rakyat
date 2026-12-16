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

const tax =
  "(?:Q?DMTT|domestic minimum (?:top-up )?tax|pajak (?:tambahan )?minimum domestik|imposta (?:integrativa )?minima nazionale|impôt (?:complémentaire )?minimum national|внутренн\\p{L}* минимальн\\p{L}* (?:дополнительн\\p{L}* )?налог\\p{L}*)";
const stillToCome = new RegExp(
  [
    // The subject is Indonesia: another country, or a company below the
    // threshold, can be without this tax.
    `(?:Indonesia|Jakarta)\\b[^.]{0,40}(?:(?:does not|doesn't|has not|hasn't|has yet to) (?:yet )?(?:enact(?:ed)?|have|introduced?|adopt(?:ed)?)|has no|is (?:still )?considering)[^.]{0,30}${tax}`,
    `eventual ${tax} decision`,
    `${tax} scenarios?\\b`,
    `(?:Indonesia|Jakarta)\\b[^.]{0,40}(?:tidak|belum) (?:memberlakukan|memiliki)(?:(?!dikenai|tax holiday)[^.]){0,60}${tax}`,
    `Keputusan ${tax}`,
    `skenario ${tax}`,
    `(?:Jakarta|Indonesia) non (?:introduce|ha(?: ancora)?)[^.]{0,60}${tax}`,
    `(?:Jakarta|Indonésie) n['’]a (?:toujours )?pas (?:encore )?[^.]{0,40}${tax}`,
    `Индонези\\p{L}* (?:пока |ещё |еще )?не (?:ввела|имеет)[^.]{0,40}${tax}`,
    `В Индонезии (?:пока |ещё |еще )?нет[^.]{0,40}${tax}`,
    `(?:eventuale decisione|scenario)[^.]{0,40}${tax}`,
  ].join("|"),
  "iu",
);
const topUp =
  "(?:top-up tax|pajak tambahan|imposta integrativa|impôt complémentaire|дополнительн\\p{L}* налог\\p{L}*)";
const abroad =
  "(?:home jurisdiction|home country|parent['’]s country|negara asal|paese d'origine|paese di residenza della capogruppo|pays de la société mère|pays d'origine|parent jurisdiction|parent country|jurisdiction of the parent|yurisdiksi asal|yurisdiksi induk|negara induk|giurisdizione di origine|giurisdizione della capogruppo|Paese della capogruppo|juridiction d'origine|juridiction mère|pays parent|стране происхождения|стране материнской|юрисдикции материнской)";
const indonesianRate =
  "(?:in Indonesia|on an Indonesian tax holiday|low Indonesian|low-tax jurisdictions|di Indonesia|tarif pajak efektif Indonesia|pajak rendah|effettiva indonesiana|bassa imposizione|en Indonésie|faible fiscalité|в Индонезии|низким налогообложением)";
const paidAbroad = (sentence: string) =>
  new RegExp(topUp, "iu").test(sentence) &&
  new RegExp(abroad, "iu").test(sentence) &&
  new RegExp(indonesianRate, "iu").test(sentence) &&
  !/PMK[ -]?136|top-up tax (?:payment )?in Indonesia|pajak tambahan di Indonesia|imposta integrativa in Indonesia/iu.test(
    sentence,
  );
// PMK 136/2024 arts. 6(4) and 54-64: a share of the profit is left out and safe
// harbours can bring the top-up to zero, so 15% is not a floor for every group.
const floorForAll =
  /(?:no longer (?:brings|lowers) the tax (?:on its Indonesian companies )?below|pays? (?:a minimum of|at least)|tidak lagi menurunkan pajak[^.]{0,40} di bawah|membayar minimum|non porta più[^.]{0,20} sotto|pagano almeno|paient au moins|платят не менее)[^.]{0,60}15\s?%/iu;
const aboutTheMinimum =
  /(?:Pillar Two|GloBE|GMT|EUR 750|€750|750 (?:million|juta|milioni|млн)|minimum)/iu;
// PMK 136/2024 art. 2: the group is in scope from EUR 750 million, the figure
// included, so "above" leaves out the group that stands exactly on it.
const aboveThreshold =
  /(?<!(?:or|at least|atau|o|ou|или) )(?:above|exceed(?:s|ing)?|more than|over|>|di atas|melebihi|lebih dari|superior[ei] a|oltre|supérieure?s? à|plus de|dépass\p{L}*|свыше|более|превыша\p{L}*)\s*(?:\*\*)?(?:(?:EUR|€)\s?750(?!\d)|750[ .](?:million|juta|milion|млн|миллион)\p{L}*(?: d['’]| di | )?(?:EUR|€|eur|евро))/iu;
const wrong = (sentence: string) =>
  stillToCome.test(sentence) ||
  aboveThreshold.test(sentence) ||
  paidAbroad(sentence) ||
  (floorForAll.test(sentence) && aboutTheMinimum.test(sentence));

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
    "Indonesia has not introduced a domestic minimum top-up tax yet.",
    "A tax holiday in Indonesia triggers a top-up tax in the parent company's home country.",
    "L'Indonesia non ha ancora un'imposta integrativa minima nazionale.",
    "L'Indonésie n'a pas encore d'impôt complémentaire minimum national.",
    "Indonesia belum memiliki pajak tambahan minimum domestik.",
    "В Индонезии пока нет внутреннего минимального дополнительного налога.",
    "For a multinational group above EUR 750 million a tax holiday no longer brings the tax below 15%.",
    "Indonesia has yet to introduce a domestic minimum top-up tax.",
    "L'Indonésie n'a toujours pas d'impôt complémentaire minimum national.",
    "The top-up on an Indonesian tax holiday is a top-up tax paid to the treasury of the parent's country.",
    "Multinational groups with global revenue exceeding EUR 750 million can owe a top-up tax.",
    "Kelompok usaha dengan pendapatan di atas EUR 750 juta dapat dikenai pajak tambahan.",
    "I gruppi con ricavi superiori a €750M possono dovere un'imposta integrativa.",
    "Les groupes dont le chiffre d'affaires est supérieur à 750 millions d'euros sont concernés.",
    "Группы с выручкой свыше 750 млн евро могут быть должны дополнительный налог.",
    "OECD Pillar Two: i gruppi multinazionali con ricavi superiori a €750M pagano almeno il 15%.",
  ])("catches: %s", (text) => {
    expect(wrong(text)).toBe(true);
  });
  it.each([
    "PMK 136/2024 introduces a Qualified Domestic Minimum Top-Up Tax (QDMTT) applicable from 1 January 2025.",
    "The QDMTT means Indonesia collects the top-up rather than the parent's jurisdiction.",
    "The Income Inclusion Rule (IIR) empowers a parent company's jurisdiction to levy a top-up tax when a subsidiary is taxed below the 15% floor.",
    "Any investment structure inside a large group should include the DMTT in its financial model.",
    "Tidak ada pajak tambahan (pajak ini bersifat final)",
    "The group can owe a top-up tax, and Indonesia collects it first through its own domestic minimum top-up tax (PMK 136/2024).",
    "Un investitore che non ha ricavi sopra la soglia non paga la DMTT.",
    "Where a country has no domestic minimum top-up tax, the parent's home country collects the difference.",
    "A company whose revenue is below EUR 750 million does not pay the DMTT.",
    "Perusahaan yang tidak memiliki tax holiday tetap dapat dikenai DMTT.",
    "Perusahaan di Indonesia yang tidak memiliki tax holiday tetap dapat dikenai DMTT.",
    "The rule covers groups whose revenue meets or exceeds EUR 750 million in two of the last four years.",
    "La regola vale per i gruppi con ricavi pari o superiori a EUR 750 milioni.",
    "Un groupe dont le chiffre d'affaires est égal ou supérieur à **750 millions d'euros** paie cet impôt.",
    "Profit that a tax holiday leaves below 15% can carry a top-up tax in Indonesia for a group of at least EUR 750 million.",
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
