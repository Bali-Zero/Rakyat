import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule:
// - Permenkumham 22/2023 art. 120(6), added by Permenkumham 11/2024: the KITAP of
//   a spouse, a child under 18, a parent or a sibling who joins a foreigner
//   (art. 120(1)(d), points 2, 5, 8 and 9) cannot be requested to join a holder of
//   a family-reunification stay permit.
// - Permenkumham 22/2023 art. 176(2)(c), as amended by 11/2024: on the investor
//   route with a stay of up to 2 years, proof of share ownership of at least
//   IDR 15,000,000,000.
// - Permenkumham 22/2023 and 11/2024 ask no school enrolment for the KITAP of a
//   child. The word "sekolah" is not in either text.
// - Law 6/2011 arts. 8(1) and 71(b): the passport must be valid and is shown to
//   the officer on request. The law sets no six months for a check.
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
const linesOf = (rel: string) =>
  fs
    .readFileSync(path.join(articlesDir, rel), "utf8")
    .replace(/[\u00a0\u202f]/g, " ")
    .split("\n");

// The family of a KITAP holder, sent to the KITAP with the article that gives it.
const familyRoute =
  /22\/2023, (?:art\. 179\(2\)|Pasal 179 ayat \(2\)|art\. 179, comma 2|art\. 179, paragraphe 2|ст\. 179, ч\. 2)/u;
const exception =
  /22\/2023, (?:art\. 120\(6\)|Pasal 120 ayat \(6\)|art\. 120, comma 6|art\. 120, paragraphe 6|ст\. 120, ч\. 6)/u;
// The same route told without its article, and the summary of a child's path.
const familyNoWait =
  /KITAP.*(?:without a waiting period|tanpa masa tunggu|senza periodo di attesa|sans période d['’]attente|без периода ожидания)/iu;
const childAfterParent =
  /(?:After parent obtains KITAP, children|Setelah orang tua memperoleh KITAP, anak|Dopo che il genitore ottiene il KITAP, anche i figli|Après que le parent ait obtenu le KITAP, les enfants|После получения родителями KITAP, дети)/iu;
const missesException = (lines: string[], i: number) =>
  (familyRoute.test(lines[i]) ||
    familyNoWait.test(lines[i]) ||
    childAfterParent.test(lines[i])) &&
  !exception.test(lines[i]) &&
  !exception.test(lines[i + 1] ?? "");

const tenBillion =
  /(?<![\d.,])10(?:\s*[-–]?\s*(?:billion|miliar|miliardi|milliards|млрд|миллиард\p{L}*)|\s*B(?![\p{L}])|[.,]000[.,]000[.,]000)/iu;
const investorToKitap =
  /^\s*[-*]\s+(?:\*\*)?(?:Investor KITAS|KITAS Investor|KITAS per investitori|KITAS d['’]investisseur|Инвесторский KITAS).*(?<!\d)3\s+(?:years|tahun|anni|ans|года)|^\s*[-*]\s+(?:Investment maintained|Investasi tetap dipertahankan|Investimento mantenuto|Investissement maintenu|Сохранение инвестиций)/iu;

// A step to the KITAP that asks an investment and gives no amount: the reader
// takes the IDR 10 billion of the E28A for it.
const investmentWithoutAmount =
  /^\s*\d\.\s+\*\*(?:Maintained investment|Investasi yang dipertahankan|Investimento mantenuto|Investissement maintenu|Сохранение инвестиций)\*\*(?!.*\d)/iu;

const schoolForKitap =
  /^\s*[-*]\s+\*\*(?:Dependent|Tanggungan|Familiare a carico|Personne à charge)\s?:\*\*.*(?:school|sekolah|scolastic|scolaire|обучени|школ)/iu;

const sixMonths = /(?<!\d)6\s*\+?\s*(?:months?|bulan|mesi|mois|месяц\p{L}*)/iu;
const passportWord = /passport|paspor|passaporto|passeport|паспорт/iu;
const validityWord =
  /validity|valid|masa berlaku|validità|valido|validité|valide|срок действия/iu;
const asksSixMonths = (line: string) =>
  sixMonths.test(line) && (passportWord.test(line) || validityWord.test(line));

describe("conditions of the KITAP and of a document check", () => {
  it.each([
    "- A husband, wife or child can apply without a waiting period (Permenkumham 22/2023, art. 179(2))",
    "- Suami, istri, atau anak dapat mengajukan tanpa masa tunggu (Permenkumham 22/2023, Pasal 179 ayat (2))",
    "- Il marito può presentare domanda (Permenkumham 22/2023, art. 179, comma 2)",
    "- Le mari peut déposer une demande (Permenkumham 22/2023, art. 179, paragraphe 2)",
    "- Муж может подать заявление (Permenkumham 22/2023, ст. 179, ч. 2)",
    "   - A husband, wife or child of a foreign sponsor who holds a KITAP can apply without a waiting period",
    "   - Le mari ou l'enfant d'un parrain titulaire d'un KITAP peuvent demander sans période d'attente",
    "4. **Family KITAP:** After parent obtains KITAP, children can also apply",
    "4. **KITAP keluarga:** Setelah orang tua memperoleh KITAP, anak juga dapat mengajukan",
  ])("catches the family route without its exception: %s", (line) => {
    expect(missesException([line, "- Next item"], 0)).toBe(true);
  });
  it.each([
    [
      "- No waiting period (Permenkumham 22/2023, art. 179(2))",
      "- Exception: (Permenkumham 22/2023, art. 120(6), added by 11/2024)",
    ],
    [
      "No waiting period (Permenkumham 22/2023, art. 179(2)). Exception: (Permenkumham 22/2023, art. 120(6)).",
      "",
    ],
    ["- 2 years of marriage (Permenkumham 22/2023, art. 179(3))", ""],
    ["- The KITAS of a child is issued without a waiting period", ""],
  ])("spares: %s", (line, next) => {
    expect(missesException([line, next], 0)).toBe(false);
  });

  it.each([
    "- Investment maintained (typically IDR 10 billion+)",
    "- **Investor KITAS (E28A):** 3 years continuous valid KITAS + IDR 10B minimum investment",
    "- **KITAS Investor (E28A):** 3 tahun + investasi minimum IDR 10 miliar",
    "- Сохранение инвестиций — обычно от IDR 10 миллиардов",
  ])("catches the old investor figure: %s", (line) => {
    expect(investorToKitap.test(line) && tenBillion.test(line)).toBe(true);
  });
  it.each([
    "- **Investor KITAS (E28A):** 3 years, plus shares of at least IDR 15 billion",
    "- The PT PMA investment plan exceeds IDR 10 billion per KBLI",
    "- **KITAS d'Investisseur E28A :** Si a le capital à investir (IDR 10 milliards)",
  ])("spares the investor line: %s", (line) => {
    expect(investorToKitap.test(line) && tenBillion.test(line)).toBe(false);
  });

  it.each([
    "- **Dependent:** Birth certificate, parent KITAP, school enrollment",
    "- **Tanggungan:** Akta kelahiran, KITAP orang tua, surat keterangan sekolah",
    "- **Familiare a carico:** certificato di nascita, iscrizione scolastica",
    "- **Personne à charge :** Certificat de naissance, inscription scolaire",
    "- **Dependent:** свидетельство о рождении, подтверждение обучения",
  ])("catches school enrolment: %s", (line) => {
    expect(schoolForKitap.test(line)).toBe(true);
  });
  it("spares the same line without it", () => {
    expect(
      schoolForKitap.test("- **Dependent:** Birth certificate, parent KITAP"),
    ).toBe(false);
  });

  it.each([
    "3. **Maintained investment** (if investor)",
    "3. **Сохранение инвестиций** (если инвестор)",
  ])("catches a KITAP step without its amount: %s", (line) => {
    expect(investmentWithoutAmount.test(line)).toBe(true);
  });
  it.each([
    "3. **Shares worth at least IDR 15 billion** (investor route)",
    "3. **Maintained investment** of at least IDR 15 billion in shares",
  ])("spares the KITAP step: %s", (line) => {
    expect(investmentWithoutAmount.test(line)).toBe(false);
  });

  it.each([
    "- Must have at least 6 months validity remaining",
    "- [ ] Paspor masih berlaku dengan sisa masa berlaku 6+ bulan",
    "1. Validità del passaporto - almeno 6 mesi residui",
    "1. Validité du passeport - au moins 6 mois restants",
    "1. Срок действия паспорта — не менее 6 месяцев",
  ])("catches six months during a check: %s", (line) => {
    expect(asksSixMonths(line)).toBe(true);
  });
  it.each(["- [ ] Passport valid, not expired", "Checks rose in 6 months."])(
    "spares: %s",
    (line) => {
      expect(asksSixMonths(line)).toBe(false);
    },
  );

  it("no article keeps one of the four", () => {
    const offenders: string[] = [];
    let routes = 0;
    for (const rel of files) {
      const lines = linesOf(rel);
      const checkPage = rel.includes(
        "/immigration-checks-documents-carry-indonesia.",
      );
      lines.forEach((line, i) => {
        if (familyRoute.test(line)) routes += 1;
        if (missesException(lines, i)) offenders.push(`${rel}:${i + 1} 120(6)`);
        if (investorToKitap.test(line) && tenBillion.test(line))
          offenders.push(`${rel}:${i + 1} investor figure`);
        if (investmentWithoutAmount.test(line))
          offenders.push(`${rel}:${i + 1} investment without amount`);
        if (schoolForKitap.test(line)) offenders.push(`${rel}:${i + 1} school`);
        if (checkPage && asksSixMonths(line))
          offenders.push(`${rel}:${i + 1} six months`);
      });
    }
    expect(files.length).toBeGreaterThan(1000);
    expect(routes).toBeGreaterThan(20);
    expect(offenders).toEqual([]);
  });
});
