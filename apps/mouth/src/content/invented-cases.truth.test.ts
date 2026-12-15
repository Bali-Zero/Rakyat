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
    "(?<!\\p{L})(?:cas[oi]|stori[ae]|esemp[io]+|scenari?o?) (?:real[ei]|ver[ioae])(?!\\p{L})|nomi (?:sono stati )?(?:cambiati|modificati)",
    "(?<!\\p{L})(?:cas|histoires?|exemples?|scénarios?) (?:réels?|réelles?|vrais?|vécus?)(?!\\p{L})|noms? ont été (?:modifiés|changés)",
    "реальн\\p{L}+ (?:случа|истори|пример|сценари|кейс)\\p{L}*|имена (?:были )?изменены",
    "^#+ .*(?:konsekuensi (?:di )?dunia nyata|conseguenze (?:reali|nel mondo reale)|conséquences (?:réelles|dans le monde réel)|последствия в реальном мире)",
    "famous case|kasus terkenal|caso famoso|affaire célèbre|известное дело",
    // A numbered case with its year: «Case 1: English teacher deported (2024)».
    "^\\W*(?:case|kasus|caso|cas|случай|кейс) ?\\d+ ?:.*(?<!\\d)20[12]\\d(?!\\d)",
    "(?:case study|studi kasus|caso di studio|étude de cas) ?: (?:an?|sebuah|seorang|une?|uno) ",
  ].join("|"),
  "iu",
);
const saysItIsNot =
  /hypothetical|hipotetis|ipotetic|hypothétique|гипотетич|composite|komposit|composit|собирательн|\bnot real\b|(?:data|dati) OSS/iu;
const claimsRealCase = (line: string) =>
  toldAsReal.test(line) && !saysItIsNot.test(line);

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
  ])("spares: %s", (line) => {
    expect(claimsRealCase(line)).toBe(false);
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
