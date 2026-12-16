import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule: Income Tax Law art. 4(1) and (1a)-(1c) as
// amended by UU 7/2021, and PMK 81/2024 arts. 442-447, which replaced arts.
// 7-13 of PMK 18/2021 on 1 January 2025
// (https://peraturan.bpk.go.id/Details/306614/pmk-no-81-tahun-2024).
// A tax resident is taxed on worldwide income, and it makes no difference
// whether the money reaches Indonesia. The only exception is a four-tax-year
// regime for foreigners with listed expertise and an approval; pay for work
// done in Indonesia stays outside it. So no page may promise 0% on foreign
// income, a territorial system, or an exemption for money kept abroad.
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

// A system or rules, not the four-year regime the law does give.
const territorial =
  /territorial (?:income )?tax|territorial (?:rules|system|principle|provisions)|(?:sistem|aturan|prinsip)(?: pajak| perpajakan)? teritorial|(?:sistema|regol[ae]|principio)(?: fiscal\p{L}| di tassazione| d['’]imposta)? territorial\p{L}|(?:système|règles?|principe)(?: fiscal\p{L}*| d['’]imposition)? territorial\p{L}*|imposition territoriale|территориальн\p{L}* (?:систем|налог|принцип|правил)/iu;
const fourYears = /\b(?:four|4|empat|quattro|quatre)\b|четыр/iu;
const denied =
  /\?|\b(?:no|not|never|nothing|doesn't|isn't|cannot|bukan|tidak|belum|non|nessun\p{L}*|pas|aucun\p{L}*)\b|(?<!\p{L})(?:не|нет|никак\p{L}*)(?!\p{L})/iu;
const foreignIncome =
  /foreign(?:[- ]sourced?)? (?:and offshore )?income|income from (?:foreign|overseas)|(?:penghasilan|pendapatan)(?: dari)?(?: sumber| bersumber| yang bersumber)?(?: dari)? (?:luar negeri|asing)|redd?it\p{L}* (?:di fonte )?ester\p{L}|revenus?(?: de source)? étrang\p{L}*|(?:иностранн|зарубежн)\p{L}* доход|доход\p{L}* (?:из |от )?(?:иностранн|зарубежн)/iu;
const exempt =
  /(?<![\d.,])0\s?%|\buntaxed\b|tax[- ]free|\bnot (?:be )?taxed\b|\bexempt(?:ed)?\b|bebas pajak|tidak (?:dikenai|dikenakan|kena) pajak|\besent\p{L}+|non tassat\p{L}|exonér\p{L}*|non imposé?\p{L}*|не облага\p{L}*/iu;
const nonResident =
  /non-resident|nonresident|non-residen|bukan (?:residen|penduduk)|non residente|non-résident|нерезидент/iu;
// Dividends and some other income are exempt when they are invested here
// (PMK 18/2021 arts. 14-36, still in force).
const invested = /\binvest|инвестир/iu;
const keptAbroad =
  /\b(?:if|unless|when|while|and) (?:it is |they are )?(?:not )?(?:remitted|brought)\b|not (?:be )?remitted|tidak (?:dikirim|ditransfer|dibawa|diremit)|non (?:è |viene |sono |vengono )?(?:rimess|trasferit)\p{L}|(?:pas|non) (?:rapatri|transfér|versé|remis)\p{L}*|не (?:перевод|перевед|ввоз|репатри)\p{L}*/iu;
const noLocalIncome =
  /no Indonesian tax if no|tanpa pajak Indonesia jika tidak|nessuna (?:tassa|imposta) indonesiana se non|(?:pas d['’]|aucun )impôt indonésien (?:s['’]il n|si aucun)|без индонезийского налога/iu;

const wrong = (sentence: string) =>
  noLocalIncome.test(sentence) ||
  (territorial.test(sentence) &&
    !fourYears.test(sentence) &&
    !denied.test(sentence)) ||
  (keptAbroad.test(sentence) && /(?<![\d.,])0\s?%/u.test(sentence)) ||
  // "Not remitted" is the condition, not a denial of the exemption.
  (keptAbroad.test(sentence) &&
    foreignIncome.test(sentence) &&
    exempt.test(sentence) &&
    !fourYears.test(sentence) &&
    !invested.test(sentence) &&
    !nonResident.test(sentence) &&
    !denied.test(sentence.replace(exempt, " ").replace(keptAbroad, " "))) ||
  (foreignIncome.test(sentence) &&
    exempt.test(sentence) &&
    !fourYears.test(sentence) &&
    !denied.test(sentence.replace(exempt, " ")) &&
    !invested.test(sentence) &&
    !nonResident.test(sentence));

const sentences = (raw: string) =>
  raw
    // A folded line of the frontmatter or of a paragraph is one sentence.
    .replace(/([^\n.!?:|>"])\n[ \t]*(?=[\p{Ll}\d(])/gu, "$1 ")
    .split("\n")
    .flatMap((line, i, lines) => {
      // A bullet under "Non-resident:" speaks of the non-resident.
      let lead = i;
      while (lead > 0 && /^\s*(?:[-*]\s|$)/u.test(lines[lead])) lead -= 1;
      const ofNonResident = lead < i && nonResident.test(lines[lead]);
      return line
        .split(/(?<=[.!?])["'”»)*]*\s+(?=[\p{Lu}\d*"'“«])/u)
        .map((text) => (ofNonResident ? `(non-resident) ${text}` : text));
    });

describe("a tax resident of Indonesia is taxed on foreign income too", () => {
  it.each([
    "However, under PMK 18/2021, foreign-sourced income is taxed at 0% if not remitted to Indonesia.",
    "PMK 18/2021 implements Indonesia's territorial tax system where foreign-sourced income is taxed at 0%.",
    "Foreign-sourced income may qualify for 0% under PMK 18/2021.",
    "- territorial tax system",
    "**Resident:**\n\n- Foreign income not taxed in Indonesia",
    "| Tax liability | Foreign tax (no Indonesian tax if no local income) |",
    "Pendapatan sumber luar negeri dikenakan pajak 0% jika tidak dikirim ke Indonesia.",
    "Sejak 2021, Indonesia menerapkan **sistem pajak teritorial** berdasarkan PMK 18/2021.",
    "Penghasilan dari sumber luar negeri dapat memenuhi syarat untuk 0% berdasarkan aturan teritorial PMK 18/2021.",
    "Dal 2021, l'Indonesia applica un **sistema fiscale territoriale** ai sensi del PMK 18/2021.",
    "Il reddito di fonte estera può beneficiare dello 0% secondo le regole della PMK 18/2021.",
    "I redditi esteri sono tassati allo 0% se non vengono trasferiti su conti bancari indonesiani.",
    "Penghasilan luar negeri bebas pajak selama tidak dibawa ke Indonesia.",
    "Les revenus étrangers sont imposés à 0 % s'ils ne sont pas rapatriés en Indonésie.",
    "L'Indonésie applique un système d'imposition territorial.",
    "Иностранный доход облагается по ставке 0%, если не переводится в Индонезию.",
    "В Индонезии действует территориальная система налогообложения.",
  ])("catches: %s", (text) => {
    expect(sentences(text).some(wrong)).toBe(true);
  });
  it.each([
    "Indonesia does not have a **territorial tax system** for its residents.",
    "Is foreign income tax-free in Indonesia?",
    'The "0% tax on foreign income" for every new resident is not in the law.',
    "Foreign specialists with DJP approval can use the four-tax-year territorial regime.",
    "Rezim pajak teritorial berlaku selama empat tahun pajak.",
    "A non-resident pays no Indonesian tax on income that arises abroad.",
    "At the centre of the proposal is a 0% income tax rate for selected businesses and foreign professionals.",
    "Penghasilan tidak bebas pajak hanya karena kliennya asing.",
    "Un reddito non è esente solo perché il cliente è estero.",
    "Il n'existe aucune exonération générale des revenus étrangers perçus par les télétravailleurs.",
    "Доход не освобождается от налога только потому, что клиент иностранный.",
    "Penghasilan luar negeri tidak bebas pajak meskipun tidak dibawa ke Indonesia.",
    "Foreign income is not exempt because it is not remitted.",
    "Money that never reaches Indonesia is still taxable income.",
    "**Non-resident (183 days or fewer):**\n\n- Foreign income not taxed in Indonesia",
    "Due tipi di reddito estero possono essere esenti, ma solo se li investi in Indonesia.",
    "L'article 445 impose de choisir entre ce traitement territorial et les conventions fiscales.",
    "Статья 445 требует выбрать между территориальным режимом и соглашением об избежании двойного налогообложения.",
    "La sessione riguarda le irregolarità nella pianificazione territoriale.",
  ])("spares: %s", (text) => {
    expect(sentences(text).some(wrong)).toBe(false);
  });

  it("no article promises an exemption the law does not give", () => {
    const offenders = files.flatMap((rel) =>
      sentences(fs.readFileSync(path.join(articlesDir, rel), "utf8"))
        .filter(wrong)
        .map((text) => `${rel}: ${text.trim().slice(0, 170)}`),
    );
    expect(offenders).toEqual([]);
  });

  it.each(["", ".id", ".it"])(
    "the foreign income page names the rule in force (%s)",
    (lang) => {
      const raw = fs.readFileSync(
        path.join(
          articlesDir,
          `tax/indonesia-zero-tax-foreign-income-2026${lang}.mdx`,
        ),
        "utf8",
      );
      expect(raw).toContain("PMK 81/2024");
      expect(raw).toMatch(/442[-–]447/u);
    },
  );
});
