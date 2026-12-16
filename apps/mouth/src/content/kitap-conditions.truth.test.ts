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
// - The KITAP page of the immigration directorate and Permenkumham 22/2023 art. 179(1)
//   as amended by 11/2024 (art. 120(5)): the 3 consecutive years apply to work,
//   religious work, investment and second home; a worker qualifies only in the top
//   position of a company or as head of a foreign representative office. Family
//   reunification and repatriation have no 3-year wait (art. 179(2)). A sentence that
//   gives the 3-year wait to every KITAS holder is false.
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
// The KITAS of a spouse asked by any KITAP holder, without arts. 33(7) and 101(6).
const everyHolderSponsors =
  /(?:(?:all|every|any) KITAP holders?|a KITAP holder can always|semua pemegang KITAP|tutti i titolari di KITAP|tous les titulaires de KITAP|все держатели KITAP)(?!\p{L}).{0,60}(?:sponsor|mensponsori|sponsorizzare|parrainer|спонсировать)/iu;
const missesException = (lines: string[], i: number) =>
  everyHolderSponsors.test(lines[i].replace(/\*\*/g, "")) ||
  ((familyRoute.test(lines[i]) ||
    familyNoWait.test(lines[i]) ||
    childAfterParent.test(lines[i])) &&
    !exception.test(lines[i]) &&
    !exception.test(lines[i + 1] ?? ""));

const tenBillion =
  /(?<![\d.,])10(?:\s*[-–]?\s*(?:billion|miliar|miliardi|milliards|млрд|миллиард\p{L}*)|\s*B(?![\p{L}])|[.,]000[.,]000[.,]000)/iu;
const investorToKitap =
  /^\s*[-*]\s+(?:\*\*)?(?:Investor KITAS|KITAS Investor|KITAS per investitori|KITAS d['’]investisseur|Инвесторский KITAS).*(?<!\d)3\s+(?:years|tahun|anni|ans|года)|^\s*[-*]\s+(?:Investment maintained|Investasi tetap dipertahankan|Investimento mantenuto|Investissement maintenu|Сохранение инвестиций)/iu;

// A KITAP on the ground of work is only for the highest leadership position of the
// company, or the head of a foreign representative office (art. 120(5)).
const workKitas =
  /(?:work(?:ing)? KITAS|KITAS (?:untuk )?(?:kerja|bekerja)|KITAS (?:di |per )?lavoro|KITAS de travail|рабоч\p{L}* KITAS|(?<!\p{L})E2(?:3|5B)(?!\p{L}|\d))/iu;
const yearsOnWork =
  /(?<!\d)3\s+(?:(?:consecutive|continuous|full)\s+)?(?:years|tahun|anni|ans|années|года|лет)|three (?:consecutive )?years/iu;
const topPosition =
  /120(?:\(5\)|, (?:comma|paragraphe) 5| ayat \(5\)|, ч\. 5)|highest|top position|posizione apicale|pimpinan tertinggi|posisi tertinggi|jabatan tertinggi|vertice|plus haut|plus élevé|высш/iu;
const wantsKitapByWork =
  /^\s*[-*✅]\s*(?:You want (?:a )?path to KITAP|Anda (?:ingin|menginginkan) jalur (?:ke|menuju) KITAP|Vuoi un percorso verso (?:il )?KITAP|Vous (?:voulez|souhaitez) (?:un parcours|une voie|un chemin) vers (?:le |un )?KITAP|Вам нужен путь к KITAP|Вы хотите (?:получить )?путь к KITAP)/iu;
const workWithoutPosition = (line: string) =>
  !topPosition.test(line) &&
  ((/KITAP|^\s*[-*] \*\*[^*]*KITAS[^*]*\*\*/u.test(line) &&
    workKitas.test(line) &&
    yearsOnWork.test(line)) ||
    wantsKitapByWork.test(line));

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

// The 3-year wait is not for every KITAS: a sentence that gives it must, on the
// same line or the next, name the top position or the activity it speaks of.
const threeYears =
  /(?<![\p{L}\d.,])(?:3|three|tre|trois|tiga|тр(?:и|[её]х))[\s-]*(?:\+\s*)?(?:consecutive|années consécutives|ans consécutifs|anni consecutivi|tahun berturut|лет подряд|года подряд|год подряд)|(?:after|dopo|après|setelah|через|после)\s+(?:3|three|tre|trois|tiga|тр(?:и|[её]х))\s+(?:years?|anni|ans|tahun|года|лет)/iu;
const aboutResidence = /KITA[SP]|permanent|permanen|permanente|постоянн/iu;
// Family reunification and repatriation are not here: they have no 3-year wait, so naming
// them next to it does not make the sentence true.
const namesActivity =
  /top position|top-level|representative office|posizione apicale|poste le plus élevé|jabatan (?:pimpinan )?tertinggi|высш\p{L}+ должност|представительств|invest|retire|pension|pensiun|retraite|пенсион|second[- ]home|seconda casa|rumah kedua|seconde résidence|втор\p{L}+ дом|religio|rohaniwan|религиоз|E33[EF]?\b|E28A?\b|\b55\b|lanjut usia/iu;
const promisesToEveryone = (lines: string[], i: number) =>
  threeYears.test(lines[i]) &&
  aboutResidence.test(lines[i]) &&
  !namesActivity.test(lines[i]) &&
  !namesActivity.test(lines[i + 1] ?? "");

// The page asks 3 consecutive years AND no exit-only permit or deportation: the years do
// not go on through a lapsed KITAS, so "broken only by" is wrong.
const onlyBy =
  /(?:broken only by|si interrompono solo|hanya terputus oleh|ne sont interrompues que|прерываются только)/iu;
const yearsWord = /(?<!\p{L})(?:years|anni|tahun|ans|années|года)(?!\p{L})/iu;
const brokenOnlyBy = (line: string) =>
  onlyBy.test(line) && yearsWord.test(line);
// Family reunification and repatriation have no 3-year wait: no evidence of 3 years is
// asked of every application.
const everyApplication =
  /(?:KITAP applications require|domande KITAP richiedono|Permohonan KITAP memerlukan bukti selama|demandes de KITAP exigent|заявления на KITAP требуется)\s+3\s+(?:years|anni|tahun|ans|années|года)/iu;
// The long rule must also give the two rules on marriage, art. 179(3) and (4).
const longRule =
  /(?:six activities: work|sei attività: lavoro|enam kegiatan: bekerja|six activités : travail|шести видам деятельности: работа)/iu;
const marriageRules =
  /179(?:\(3\)|, comma 3| ayat \(3\)|, paragraphe 3|, ч\. 3).*179(?:\(4\)|, comma 4| ayat \(4\)|, paragraphe 4|, ч\. 4)/u;

// The second-home page said that no public rule settles the KITAP for an E33: arts.
// 120(1)(f), 173(f) and 179(1) settle it.
const unsettled =
  /not (?:yet )?settled|no public rule (?:says|settles)|belum (?:ada pengaturan|diatur|ditetapkan|jelas)|non è (?:ancora )?(?:fissat|stabilit|definit|chiarit)\p{L}|n['’]est pas (?:encore )?(?:fixé|tranché|réglé|défini)|не (?:закреплен|закреплён|урегулирован|определен|определён|установлен)\p{L}*/iu;
// No rule says which conversion starts the 3 years again: the office decides.
const startsAgain =
  /reset\p{L}* (?:the |your |their )?(?:KITAP |eligibility )*clock|KITAP (?:eligibility )?clock|re(?:start|set)s? the (?:count|years)|mengatur ulang (?:hitungan|perhitungan)|azzer\p{L}+ il conteggio|réinitialise\p{L}* (?:probablement )?l['’]horloge|horloge du KITAP|сб(?:росить|расывает|расывают) отсч[её]т/iu;
const resetsTheCount = (line: string) =>
  startsAgain.test(line) && /KITAP/u.test(line);
const notSettled = (line: string) => unsettled.test(line) && /ITAP/u.test(line);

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
    "- **All KITAP holders** can sponsor spouse dependent KITAS",
    "A KITAP holder can always sponsor a spouse.",
    "- **Tous les titulaires de KITAP** peuvent parrainer un KITAS de conjoint dépendant",
    "- **Все держатели KITAP** могут спонсировать зависимую KITAS для супругов",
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
    [
      "- KITAP holders can sponsor a spouse dependent KITAS, unless their own stay permit is a family-reunification permit",
      "",
    ],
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

  it.each([
    "| **Pathway to KITAP**           | ❌ No                         | ✅ Yes (after 3 consecutive years) | ✅ Yes (after 3 consecutive years) |",
    "KITAP can be granted after at least 3 consecutive years on the KITAS, plus an Integration Statement; approval is at immigration's discretion.",
    "- At least 3 consecutive years on the KITAS",
    "✅ **Pathway to permanent residence** after 3 consecutive years",
    "- Path to KITAP (permanent residence) after 3 years",
    "| **Jalur menuju KITAP**           | ❌ Tidak                         | ✅ Ya (setelah 3 tahun berturut-turut) | ✅ Ya (setelah 3 tahun berturut-turut) |",
    "Il KITAP può essere concesso dopo almeno 3 anni consecutivi con il KITAS, più la Dichiarazione di integrazione.",
    "Le KITAP peut être accordé après au moins 3 années consécutives avec le KITAS, plus la Déclaration d’intégration.",
    "- 3 года подряд по E25B KITAS (без перерывов)",
    "| **Путь к KITAP** | Да (после 3 лет подряд) | Ограниченный |",
    "- The spouse of an Indonesian can apply for a KITAP after 3 consecutive years on the KITAS",
    "- Il coniuge di un WNI ottiene il KITAP dopo 3 anni consecutivi con il KITAS",
    "KITAP can be granted after at least 3 consecutive years on the KITAS, plus an Integration Statement.",
    "After three years on a KITAS you can ask for the KITAP.",
    "Dopo tre anni di KITAS si può chiedere il KITAP.",
  ])("catches a 3-year wait given to every KITAS: %s", (line) => {
    expect(promisesToEveryone([line, "- Next item"], 0)).toBe(true);
  });
  it.each([
    [
      "- 3 consecutive years on the qualifying Retirement KITAS (E33E/E33F), plus an Integration Statement",
      "",
    ],
    ["- 3 consecutive years on the Investor KITAS (E28A)", ""],
    [
      "- Top position of the company (or head of a foreign representative office) and 3 consecutive years on the Work KITAS (E312)",
      "",
    ],
    [
      "- **Pathway to permanence:** KITAP only for the top position of the company, after 3 consecutive years",
      "",
    ],
    [
      "| **Path to KITAP** | Only top position, after 3 consecutive years |",
      "",
    ],
    [
      "A KITAP needs at least 3 consecutive years on the KITAS for a worker (top position only), religious figure, investor or second-home holder.",
      "",
    ],
    ["KITAP: 3 tahun berturut-turut untuk pemegang rumah kedua", ""],
    ["- Per il KITAP servono 3 anni consecutivi", "per un investitore"],
  ])("spares the sentence that names its activity: %s", (line, next) => {
    expect(promisesToEveryone([line, next], 0)).toBe(false);
  });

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
        if (workWithoutPosition(line))
          offenders.push(`${rel}:${i + 1} work without position`);
        if (schoolForKitap.test(line)) offenders.push(`${rel}:${i + 1} school`);
        if (checkPage && asksSixMonths(line))
          offenders.push(`${rel}:${i + 1} six months`);
      });
    }
    expect(files.length).toBeGreaterThan(1000);
    expect(routes).toBeGreaterThan(20);
    expect(offenders).toEqual([]);
  });
  it.each([
    "The 3 years count from the first KITAS and are broken only by an exit-only permit (EPO) or a deportation.",
    "I 3 anni si contano dal primo KITAS e si interrompono solo con un EPO o un'espulsione.",
    "Tiga tahun dihitung sejak KITAS pertama dan hanya terputus oleh EPO atau deportasi.",
    "Les 3 années ne sont interrompues que par un EPO ou une expulsion.",
    "3 года считаются с первого KITAS и прерываются только EPO или депортацией.",
  ])("catches years that only an EPO or a deportation breaks: %s", (line) => {
    expect(brokenOnlyBy(line)).toBe(true);
  });
  it.each([
    "**Why:** KITAP applications require 3 years of evidence.",
    "**Perché:** le domande KITAP richiedono 3 anni di prove.",
    "**Mengapa:** Permohonan KITAP memerlukan bukti selama 3 tahun.",
    "**Pourquoi :** Les demandes de KITAP exigent 3 années de preuves.",
    "**Почему:** Для заявления на KITAP требуется 3 года доказательств.",
  ])("catches 3 years of evidence asked of everyone: %s", (line) => {
    expect(everyApplication.test(line)).toBe(true);
  });
  it.each([
    "The connection is broken only by a power cut.",
    "KITAP applications require 3 passport photos.",
  ])("spares another subject: %s", (line) => {
    expect(brokenOnlyBy(line) || everyApplication.test(line)).toBe(false);
  });
  it.each([
    "Whether an E33 holder can move to ITAP/KITAP is not settled in public regulation.",
    "- **Assume a conversion to KITAP** - whether E33 time counts is not settled",
    "Se un titolare di E33 possa passare al KITAP non è fissato da una norma pubblica.",
    "Belum ada pengaturan publik mengenai apakah pemegang E33 dapat beralih ke KITAP.",
    "Savoir si un titulaire d’E33 peut passer au KITAP n’est pas fixé par un texte public.",
  ])("catches a rule called unsettled: %s", (line) => {
    expect(notSettled(line)).toBe(true);
  });
  it.each([
    "**KITAP impact**: **May reset KITAP clock** (changing from work visa to investment visa).",
    "Some conversions reset your KITAP eligibility clock.",
    "**KITAP impact**: Resets clock (category change).",
    "**Dampak KITAP**: Kemungkinan mengatur ulang hitungan (berpindah kategori).",
    "**Impatto sul KITAP**: Probabilmente azzera il conteggio (cambio di categoria).",
    "**Impact sur le KITAP** : **Peut réinitialiser l'horloge du KITAP**",
    "**Влияние на KITAP**: Вероятно, сбрасывает отсчет (смена категории).",
    "A conversion restarts the count from zero for the KITAP.",
  ])("catches a count that a conversion resets: %s", (line) => {
    expect(resetsTheCount(line)).toBe(true);
  });
  it("spares the question to the office", () => {
    expect(
      resetsTheCount(
        "Ask the immigration office before you convert whether the count starts again.",
      ),
    ).toBe(false);
  });
  it("spares the rule itself", () => {
    expect(
      notSettled(
        "The rules name the second home among the activities for which a KITAS can become a KITAP.",
      ),
    ).toBe(false);
  });
  it("the long rule is complete and no article keeps the two sentences", () => {
    const offenders: string[] = [];
    let rules = 0;
    for (const rel of files)
      linesOf(rel).forEach((line, i) => {
        if (brokenOnlyBy(line)) offenders.push(`${rel}:${i + 1} only`);
        if (everyApplication.test(line))
          offenders.push(`${rel}:${i + 1} evidence of everyone`);
        if (!longRule.test(line)) return;
        rules += 1;
        if (!marriageRules.test(line))
          offenders.push(`${rel}:${i + 1} art. 179(3) and (4)`);
      });
    expect(offenders).toEqual([]);
    expect(rules).toBeGreaterThanOrEqual(20); // four guides, five languages
  });
  it("no article gives the 3-year wait to every KITAS holder", () => {
    const offenders: string[] = [];
    for (const rel of files) {
      const lines = linesOf(rel);
      lines.forEach((line, i) => {
        if (promisesToEveryone(lines, i))
          offenders.push(`${rel}:${i + 1} 3 years for every KITAS`);
        if (resetsTheCount(line))
          offenders.push(`${rel}:${i + 1} resets the count`);
        if (notSettled(line)) offenders.push(`${rel}:${i + 1} not settled`);
      });
    }
    expect(offenders).toEqual([]);
  });

  // The service pages print these answers, and their structured data repeats them.
  it("the service pages follow the same rule", () => {
    const lines = fs
      .readFileSync(
        path.join(process.cwd(), "src/data/services_data.ts"),
        "utf8",
      )
      .split("\n");
    const offenders = lines.flatMap((line, i) =>
      promisesToEveryone(lines, i) ||
      resetsTheCount(line) ||
      notSettled(line) ||
      missesException(lines, i)
        ? [`services_data.ts:${i + 1}`]
        : [],
    );
    expect(offenders).toEqual([]);
  });
});
