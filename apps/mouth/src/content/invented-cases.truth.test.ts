import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Articles told invented people, companies, court outcomes and amounts as real
// cases. No source exists for them. An example may stay only when the page says in
// plain words that it is hypothetical (or a composite), so a heading or a label that
// promises a real case is refused in every language.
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

const toldAsReal = new RegExp(
  [
    "(?<!\\p{L})(?:real|true)(?:-world|-life)? (?:(?:bali|overstay|indonesian?|client|approval|golden visa|impact|cost) )*(?:cases?|stor(?:y|ies)|examples?|scenarios?|disputes?)(?!\\p{L})(?! of your)",
    // Only as a title: «real consequences» inside a sentence is plain speech.
    "^#+ .*real-world consequences",
    "names (?:have been )?changed|names and (?:specific )?details have been changed",
    "(?<!\\p{L})(?:kasus|kisah|cerita|skenario|contoh) (?:overstay )?nyata(?!\\p{L})|nama (?:telah )?(?:diubah|disamarkan)",
    "(?<!\\p{L})(?:cas[oi]|stori[ae]|esemp[io]+|scenari?o?) (?:real[ei]|ver[ioae])(?!\\p{L})(?! di emergenza)|nomi (?:sono stati )?(?:cambiati|modificati)",
    "(?<!\\p{L})(?:cas|histoires?|exemples?|scénarios?) (?:réels?|réelles?|vrais?|vécus?)(?!\\p{L})|noms? ont été (?:modifiés|changés)",
    "реальн\\p{L}+ (?:случа|истори|пример|сценари|кейс)\\p{L}*|имена (?:были )?изменены",
    "^#+ .*(?:konsekuensi (?:di )?dunia nyata|conseguenze (?:reali|nel mondo reale)|conséquences (?:réelles|dans le monde réel)|последствия в реальном мире)",
    "famous case|kasus terkenal|caso famoso|affaire célèbre|известное дело",
    // A numbered case with its year: «Case 1: English teacher deported (2024)».
    "^\\W*(?:case|kasus|caso|cas|случай|кейс) ?\\d+ ?:.*(?<!\\d)20[12]\\d(?!\\d)",
    "(?:case study|studi kasus|caso di studio|étude de cas) ?: (?:an?|sebuah|seorang|une?|uno) ",
    "(?:case study|studi kasus|caso di studio|étude de cas|кейс|тематическое исследование) ?: [^.\\n]{0,40}(?:investor|investitore|investisseur|инвестор|expat|entrepreneur|imprenditore|pengusaha|предпринимател)",
    // A numbered example, scenario or case with the year of a real event.
    "^\\W*(?:example|contoh|esempio|exemple|пример|scenari?o|skenario|scénario|сценарий|case|kasus|caso|cas|случай|кейс) ?\\d+ ?(?:\\(20[12]\\d\\) ?:|:.*(?<!\\d)20[12]\\d(?!\\d))",
    // The sentence that denies the example: it names the word «hypothetical».
    // «The risk is not hypothetical» is plain speech.
    "(?<!(?:risk|rischio|controllo|risque|risiko\\p{L}*|penegakan|риск) )(?:(?:is(?:n['’]t| not)|are(?:n['’]t| not)) (?:an? )?hypothetical|bukan(?:lah| sekadar)? (?:hal |skenario |sebuah )?hipote[st]\\p{L}*|non (?:è|sono) (?:un['’]?\\s?)?(?:ipotesi|ipotetic\\p{L}|scenari ipotetic\\p{L})|n['’]est pas (?:une? )?hypoth\\p{L}*|ne sont pas (?:des )?(?:scénarios )?hypoth\\p{L}*|не гипоте\\p{L}*)",
  ].join("|"),
  "iu",
);
const saysItIsNot =
  /hypothetical|hipotetis|ipotetic|hypothétique|гипотетич|composite|komposit|composit|собирательн|\bnot real\b|(?:data|dati) OSS/iu;
const denied =
  /(?:is(?:n['’]t| not)|are(?:n['’]t| not)) (?:an? )?hypothetical|bukan(?:lah| sekadar)? (?:hal |skenario |sebuah )?hipote[st]|non (?:è|sono) (?:un['’]?\s?)?(?:ipote|scenari ipote)|n['’]est pas (?:une? )?hypoth|ne sont pas (?:des )?(?:scénarios )?hypoth|не гипоте/iu;
const claimsRealCase = (line: string) => {
  // Only exclude a possible easing of rules. A fine or a sentence can
  // describe an individual outcome. Keep explicit claims of reality too.
  const text = line.replace(
    /(?<!\p{L})(?<!реальн\p{L}*,?\s+)а не гипотетическ\p{L}+ смягчени\p{L}*(?= (?:правил|норм|требований|ограничений)(?!\p{L}))/giu,
    "",
  );
  return (
    toldAsReal.test(text) && (denied.test(text) || !saysItIsNot.test(text))
  );
};
// The site counted clients nobody can check, and sent readers to firms by name.
const countsClients =
  /(?:helped|guided|assisted|served|manage[sd]?) (?:over |more than )?(?:hundreds|thousands|dozens|\d+\+?) (?:of )?(?:expats?|clients?|investors?|foreigners|families|KITAS)|(?:membantu|menangani|memandu) (?:ratusan|ribuan|puluhan|lebih dari \d+|\d+\+?) (?:ekspatriat|klien|investor|orang asing|perpanjangan)|(?:aiutato|assistito|guidato|gestiamo) (?:centinaia|migliaia|decine|oltre \d+|più di \d+|\d+\+?) (?:di )?(?:espatriati|clienti|investitori|stranieri|estensioni|rinnovi)|(?:aidé|accompagné|guidé|gérons) (?:des centaines|des milliers|des dizaines|plus de \d+|\d+\+?) (?:de |d['’])?(?:expatri|clients|investisseurs|étrangers|prolongations)|(?:помогли|провели|сопровождаем|оформляем) (?:сотн|тысяч|десятк|более \d+|\d+\+?)\p{L}* (?:экспат|клиент|инвестор|иностран|продлени)/iu;
const namesOurFirms =
  /^(?=.*:\W*$)\W*(?:recommended|rekomendasi|consigliat\p{L}|recommandés?|рекоменд\p{L}*)[^.\n]{0,25}(?:law firms?|lawyers?|firma hukum|pengacara|studi legali|avvocati|cabinets?|avocats|юридическ\p{L}* (?:фирм|компан)|юрист)|^\W*(?:law firms?|firma hukum|studi legali|cabinets d['’]avocats|юридические (?:фирмы|компании)) (?:recommended|yang direkomendasikan|consigliati|recommandés)/iu;

describe("no invented case is told as true", () => {
  it.each([
    "**Real case (Feb 2026):** a visitor denied entry after an officer read their posts.",
    "These are real cases from 2025-2026 (names changed for privacy):",
    "## Case Studies: Lessons from Real Bali Disputes",
    "## Complete Villa Build Budget: Real Examples",
    "**Kasus nyata (2024):** seorang peselancar overstay 127 hari.",
    "## Storie vere e racconti di avvertimento",
    "**Caso reale (2025):** un nomade digitale espulso.",
    "**Cas réel (2023) :** une expatriée refoulée à l'aéroport.",
    "**Реальный случай (2024):** серфер задержан при вылете.",
    "### Real-World Consequences",
    "**Case 1: English teacher deported (2024)**",
    "**Kasus 2: Konsultan restoran masuk blacklist (2023)**",
    "**Cas 3 : travailleur à distance retenu (2025)**",
    "### Последствия в реальном мире",
    "**Famous Case (2019):** a villa lost to the nominee.",
    "**Case Study: A Jakarta agency fined for its trainees**",
    "This isn't a hypothetical. It happens to dozens of foreign businesses every month.",
    "Ini bukan hipotesis. Ini terjadi setiap bulan.",
    "Non è un'ipotesi. Succede ogni mese a decine di imprese.",
    "Ce n'est pas une hypothèse. Cela arrive chaque mois.",
    "Это не гипотетическая ситуация.",
    "Это не гипотетический пример смягчения правил.",
    "Компания из Canggu получила реальное, а не гипотетическое смягчение штрафа: 40 миллионов рупий вместо 120.",
    "Суд назначил реальное, а не гипотетическое смягчение приговора.",
    "Компания получила реальное, а не гипотетическое смягчение правил.",
    "Это не гипотетическое смягчение правил.",
    "Реальный случай: учли действующие нормы, а не гипотетическое смягчение правил.",
    "Boundary conflicts are not hypothetical scenarios. They happen regularly.",
    "**Case 1 (2024):** a surfer detained at departure.",
    "**Example 1: a restaurant closed in Canggu (2022)**",
    "**Scenario 3: the villa sealed in March 2024**",
    "**Case study: German investor, 12 villas**",
    "**Кейс: инвестор из Германии**",
    "**Тематическое исследование: инвестор из Германии**",
  ])("catches: %s", (line) => {
    expect(claimsRealCase(line)).toBe(true);
  });
  it.each([
    "**The three profiles on this page are composite examples, not real people.**",
    "These five scenarios are hypothetical examples, not real cases.",
    "Mari kita baca contoh nyata, langsung dari data OSS 2025 yang sebenarnya.",
    "I codici coprono scenari realistici di espansione nei prossimi 3 anni.",
    "- If name changed: legal name change documentation",
    "Check that the payment route matches the actual case.",
    "Use real examples of your invoices.",
    "It is a compliance decision with real consequences.",
    "**Case Study: Data Centers (63112 vs. 63102)**",
    "**Case 1: hypothetical, a KITAS that ends in 2026**",
    "In un caso reale di emergenza chiama il 112.",
    "The enforcement risk is not hypothetical: deportation is a documented outcome.",
    "Il rischio non è ipotetico.",
    "Расчёт учитывает действующие нормы, а не гипотетическое смягчение требований.",
    "Доходность рассчитана с учётом предельной высоты в 15 метров, а не гипотетического смягчения правил.",
    "## Example 1 (Hypothetical): The Tech Entrepreneur",
    "This is a hypothetical walk-through, not a record of a real case.",
    "**Example 2:** an annual income of IDR 300,000,000",
  ])("spares: %s", (line) => {
    expect(claimsRealCase(line)).toBe(false);
  });

  it.each([
    "We've helped 200+ expats get out of border run traps",
    "At Bali Zero, we manage hundreds of KITAS extensions annually.",
    "Kami telah membantu ratusan ekspatriat.",
    "Abbiamo aiutato centinaia di espatriati con il KITAS.",
    "Nous avons aidé des centaines d'expatriés.",
    "Мы помогли сотням экспатов.",
  ])("catches a count of clients: %s", (line) => {
    expect(countsClients.test(line)).toBe(true);
  });
  it.each([
    "We guide expats through the KITAS extension process.",
    "The program has helped hundreds of villages.",
    "Bali hosts thousands of expats.",
  ])("spares: %s", (line) => {
    expect(countsClients.test(line)).toBe(false);
  });
  it.each([
    "**Recommended law firms:**",
    "**Firma hukum yang direkomendasikan:**",
    "**Studi legali consigliati:**",
    "**Cabinets d'avocats recommandés :**",
    "**Рекомендуемые юридические фирмы:**",
  ])("catches a list of firms: %s", (line) => {
    expect(namesOurFirms.test(line)).toBe(true);
  });
  it("no article counts our clients or sends the reader to a firm by name", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split("\n")
        .flatMap((line, i) =>
          countsClients.test(line) || namesOurFirms.test(line)
            ? [`${rel}:${i + 1}: ${line.trim().slice(0, 140)}`]
            : [],
        ),
    );
    expect(offenders).toEqual([]);
  });

  it("no article promises a real case", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split("\n")
        .flatMap((line, i) =>
          claimsRealCase(line)
            ? [`${rel}:${i + 1}: ${line.trim().slice(0, 140)}`]
            : [],
        ),
    );
    expect(offenders).toEqual([]);
  });

  it("no page carries the notes of its translator", () => {
    const offenders = files.filter((rel) =>
      /I have (?:successfully |now )?(?:completed|translated) the (?:translation|MDX)/iu.test(
        fs.readFileSync(path.join(articlesDir, rel), "utf8"),
      ),
    );
    expect(offenders).toEqual([]);
  });
});
