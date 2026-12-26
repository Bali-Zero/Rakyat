import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record (read 2026-12-14/15):
// - Overstay fine: UU 6/2011 art. 78 (up to 60 days a "biaya beban" is paid, beyond
//   60 days "Deportasi dan Penangkalan") and the PP 45/2024 PNBP annex, "Biaya Beban":
//   "Melampaui Waktu Tidak Lebih dari 60 Hari ... per hari Rp 1.000.000". So the fine
//   is IDR 1,000,000 per day for up to 60 days; beyond 60 days it is deportation and a
//   re-entry ban. There is no "no cap", no "capped at 5 years' worth", no IDR 500M cap
//   and no 180-day IDR 180M fine. (The IDR 500M / 5 years of art. 122 is the criminal
//   penalty, a different claim.)
// - Re-entry ban (penangkalan): UU 6/2011 art. 102(1) as amended by UU 63/2024 (in force
//   17 October 2024): at most 10 years, extendable by at most 10 years; for life for a
//   foreigner considered capable of disturbing security and public order (art. 102(3)). The old
//   "6 months renewable" is the 2011 text, and "1-5 years" is in no text. The length for
//   each ground is in Permen Imipas 13/2025 art. 18 (in force 16 December 2025): 5 years
//   after a deportation or for an overstay fee not paid, 10 years or life for others.
//   So "5 years" and "10 years" are true, a range or any other number is not.
// - State fee to lift a ban: PP 45/2024 annex, VI.E, sets Rp 90,000,000 per application.
//   PP 30/2026 partially revokes PP 45/2024 only for specified non-immigration services;
//   the immigration section remains in force.
// ARTICLES_TEST_DIR lets a run point at a copy of the content (the RED check on the
// pre-fix files); by default the real articles are scanned.
const articles =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const slugs = [
  "immigration/au-pair-visa-indonesia",
  "immigration/balis-visa-crackdown-reaches-digital-nomads-as-australia-raises-alert",
  "immigration/border-runs-indonesia-reality-check-2026",
  "immigration/business-visit-vs-work-visa-indonesia-guide",
  "immigration/e31b-spouse-dependent-kitas-guide",
  "immigration/foreign-dj-and-dancers-arrested-in-indonesia-for-working-without-proper-permits",
  "immigration/foreign-nationals-busted-in-surabaya-love-scam-syndicate-operation",
  "immigration/germany-national-deported-after-unauthorized-research-in-indonesian-park",
  "immigration/immigration-checks-documents-carry-indonesia",
  "immigration/immigration-fines-penalties-complete",
  "immigration/indonesia-cracks-down-on-tourist-visa-workers-bali-in-the-crosshairs",
  "immigration/indonesia-deports-three-chinese-nationals-for-visa-fraud",
  "immigration/indonesia-immigration-blacklist-guide",
  "immigration/indonesia-tightens-grip-on-influencers-working-on-tourist-visas",
  "immigration/indonesia-tightens-immigration-enforcement-what-april-2026-means-for-expats",
  "immigration/indonesias-dependent-kitas-overhauled-what-spouses-and-families-must-know-in-2025",
  "immigration/indonesias-football-league-tops-se-asia-but-foreign-players-face-strict-visa-rules",
  "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers",
  "immigration/kitas-extension-renewal-guide",
  "immigration/kitas-renewal-denied-common-reasons",
  "immigration/kitas-side-business-freelance",
  "immigration/multiple-kitas-indonesia",
  "immigration/overstay-case-studies-resolution",
  "immigration/thai-restaurant-in-canggu-puts-spotlight-on-fb-foreign-worker-rules",
  "immigration/visa-agent-vs-diy-indonesia",
  "immigration/visa-overstay-penalties-indonesia-guide",
  "immigration/wajib-lapor-reporting-obligations-guide",
  "lifestyle/bali-sets-663m-tourist-target-while-raising-the-bar-for-entry",
  "lifestyle/tougher-citizenship-rules-in-bali-what-tourists-and-expats-need-to-know",
  "tax-legal/bali-cracks-down-social-media-work-on-tourist-visas-risks-deportation",
  "tax-legal/bali-cracks-down-foreign-nationals-caught-in-prostitution-rings-and-investment-fraud",
  "immigration/who-pays-you-decides-whether-youre-legal-in-bali",
];

const yearsW = "(?:years?|yrs?|tahun|thn|anni|ans|лет|года|год)";
const monthsW = "(?:months?|bulan|mesi|mois|месяц\\p{L}*)";
const banEntity =
  "(?:re-?entry|entry ban|\\bbando\\b|\\bban(?:ned|s)?\\b|blacklist|black-list|cekal|daftar hitam|larangan|penangkalan|divieto|lista nera|liste noire|interdiction|запрет|чёрн\\p{L}* списк)";
// A fixed duration said as a rule: ranges of years, "minimum 5 years", six months.
const wrongDuration =
  "(?:\\b[1-9]\\s*(?:[-–]|to|à|a|hingga|sampai|до|по)\\s*(?:5|10)\\s*" +
  yearsW +
  "|\\b[0-9]+\\s*[-–]\\s*\\d+\\s*" +
  yearsW +
  "|\\bminimum (?:of )?\\d+ " +
  yearsW +
  "|\\b(?:six|6|enam|sei|шесть)\\s*" +
  monthsW +
  "|\\b[1-4][ -]?" +
  yearsW +
  "[ -]?(?:ban|blacklist|entry ban)|\\b[1-4][ -]year (?:ban|entry ban|blacklist)|\\b(?:ban|banned|blacklist|blacklisted) (?:for )?(?:[1-4]|7) " +
  yearsW +
  ")";
const prisonParen =
  /\((?:[^)\n]*(?:prison|penjara|carcere|prison de|тюрем|jail)[^)\n]*)\)/giu;
const prisonRange =
  /(?:prison|penjara|carcere|imprisonment|тюремное заключение на)\s+(?:de\s+|di\s+|selama\s+)?(?:up to\s+|fino a\s+|hingga\s+)?\d+(?:\s*[-–]\s*\d+)?\s*\p{L}+/giu;
const banWrong = new RegExp(
  `${banEntity}[^\\n]{0,130}?${wrongDuration}|${wrongDuration}[^\\n]{0,80}?${banEntity}|\\b(?:banned|blacklisted) for [1-46-9] ${yearsW}`,
  "iu",
);
const permW =
  /(?:permanent(?:ly|e|es)?|permanen|permanente|постоянн\p{L}*|навсегда|indefinite(?:ly)?|tidak terbatas|indefinit[oa]|indéfinie?|неопредел[её]нн\p{L}*)/iu;
const permBanE = new RegExp(
  banEntity + "|divieti|larangan masuk|чёрн\\p{L}* спис|черн\\p{L}* спис",
  "iu",
);
const permSpare =
  /permanent(?:e|es)?\s+(?:residen|stay)|struct|struttur|struktur|izin tinggal (?:tetap|permanen)|soggiorno permanente|KITAP|resident[ei] permanent|(?:overstay|immigration) record|catatan|registr|запис|102\s*\(3\)/iu;
const permBan = (line: string) =>
  line
    .split(/(?<=[.!?;])\s+|\n/u)
    .some((s) => permW.test(s) && permBanE.test(s) && !permSpare.test(s));
const wordRange = new RegExp(
  "(?:\\bone|\\bsatu|\\buno|\\bune?|одного)\\s+(?:to|hingga|sampai|a|à|до)\\s+(?:five|lima|cinque|cinq|пяти)\\s+" +
    yearsW,
  "iu",
);
const wordRangeBan = (line: string) =>
  line
    .split(/(?<=[.!?;])\s+/u)
    .some((s) => wordRange.test(s) && permBanE.test(s));
// The ban word stands right before the maximum; a prison term does not.
const wordMaxBan = new RegExp(
  "(?:\\bbans?|larangan masuk(?: kembali)?|penangkalan|(?:diviet[oi]|banni|bando)(?: d['’]| di )(?:ingresso|reingresso)|interdictions?(?: d['’]entrée| de retour)?|запрет\\p{L}*(?: на въезд)?)" +
    "\\s+(?:of |selama |de |на срок )?(?:up to (?:five|5)|(?:hingga|paling lama) (?:lima|5)|fino a (?:cinque|5)|(?:pouvant aller )?jusqu['’]à (?:cinq|5)|до (?:пяти|5))\\s+" +
    yearsW,
  "iu",
);
const sponsorLine = /(?:sponsor|parrain|sponsoriz|mensponsori|спонсир)/iu;
const banLine = (line: string) =>
  sponsorLine.test(line)
    ? ""
    : line.replace(prisonParen, "").replace(prisonRange, "");

const overstayWord =
  "(?:overstay|over-stay|dépassement de séjour|sconfinament|превышени\\p{L}* срок|просроч\\p{L}*)";
const criminal =
  /(?:prison|imprison|penjara|pidana|carcere|penale|pénal|тюрьм|лишени|уголов|criminal|art(?:icle|\.)? 122|pasal 122|company|perusahaan|azienda|entreprise|sponsor|working|bekerja|lavorare|travail)/iu;
const capWrong = new RegExp(
  [
    "no (?:maximum |max )?cap\\b",
    "without (?:a )?(?:maximum )?cap\\b",
    "(?:fine|amende|multa|denda|штраф\\p{L}*) (?:does not|doesn't|n'est pas|non|tidak)[^\\n]{0,20}(?:cap|plafonn|tetto|batas|огранич)",
    "capped at 5",
    "plafonné[e]? à 5",
    "tetto massimo pari a 5",
    "dibatasi[^\\n]{0,10}5 tahun",
    "IDR 180(?:,000,000|\\.000\\.000|M\\b| million| juta)",
    "180 (?:million|juta|milioni|millions|млн)",
    "(?:max(?:imum)?|maks(?:imum)?|massimo|максимум|up to|jusqu'à|fino a|hingga|до|cap|plafond|tetto|batas|лимит|лимит\\p{L}*)[^\\n|]{0,40}(?:IDR|Rp)\\s?500(?:[.,]000[.,]000|\\s?M\\b|\\s?(?:million|juta|milioni|millions|млн|jt))",
    "(?:IDR|Rp)\\s?500(?:[.,]000[.,]000|\\s?M\\b|\\s?(?:million|juta|milioni|millions|млн))[^\\n|]{0,20}\\((?:cap|plafond|tetto|batas|лимит)",
    "500 (?:days|jours|giorni|hari|дней)",
  ].join("|"),
  "iu",
);
const overstayCapLine = (line: string) =>
  new RegExp(
    overstayWord + "|per day|/day|per hari|al giorno|par jour|в день",
    "iu",
  ).test(line) &&
  !criminal.test(line) &&
  capWrong.test(line);

const cases = slugs.flatMap((slug) =>
  locales.map((locale) => [slug, locale] as const),
);
// Articles that have no fr/ru twin at all; any other missing file is a failure, so a
// rename or a deleted twin cannot silently take an article out of the scan.
const noTwin = new Set([
  "immigration/who-pays-you-decides-whether-youre-legal-in-bali.fr",
  "immigration/who-pays-you-decides-whether-youre-legal-in-bali.ru",
  "immigration/foreign-nationals-busted-in-surabaya-love-scam-syndicate-operation.fr",
  "immigration/foreign-nationals-busted-in-surabaya-love-scam-syndicate-operation.ru",
  "immigration/germany-national-deported-after-unauthorized-research-in-indonesian-park.fr",
  "immigration/germany-national-deported-after-unauthorized-research-in-indonesian-park.ru",
  "immigration/indonesia-cracks-down-on-tourist-visa-workers-bali-in-the-crosshairs.fr",
  "immigration/indonesia-cracks-down-on-tourist-visa-workers-bali-in-the-crosshairs.ru",
  "immigration/indonesia-tightens-immigration-enforcement-what-april-2026-means-for-expats.fr",
  "immigration/indonesia-tightens-immigration-enforcement-what-april-2026-means-for-expats.ru",
  "immigration/indonesias-dependent-kitas-overhauled-what-spouses-and-families-must-know-in-2025.fr",
  "immigration/indonesias-dependent-kitas-overhauled-what-spouses-and-families-must-know-in-2025.ru",
  "immigration/indonesias-football-league-tops-se-asia-but-foreign-players-face-strict-visa-rules.fr",
  "immigration/indonesias-football-league-tops-se-asia-but-foreign-players-face-strict-visa-rules.ru",
  "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.fr",
  "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.ru",
  "immigration/thai-restaurant-in-canggu-puts-spotlight-on-fb-foreign-worker-rules.fr",
  "immigration/thai-restaurant-in-canggu-puts-spotlight-on-fb-foreign-worker-rules.ru",
  "tax-legal/bali-cracks-down-foreign-nationals-caught-in-prostitution-rings-and-investment-fraud.fr",
  "tax-legal/bali-cracks-down-foreign-nationals-caught-in-prostitution-rings-and-investment-fraud.ru",
  "tax-legal/bali-cracks-down-social-media-work-on-tourist-visas-risks-deportation.fr",
  "tax-legal/bali-cracks-down-social-media-work-on-tourist-visas-risks-deportation.ru",
]);
const read = (slug: string, locale: string) => {
  const file = path.join(articles, `${slug}${locale}.mdx`);
  if (fs.existsSync(file)) return fs.readFileSync(file, "utf8");
  if (noTwin.has(`${slug}${locale}`)) return null;
  throw new Error(`expected article missing: ${slug}${locale}`);
};
const lines = (raw: string) => raw.split("\n");

const permanentBanSamples = [
  [
    "en",
    "Deportees are permanently blacklisted.",
    "A permanent resident may have an immigration record without an entry ban.",
  ],
  [
    "id",
    "Deportasi disertai larangan masuk permanen.",
    "Izin tinggal permanen tidak sama dengan larangan masuk.",
  ],
  [
    "it",
    "L'espulsione comporta un divieto permanente.",
    "Il soggiorno permanente non è un divieto d'ingresso.",
  ],
  [
    "fr",
    "L'expulsion entraîne une interdiction indéfinie.",
    "Le KITAP permanent n'est pas une interdiction d'entrée.",
  ],
  [
    "ru",
    "Депортация влечёт постоянный запрет на въезд.",
    "Постоянный KITAP не является запретом на въезд.",
  ],
] as const;
const wordMaxBanSamples = [
  [
    "en",
    "It can result in detention, deportation, and re-entry bans of up to five years.",
    "Illegal work can bring a re-entry ban and up to five years in prison.",
  ],
  [
    "id",
    "Akibatnya deportasi dan larangan masuk kembali hingga lima tahun.",
    "Akibatnya larangan masuk kembali dan pidana penjara paling lama lima tahun.",
  ],
  [
    "it",
    "Può portare a deportazione e banni di reingresso fino a cinque anni.",
    "Può portare a un divieto d'ingresso e al carcere fino a cinque anni.",
  ],
  [
    "fr",
    "Il risque une interdiction d'entrée jusqu'à cinq ans.",
    "Il risque une interdiction d'entrée et la prison jusqu'à cinq ans.",
  ],
  [
    "ru",
    "Ему грозит запрет на въезд до пяти лет.",
    "Ему грозит запрет на въезд и лишение свободы до пяти лет.",
  ],
  [
    "en",
    "Deportation brings an entry ban of up to 5 years.",
    "Deportation brings an entry ban of up to 10 years.",
  ],
  [
    "id",
    "Deportasi disertai larangan masuk hingga 5 tahun.",
    "Deportasi disertai larangan masuk paling lama 10 tahun.",
  ],
  [
    "it",
    "Segue un divieto di ingresso fino a 5 anni.",
    "Segue un divieto di ingresso fino a 10 anni.",
  ],
  [
    "fr",
    "Il risque une interdiction d'entrée pouvant aller jusqu'à cinq ans.",
    "Il risque une interdiction d'entrée pouvant aller jusqu'à dix ans.",
  ],
  [
    "ru",
    "Следует запрет на въезд до 5 лет.",
    "Следует запрет на въезд до 10 лет.",
  ],
];
const wordRangeBanSamples = [
  [
    "en",
    "Entry bans of one to five years are common.",
    "The course lasts one to five years.",
  ],
  [
    "id",
    "Larangan masuk satu hingga lima tahun sering diterapkan.",
    "Program berlangsung satu hingga lima tahun.",
  ],
  [
    "it",
    "Il divieto d'ingresso dura da uno a cinque anni.",
    "Il corso dura da uno a cinque anni.",
  ],
  [
    "fr",
    "L'interdiction d'entrée dure d'une à cinq ans.",
    "Le programme dure d'une à cinq ans.",
  ],
  [
    "ru",
    "Запрет на въезд действует от одного до пяти лет.",
    "Программа длится от одного до пяти лет.",
  ],
] as const;

describe("a re-entry ban is described by the art. 102 rule, not by fixed years", () => {
  it.each([
    "Deportation carries an automatic re-entry ban of six months to five years.",
    "Penalties include detention, deportation and an immigration blacklist entry of 1-5 years.",
    "Blacklist entry: minimum 5 years",
    "Ban from Indonesia (1-5 years)",
    "Deportation + 2-5 year entry ban",
    "Deported and banned for 3 years.",
    "Larangan masuk 1-5 tahun",
    "Espulso, lista nera da 6 mesi a 5 anni",
    "Interdiction d'entrée en Indonésie pendant 1 à 5 ans",
    "Запрет на въезд в Индонезию сроком от 1 до 5 лет",
    "Entry ban: 6 months to lifetime ban from re-entering Indonesia",
  ])("rejects: %s", (s) => expect(banWrong.test(banLine(s))).toBe(true));
  it.each([
    "The re-entry ban can last up to 10 years, extendable by up to 10 more (Law 6/2011 art. 102 as amended by Law 63/2024).",
    "Larangan masuk kembali paling lama 10 tahun, dapat diperpanjang paling lama 10 tahun.",
    "Re-entry ban (max 10 years, extendable), possible criminal prosecution (prison 1-5 years + fine up to IDR 500 million).",
    "Interdiction de retour, poursuites pénales possibles (prison de 1-5 ans + amende de 500 millions IDR).",
    "Deported and banned for 5 years.",
    "The ban is 5 years after a deportation (Permen Imipas 13/2025 art. 18).",
    "Other grounds bring a 10-year ban.",
    "Larangan masuk berlaku 5 tahun setelah deportasi.",
    "Up to 5 years prison and IDR 500M fine for working without a permit.",
    "The STM exit-reentry permit is valid for 1-12 months.",
    "KITAS validity is 1-2 years, then you can extend.",
    "Appeal timeline: 6-12 months; the ban stays in force meanwhile.",
  ])("spares: %s", (s) => expect(banWrong.test(banLine(s))).toBe(false));

  it.each(permanentBanSamples)(
    "rejects the %s permanent-ban claim and spares its control",
    (_locale, guilty, innocent) => {
      expect(permBan(guilty)).toBe(true);
      expect(permBan(innocent)).toBe(false);
    },
  );
  it.each(wordMaxBanSamples)(
    "rejects the %s written maximum and spares the prison term",
    (_locale, guilty, innocent) => {
      expect(wordMaxBan.test(guilty)).toBe(true);
      expect(wordMaxBan.test(innocent)).toBe(false);
    },
  );
  it.each(cases)("%s%s carries no five-year maximum ban", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter((l) => wordMaxBan.test(l))).toEqual([]);
  });

  it.each(wordRangeBanSamples)(
    "rejects the %s written range and spares its control",
    (_locale, guilty, innocent) => {
      expect(wordRangeBan(guilty)).toBe(true);
      expect(wordRangeBan(innocent)).toBe(false);
    },
  );

  it.each(cases)("%s%s carries no fixed ban duration", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    const hits = lines(raw).filter((l) => banWrong.test(banLine(l)));
    expect(hits).toEqual([]);
  });
  it.each(cases)("%s%s carries no permanent ban", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(permBan)).toEqual([]);
  });
  it.each(cases)("%s%s carries no written 1-5 year ban", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(wordRangeBan)).toEqual([]);
  });
});

describe("the overstay fine is IDR 1,000,000 per day up to 60 days, then deportation", () => {
  it.each([
    "IDR 1,000,000 per day with no maximum cap",
    "Overstay: IDR 1,000,000 per day (capped at 5 years' worth)",
    "| 61+ days | IDR 1,000,000/day | IDR 500,000,000 (cap) | Mandatory deportation |",
    "Overstay IDR 1M/day (max IDR 500M)",
    "Overstay during processing | IDR 1,000,000/day (maximum IDR 500,000,000)",
    "The fine does not cap - 180 days at IDR 1M/day is IDR 180M",
    "L'overstay prevede una multa di Rp 1 milione al giorno (max Rp 500 milioni)",
    "Overstay dikenai denda Rp 1 juta per hari (maks Rp 500 juta)",
    "after 500 days of overstay, the fine stops accumulating",
  ])("rejects: %s", (s) => expect(overstayCapLine(s)).toBe(true));
  it.each([
    "Overstay fine: IDR 1,000,000 per day for up to 60 days (at most IDR 60,000,000), then deportation and a re-entry ban.",
    "Overstay can be treated as a violation subject to up to 5 years imprisonment and/or IDR 500,000,000 fine (art. 122).",
    "Company fine IDR 500M for employing an illegal foreign worker",
    "Sanzioni: multe fino a 500 milioni di IDR per chi lavora senza permesso",
    "Overstay: IDR 1M per day, 30 days = IDR 30,000,000",
  ])("spares: %s", (s) => expect(overstayCapLine(s)).toBe(false));

  it.each(cases)(
    "%s%s states no cap beyond the 60-day fine",
    (slug, locale) => {
      const raw = read(slug, locale);
      if (raw === null) return;
      const hits = lines(raw).filter(overstayCapLine);
      expect(hits).toEqual([]);
    },
  );
});

const lifeWord =
  "(?:permanent|permanen|permanente|постоянн\\p{L}*|lifetime|life|a vita|à vie|seumur hidup|пожизненн\\p{L}*)";
const near = "(?:\\s+\\S+){0,2}\\s+";
const nearBefore = "(?:\\s+\\S+){0,1}\\s+";
const lifeBan = new RegExp(
  "(?:" +
    banEntity +
    ")" +
    near +
    lifeWord +
    "|" +
    lifeWord +
    nearBefore +
    "(?:" +
    banEntity +
    ")",
  "iu",
);
const lifeStrict =
  /(?:for life|lifetime|life ban|\ba vita\b|(?<!\p{L})à vie\b|seumur hidup|пожизненн\p{L}*)/iu;
const art1023 = /102\s*\(3\)/u;
// Since 16 December 2025 Permen Imipas 13/2025 art. 18 names the grounds of each length: 5 years
// after a deportation or for an unpaid charge, 10 years, or life. A line on a life ban names one
// of the two texts, and the regulation never ties life to a deportation or to an overstay.
const lifeSource = /102\s*\(3\)|13\/2025/u;
const narrow =
  "(?:threat|ancaman|minacc|menace|угроз|serious|gravi\\b|graves|berat|тяжёл|тяжел)";
const narrowedLife = new RegExp(
  narrow +
    "[^\\n]{0,80}?" +
    lifeStrict.source +
    "|" +
    lifeStrict.source +
    "[^\\n]{0,80}?" +
    narrow,
  "iu",
);
const deportee =
  "(?:deport\\p{L}*|espuls\\p{L}*|expuls\\p{L}*|депорт\\p{L}*|overstay|dépassement|просроч\\p{L}*|оверсте\\p{L}*)";
const lifeForDeportee = new RegExp(
  deportee +
    "[^\\n.,;:|]{0,60}?" +
    lifeStrict.source +
    "|" +
    lifeStrict.source +
    "[^\\n.,;:|]{0,60}?" +
    deportee,
  "iu",
);
// Art. 18 gives 5 years for the deportation itself: a line that cites the regulation and puts a
// deportation or an overstay next to a life ban says so, whatever punctuation stands between them.
const deporteeWord = new RegExp(deportee, "iu");
const fiveYears = new RegExp(`(?<!\\d)5[\\s-]*${yearsW}`, "iu");
const lifeWithoutTheFive = (line: string) =>
  /13\/2025/u.test(line) &&
  lifeStrict.test(line) &&
  deporteeWord.test(line) &&
  !fiveYears.test(line);
const permanentClosureBlacklist =
  /(?:blacklist|daftar hitam)[^\n]{0,120}(?:closes? Indonesia[^\n]{0,40}permanently|menutup Indonesia[^\n]{0,40}permanen|chiudono l'Indonesia[^\n]{0,40}permanente)/iu;
// A life ban exists only under art. 102(3), whose formula is "a foreigner considered
// capable of disturbing security and public order", and on the grounds of Permen 13/2025
// art. 18 c; it is not a ban for deportees, repeat offenders or "serious cases", and it is
// not a Law 63/2024 invention.
const lifeBanWrong = (line: string) =>
  !/^#{1,6}\s/u.test(line) &&
  ((lifeBan.test(line) && !lifeSource.test(line)) ||
    (lifeStrict.test(line) &&
      !lifeSource.test(line) &&
      /102|63\/2024/u.test(line)) ||
    lifeForDeportee.test(line) ||
    lifeWithoutTheFive(line) ||
    (lifeStrict.test(line) && narrowedLife.test(line)) ||
    permanentClosureBlacklist.test(line));

const thirdCountryTail = new RegExp(
  [
    `\\b10\\s*${yearsW}`,
    "\\b102(?:\\s*\\(\\d\\))?",
    "extendable|dapat diperpanjang|prorog|prolonge|продл",
    lifeStrict.source,
  ].join("|"),
  "iu",
);
const thirdCountrySection = (raw: string) => {
  const start = raw.search(
    /^#### \d+\. .*(?:Third Countries|Negara Ketiga|Paesi terzi|Pays Tiers|третьи страны)/imu,
  );
  if (start < 0) return "";
  const section = raw.slice(start);
  const end = section.search(/^### /mu);
  return end < 0 ? section : section.slice(0, end);
};
const thirdCountryWrong = (line: string) => thirdCountryTail.test(line);

describe("third-country visa applications carry no Indonesian-ban tail", () => {
  it.each([
    "Lying and getting caught = automatic denial + possible re-entry ban (max 10 years)",
    "Lying and getting caught = automatic denial under Law 6/2011 art. 102(1)",
    "Lying and getting caught = automatic denial + extendable re-entry ban",
    "Lying and getting caught = automatic denial + possible lifetime ban",
  ])("rejects: %s", (s) => expect(thirdCountryWrong(s)).toBe(true));
  it("spares the tail-free line", () => {
    expect(
      thirdCountryWrong("Lying and getting caught = automatic denial"),
    ).toBe(false);
  });

  it.each(locales)(
    "blacklist guide%s keeps that section tail-free",
    (locale) => {
      const raw = read(
        "immigration/indonesia-immigration-blacklist-guide",
        locale,
      );
      if (raw === null) return;
      const section = thirdCountrySection(raw);
      expect(section).not.toBe("");
      expect(lines(section).filter(thirdCountryWrong)).toEqual([]);
    },
  );
});

const perDay300 = new RegExp(
  "(?:(?:IDR|Rp)\\s?300(?:[.,\\s]000|\\s?K\\b|\\s?(?:ribu|thousand|mila|mille))|\\b300[.,\\s]000\\s*(?:IDR|Rp)?\\s*(?:per day|/day|per hari|/hari|al giorno|/giorno|par jour|/jour|в день|/день))",
  "iu",
);
const oldDailyFine = (line: string) =>
  perDay300.test(line) && new RegExp(overstayWord, "iu").test(line);

// The law says: up to 60 days a fee per day; beyond 60 days deportation and
// Penangkalan. "Not a bigger fine", "no further fine", a "Max IDR 60M" on a 61+ row
// and a ban tied to an overstay paid under 60 days are inferences the text does not make.
const day60Inference = new RegExp(
  [
    "not a (?:bigger|higher|larger|heavier) fine",
    "no (?:further|more|additional|daily) fine",
    "fine (?:stops|ceases|no longer|does not increase)",
    "pas une amende plus lourde",
    "non una multa più alta",
    "bukan denda yang lebih besar",
    "не больший штраф",
    "а не больший штраф",
  ].join("|"),
  "iu",
);
const row61Cap =
  /^\|\s*(?:61|91)[^|]*\|[^\n]*?(?:max|maks|макс)[a-zа-я.]*\s*(?:IDR\s*|Rp\s*)?60/iu;
const banMaybe = new RegExp(
  [
    "\\bban (?:possible|likely|probable)\\b",
    "\\b(?:possible|likely|probable) ban\\b",
    "risk of (?:a )?ban",
    "interdiction (?:possible|probable)",
    "risque d.interdiction",
    "divieto (?:possibile|probabile)",
    "rischio di divieto",
    "larangan (?:mungkin|kemungkinan)",
    "risiko larangan",
    "возможен запрет",
    "вероятен запрет",
    "риск запрета",
  ].join("|"),
  "iu",
);
const banForPaidShort =
  /^\|[^|]*(?:fines paid|amendes payées|multe pagate|denda dibayar|штрафы оплачены)[^|]*\|/iu;
const minorOverstay =
  /minor overstay|overstay ringan|overstay (?:lieve|minore)|dépassement de séjour mineur|незначительн\p{L}* просроч/iu;
// "Any overstay" covers day 1, so a row or title that opens with it carries no ban or blacklist.
const anyOverstayBan = new RegExp(
  "(?:any overstay|setiap overstay|qualsiasi overstay|tout dépassement(?: de séjour)?|любая просрочка)[^.]*" +
    "(?:black\\s?list|\\bban\\b|cekal|daftar hitam|larangan|lista nera|divieto|liste noire|interdiction|ч[её]рн\\p{L}* список|запрет)",
  "iu",
);
const shortOverstayBan = (line: string) =>
  anyOverstayBan.test(line) ||
  /minor overstay bans|larangan overstay ringan|divieti per overstay minori/iu.test(
    line,
  ) ||
  (/(?:IDR|Rp)\s*12(?:[.,\s]000[.,\s]000|\s*(?:million|juta|milioni|millions|миллион\p{L}*))/iu.test(
    line,
  ) &&
    new RegExp(banEntity, "iu").test(line));
const invents = (line: string) =>
  day60Inference.test(line) ||
  row61Cap.test(line) ||
  (line.startsWith("|") && !art1023.test(line) && banMaybe.test(line)) ||
  banForPaidShort.test(line) ||
  oldDailyFine(line) ||
  lifeBanWrong(line) ||
  /(?:based on|in base alla|selon|sesuai|berdasarkan|исходя из)\s+(?:the\s+)?(?:severity|gravità|gravité|tingkat keparahan|тяжести)/iu.test(
    line,
  );

describe("what the law text does not say is not said: life ban, day 60, old fine, short overstays", () => {
  it.each([
    "Lifetime ban: automatic for deportees",
    "Deportation history: Automatic permanent ban in most cases",
    "Riwayat deportasi: Larangan permanen otomatis dalam sebagian besar kasus",
    "Cronologia di espulsione: divieto permanente automatico",
    "Interdiction permanente automatique dans la plupart des cas",
    "Автоматический постоянный запрет в большинстве случаев",
    "a re-entry ban of up to 10 years, and for life where the foreigner is considered a threat to security and public order (Law 6/2011 art. 102 as amended by Law 63/2024)",
    "Case by case; lifetime ban possible for security threats",
    "A life ban for serious security cases (art. 102(3))",
    "Drug offenses: a life ban",
    "A deportation brings a life ban (Permen Imipas 13/2025 art. 18)",
    "Larangan seumur hidup setelah deportasi (Permen Imipas 13/2025 Pasal 18)",
    "Un divieto a vita dopo un'espulsione (Permen Imipas 13/2025 art. 18)",
    "After a deportation, the ban is for life (Permen Imipas 13/2025 art. 18)",
    "Overstay of more than 60 days: a life ban (Permen Imipas 13/2025 art. 18)",
    "| Deportation | Life ban (Permen Imipas 13/2025 art. 18) |",
    "Setelah deportasi, larangan berlaku seumur hidup (Permen Imipas 13/2025 Pasal 18)",
    "Dopo un'espulsione, il divieto è a vita (Permen Imipas 13/2025 art. 18)",
    "Après une expulsion, l'interdiction est à vie (Permen Imipas 13/2025 art. 18)",
    "После депортации, запрет действует пожизненно (Permen Imipas 13/2025, ст. 18)",
    "Overstay: IDR 300,000 per day (old system)",
    "Denda overstay Rp 300.000 per hari",
    "After day 60 it is deportation, not a bigger fine",
    "Après le 60e jour, c'est la déportation, pas une amende plus lourde",
    "| 61+ days           | IDR 1,000,000/day | Max IDR 60M  | Fine + detention + deportation      |",
    "| 61-90 days | Max 60,000,000 + detention | Detention costs | Deportation + re-entry ban |",
    "| Overstay 1-60 days | Warning only | Ban possible | Ban likely |",
    "| 31-60 days | 31,000,000 - 60,000,000 | $2,015 - $3,900 | Pay fine + immediate exit + risk of ban |",
    "| Minor overstay (under 30 days), fines paid  | Set case by case, max 10 yrs (extendable) |",
    "Immigration decides the actual period case by case, based on the severity of the violation.",
  ])("rejects: %s", (s) => expect(invents(s)).toBe(true));
  it.each([
    "| Foreigner considered capable of disturbing security and public order | Life ban may be imposed (Law 6/2011 art. 102(3)) |",
    "### Can a lawyer remove a life ban under article 102(3)?",
    "- **Drug offenses:** a life ban (Permen Imipas 13/2025 art. 18)",
    "It is 5 years after a deportation, 10 years on other grounds, and for life on grounds such as drugs (Permen Imipas 13/2025 art. 18).",
    "KITAP (permanent residency) holders can extend without a ban.",
    "Overstay fine: IDR 1,000,000 per day for up to 60 days (IDR 60M), then deportation and a re-entry ban.",
    "| 1-60 days | IDR 1,000,000/day | IDR 1M - 60M | Fine + departure |",
    "| 61+ days | - | - | Deportation + re-entry ban |",
    "Deportation history: a re-entry ban can follow a deportation (Law 6/2011 art. 102).",
    "Removal costs IDR 10-50M+ depending on the severity of the violation.",
    "The fee for a 300,000 IDR stamp is unrelated.",
  ])("spares: %s", (s) => expect(invents(s)).toBe(false));

  it.each(cases)("%s%s makes none of those claims", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(invents)).toEqual([]);
  });
});

describe("a short overstay is not assigned a re-entry ban", () => {
  it.each([
    "IDR 12 million fine, re-entry ban",
    "Minor overstay bans have 70%+ success rates",
    "| Any overstay            | Potential immigration blacklist entry                         |",
    "| Setiap overstay        | Kemungkinan masuk daftar cekal imigrasi                        |",
    "| Qualsiasi overstay      | Possibile inserimento nella blacklist dell'immigrazione        |",
    "| Tout dépassement de séjour | Inscription potentielle sur la liste noire de l'immigration |",
    "| Любая просрочка         | Возможное внесение в иммиграционный чёрный список               |",
  ])("rejects: %s", (s) => expect(shortOverstayBan(s)).toBe(true));
  it.each([
    "IDR 12 million fine",
    "| Any overstay | IDR 1,000,000 per day |",
    "Minor overstay fines are paid before departure",
  ])("spares: %s", (s) => expect(shortOverstayBan(s)).toBe(false));

  it.each(cases)("%s%s assigns no ban to a short overstay", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(shortOverstayBan)).toEqual([]);
  });

  it.each(locales)("blacklist guide%s has no minor-overstay case", (locale) => {
    const raw = read(
      "immigration/indonesia-immigration-blacklist-guide",
      locale,
    );
    if (raw === null) return;
    expect(lines(raw).filter((line) => minorOverstay.test(line))).toEqual([]);
  });
});

// The fine in Q5 is IDR 1,000,000 a day for an overstay of "Tidak Lebih dari 60 Hari"; beyond it
// the law gives deportation and a ban, no amount. So an amount on a line about an overstay of
// more than 60 days, a "repeat offender" row with no fine, and "(с продлением)" read as "10 years
// extension included" are claims the source does not hold.
const amountW =
  "(?:(?:IDR|Rp)\\s?(?:60|180)(?:[.,\\s]000[.,\\s]000|\\s?M\\b|\\s?(?:million|juta|milioni|millions|млн|jt))|\\b(?:60|180)[.,\\s]000[.,\\s]000)";
const dayUnit = "(?:days?|jours?|giorni|hari|дн\\p{L}*|день)";
const longOverstay = new RegExp(
  "(?:\\b(?:6[1-9]|[7-9]\\d|\\d{3,})\\s*(?:[-–]\\s*\\d+\\s*)?" +
    dayUnit +
    "|\\b(?:61|91)\\s*\\+)",
  "iu",
);
const amountOnLongOverstay = (line: string) => {
  const parts = line.startsWith("|") ? [line] : line.split(/(?<=[.!?])\s+/u);
  return parts.some(
    (p) => longOverstay.test(p) && new RegExp(amountW, "iu").test(p),
  );
};
const repeatNoFine =
  /^\|\s*(?:repeat offenders?|recidiv\p{L}*|récidiviste|pelanggar berulang|residivis|повторн\p{L}* нарушени\p{L}*)[^|]*\|\s*-\s*\|\s*-\s*\|/iu;
const ruExtensionIncluded =
  /10 лет[^)\n]{0,40}с продлением(?:\s+ещё)?(?:\s+максимум на 10 лет)?\)?/u;
const unsourcedPenaltyClaim = (line: string) =>
  amountOnLongOverstay(line) ||
  repeatNoFine.test(line) ||
  ruExtensionIncluded.test(line);

describe("the overstay text keeps no amount past day 60, no fineless repeat-offender row, no ambiguous extension", () => {
  it.each([
    "| 3    | Overstay confirmed: 180 days                          | IDR 60,000,000 fine calculated (60-day maximum)         |",
    "| 3    | Dépassement de séjour confirmé : 180 jours            | Amende de IDR 60,000,000 calculée (maximum de 60 jours)      |",
    "| 3   | Подтверждена просрочка: 180 дней                     | Рассчитан штраф IDR 60 000 000 (максимум за 60 дней)         |",
    "Viktor stayed 180 days over and the fine came to IDR 60,000,000. He was then detained.",
    "| Repeat offender (any duration) | - | - | Deportation + re-entry ban              |",
    "| Pelanggar berulang (durasi apa pun) | - | - | Deportasi + larangan masuk kembali |",
    "| Повторное нарушение (любая длительность) | - | - | Депортация + запрет на повторный въезд            |",
    "| Серьёзное превышение срока (61+ дней) | Определяется по делу, макс. 10 лет (с продлением) |",
    "Запрет на повторный въезд (до 10 лет, с продлением)",
    "запрет до 10 лет с продлением ещё максимум на 10 лет (Закон 6/2011, ст. 102(1))",
  ])("rejects: %s", (s) => expect(unsourcedPenaltyClaim(s)).toBe(true));
  it.each([
    "| 3    | Overstay confirmed: 180 days                          | Fine calculated |",
    "| 31-60 days | 31,000,000 - 60,000,000 | $2,015 - $3,900 | Pay fine + immediate exit |",
    "A 60-day overstay costs IDR 60,000,000. After 60 days come deportation and a re-entry ban.",
    "**Maximum fine period:** 60 days (IDR 60,000,000 total)",
    "| Repeat offenders        | Criminal prosecution possible                                 |",
    "| Повторное нарушение (вторая депортация) | Определяется по делу, макс. 10 лет (с возможностью продления) |",
    "запрет до 10 лет с возможностью продления ещё максимум на 10 лет (Закон 6/2011, ст. 102(1))",
  ])("spares: %s", (s) => expect(unsourcedPenaltyClaim(s)).toBe(false));

  it.each(cases)("%s%s carries none of those claims", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(unsourcedPenaltyClaim)).toEqual([]);
  });
});

describe("the blacklist guide states the art. 102 rule in every language", () => {
  it.each(locales)(
    "blacklist guide%s names Law 63/2024 and 10 years",
    (locale) => {
      const raw = read(
        "immigration/indonesia-immigration-blacklist-guide",
        locale,
      );
      if (raw === null) return;
      expect(raw).toMatch(/63\/2024/u);
      expect(raw).toMatch(
        new RegExp(
          `\\b10\\s*${yearsW}|\\bdix ans|dieci anni|sepuluh tahun|десят\\p{L}* лет`,
          "iu",
        ),
      );
    },
  );
});

const oldStateFeeAmount =
  "(?:(?:IDR\\s*)?1\\s*[-–]\\s*3\\s*(?:million|juta|milioni|millions|миллион\\p{L}*)(?:\\s*IDR)?)";
const oldStateFeeLabel =
  "(?:government fees?|processing fee|biaya pemerintah|biaya pemrosesan|tasse governative|commissione di elaborazione|frais gouvernementaux|frais de traitement|государственн\\p{L}* сбор\\p{L}*|плата за обработку)";
const oldStateFee = new RegExp(
  `${oldStateFeeLabel}[^\\n]{0,60}${oldStateFeeAmount}`,
  "iu",
);
const removalCostContext =
  "(?:removal|lift(?:ing)?|pencabut\\p{L}*|penghapus\\p{L}*|rimozion\\p{L}*|levée|снят\\p{L}*)";
const oldRemovalCostAmount =
  "(?:(?:IDR\\s*)?10\\s*[-–]\\s*50\\s*(?:M\\b|million\\p{L}*|juta|milioni|millions|миллион\\p{L}*)(?:\\s*IDR)?\\+?)";
const oldRemovalCost = new RegExp(
  `${removalCostContext}[^\\n]{0,150}${oldRemovalCostAmount}`,
  "iu",
);
const stateFee90 = /(?:IDR\s*90(?:[., ]000){2}|90(?:[., ]000){2}\s*IDR)/u;
const oldTotals =
  /(?:budget|anggaran|бюджет)[^\n]{0,20}15\s*[-–]\s*30\s*(?:M\b|million|juta|milioni|миллион)|(?:15\s*[-–]\s*100\+?|15 et 100|total cost|costo totale|total biaya:|coût total|общая стоимость|(?:simple|moderate|complex) case:?\*\*:?\s*IDR)[^\n]{0,40}(?:IDR|million|juta|milioni|millions|миллион)/iu;

const oldTotalSamples = [
  ["en", "Total cost: IDR 52 million", "Lawyer fee: IDR 20-35 million"],
  ["id", "Total biaya: IDR 52 juta", "Biaya pengacara: IDR 20-35 juta"],
  ["it", "Costo totale: IDR 52 milioni", "Onorari: IDR 20-35 milioni"],
  ["fr", "Coût total : 52 millions IDR", "Honoraires : 20-35 millions IDR"],
  ["ru", "Общая стоимость: 52 миллиона IDR", "Гонорар: 20-35 миллионов IDR"],
  ["fr", "Budget : 15-30 millions IDR", "Budget : 90 000 000 IDR"],
  ["en", "Budget: IDR 15-30 million", "Budget: IDR 90,000,000"],
] as const;

const stateFeeSamples = [
  ["en", "Government fees: IDR 1-3 million"],
  ["id", "Biaya pemerintah: IDR 1-3 juta"],
  ["it", "Tasse governative: IDR 1-3 milioni"],
  ["fr", "Frais gouvernementaux : 1-3 millions IDR"],
  ["ru", "Государственные сборы: 1-3 миллиона IDR"],
] as const;
const removalCostSamples = [
  ["en", "Removal costs IDR 10-50M+ depending on the case"],
  ["id", "Pencabutan penangkalan memerlukan biaya IDR 10-50 juta+"],
  ["it", "La rimozione del divieto costa IDR 10-50 milioni+"],
  ["fr", "La levée de l'interdiction coûte 10-50 millions IDR+"],
  ["ru", "Снятие запрета стоит 10-50 миллионов IDR+"],
] as const;
const unrelatedOneToThree = [
  ["en", "Visa application fees lost: IDR 1-3 million"],
  ["en", "Character references: IDR 1-3 million"],
  ["en", "Document preparation: IDR 2-5 million"],
  ["id", "Biaya permohonan visa hilang: IDR 1-3 juta"],
  ["id", "Referensi karakter: IDR 1-3 juta"],
  ["id", "Persiapan dokumen: IDR 2-5 juta"],
  ["it", "Domande di visto perse: IDR 1-3 milioni"],
  ["it", "Referenze caratteriali: IDR 1-3 milioni"],
  ["it", "Preparazione dei documenti: IDR 2-5 milioni"],
  ["fr", "Frais de demande de visa perdus : 1-3 millions IDR"],
  ["fr", "Lettres de référence : 1-3 millions IDR"],
  ["fr", "Préparation des documents : 2-5 millions IDR"],
  ["ru", "Сборы за заявление на визу: 1-3 миллиона IDR"],
  ["ru", "Рекомендательные письма: 1-3 миллиона IDR"],
  ["ru", "Подготовка документов: 2-5 миллионов IDR"],
] as const;
const lawyerFeeSamples = [
  ["en", "Professional legal fees range from IDR 10-50 million"],
  ["id", "Biaya pengacara profesional berkisar IDR 10-50 juta"],
  ["it", "Gli onorari legali variano da IDR 10-50 milioni"],
  ["fr", "Les honoraires d'avocat vont de 10-50 millions IDR"],
  ["ru", "Юридические услуги стоят 10-50 миллионов IDR"],
] as const;

describe("the state fee for lifting a ban follows PP 45/2024 point VI.E", () => {
  it.each(oldTotalSamples)(
    "rejects the old %s total and spares its control",
    (_locale, guilty, innocent) => {
      expect(oldTotals.test(guilty)).toBe(true);
      expect(oldTotals.test(innocent)).toBe(false);
    },
  );
  it.each(stateFeeSamples)("rejects the old %s state fee: %s", (_locale, s) => {
    expect(oldStateFee.test(s)).toBe(true);
  });
  it.each(removalCostSamples)(
    "rejects the understated %s removal total: %s",
    (_locale, s) => {
      expect(oldRemovalCost.test(s)).toBe(true);
    },
  );
  it.each(unrelatedOneToThree)(
    "spares the unrelated %s cost: %s",
    (_locale, s) => {
      expect(oldStateFee.test(s)).toBe(false);
    },
  );
  it.each(lawyerFeeSamples)("spares the %s lawyer fee: %s", (_locale, s) => {
    expect(oldRemovalCost.test(s)).toBe(false);
  });

  it.each(locales)(
    "blacklist guide%s states the conditional state fee",
    (locale) => {
      const raw = read(
        "immigration/indonesia-immigration-blacklist-guide",
        locale,
      )!;
      expect(lines(raw).filter((line) => oldStateFee.test(line))).toEqual([]);
      expect(lines(raw).filter((line) => oldRemovalCost.test(line))).toEqual(
        [],
      );
      expect(lines(raw).filter((line) => oldTotals.test(line))).toEqual([]);
      expect(raw).toMatch(stateFee90);
      expect(raw).toMatch(/PP 45\/2024/u);
      expect(raw).toMatch(/VI\.E/u);
    },
  );
});

// The official elucidation of art. 102(3), the life ban, names counterfeit money, terrorism and
// narcotics as examples of the crimes it covers, so a line about a crime carries no ten-year maximum.
const crimeWord =
  /(?:drug|narko|droga|drogue|stupéfiant|наркот|violent|kekerasan|violenti|насильств|theft|pencurian|furto|\bvol,|краж|sexual|seksual|sessual|sexuelle|сексуал|fraud|penipuan|frode|fraude|мошенн|brib|suap|corruzione|corruption|взяточ|terroris|террор|trafficking|convicted|yang dihukum|condannati|criminal deportation|karena pidana|motivi penali|motif pénal|уголовному делу|\+ (?:prison|penjara|carcere|тюрьм))/iu;
const blacklistStep =
  /^\d+\.\s+(?:blacklist entry|entri daftar hitam|pencatatan daftar hitam|iscrizione nella (?:lista nera|blacklist)|inscription sur (?:la )?liste noire|внесение в ч[её]рный список)/iu;
const tenYearCap =
  /(?:(?:max|maks|massimo|up to|hingga|fino a|jusqu|paling lama|макс|до)[^|\n]{0,12}\b10\s*(?:years?|yrs|tahun|anni|ans|лет)|\b10\s*(?:years?|yrs|tahun|anni|ans|лет)\s*(?:max|maks|massimo|au plus|максимум))/iu;
const banContext = new RegExp(
  banEntity +
    "|case by case|kasus per kasus|caso per caso|cas par cas|в каждом случае",
  "iu",
);
const cappedCrime = (line: string) =>
  !art1023.test(line) &&
  !(lifeSource.test(line) && lifeStrict.test(line)) &&
  (crimeWord.test(line) || blacklistStep.test(line)) &&
  banContext.test(line) &&
  tenYearCap.test(banLine(line));

// Art. 78(3): beyond 60 days the law provides deportation and a ban, not a daily fine and not a choice.
const fineAfter60 =
  /^\|\s*(?:6[1-9]|[7-9]\d|\d{3})\D[^|]*\|[^\n]*\b1[.,\s]000[.,\s]000/u;
const discretionAfter60 =
  /60\+\s*\((?:at discretion|diskresi|a discrezione|à discrétion|по усмотрению)\)/iu;

describe("a crime carries no ten-year maximum: art. 102(3) allows a life ban", () => {
  it.each([
    "- **Drug offenses:** Re-entry ban (max 10 years, extendable) (Indonesia has death penalty for drug trafficking)",
    "- **Pelanggaran narkoba:** Penangkalan (maks. 10 tahun, dapat diperpanjang)",
    "- **Reati di droga:** divieto di reingresso (massimo 10 anni, prorogabile)",
    "- **Infractions liées à la drogue :** Interdiction de retour (maximum 10 ans, prorogeable)",
    "| Infractions liées aux stupéfiants                | Au cas par cas, max 10 ans (prorogeable) |",
    "- **Преступления, связанные с наркотиками:** Запрет на повторный въезд (максимум 10 лет, с возможностью продления)",
    "| Drug-related offenses                       | Set case by case, max 10 yrs (extendable)      |",
    "| Deportasi karena pidana | Kasus per kasus, maks 10 tahun (dapat diperpanjang) |",
    "5. Blacklist entry: re-entry ban, up to 10 years and extendable (Law 6/2011 art. 102 as amended by Law 63/2024)",
    "7. Pencatatan daftar hitam (penangkalan hingga 10 tahun)",
    "- If caught, re-entry ban (max 10 years, extendable) + prison",
    "- **Drug offenses:** a ban of up to 10 years (Permen Imipas 13/2025 art. 18)",
  ])("rejects: %s", (s) => expect(cappedCrime(s)).toBe(true));
  it.each([
    "- **Drug offenses:** Re-entry ban (Indonesia has death penalty for drug trafficking)",
    "| Drug-related offenses                       | Set case by case      |",
    "| Drug possession | Up to 10 years prison |",
    "| Overstay 61-90 days (deportation) | Set case by case, max 10 yrs (extendable) |",
    "Set case by case: up to 10 years, or for life under art. 102(3), for drug crimes",
    "- **Theft:** a ban of up to 10 years, for life if the sentence is longer than 5 years (Permen Imipas 13/2025 art. 18)",
  ])("spares: %s", (s) => expect(cappedCrime(s)).toBe(false));
  it.each([
    "| 61+ days | IDR 1,000,000/day | - | Deportation |",
    "| 90 giorni | IDR 1.000.000 al giorno | Espulsione |",
  ])("rejects a daily fine beyond 60 days: %s", (s) =>
    expect(fineAfter60.test(s)).toBe(true),
  );
  it.each([
    "| 1-60 days | IDR 1,000,000/day | Fine |",
    "| 61+ days | - | Deportation and re-entry ban |",
  ])("spares: %s", (s) => expect(fineAfter60.test(s)).toBe(false));

  it.each(cases)("%s%s caps no crime at ten years", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(lines(raw).filter(cappedCrime)).toEqual([]);
    expect(lines(raw).filter((l) => fineAfter60.test(l))).toEqual([]);
    expect(lines(raw).filter((l) => discretionAfter60.test(l))).toEqual([]);
  });

  // Fraud and sham marriage name their crime in the heading, so the line alone does not show it.
  it.each(["", ".id", ".it", ".fr", ".ru"])(
    "the fraud penalty and the sham-marriage list carry no ten-year maximum%s",
    (locale) => {
      const guide = read(
        "immigration/indonesia-immigration-blacklist-guide",
        locale,
      )!;
      const penalties = lines(guide).filter(
        (l) =>
          /^\*\*(?:Penalty|Sanksi|Sanzione|Pénalité\s?|Наказание):\*\*/u.test(
            l,
          ) && /\b200\b/u.test(l),
      );
      expect(penalties.length).toBeGreaterThan(0);
      expect(penalties.filter((l) => tenYearCap.test(l))).toEqual([]);
      const e31b = read(
        "immigration/e31b-spouse-dependent-kitas-guide",
        locale,
      )!;
      const step = lines(e31b).filter((l) =>
        /^- (?:Blacklist|Daftar hitam|Lista nera|Liste noire|Черный список) \(/u.test(
          l,
        ),
      );
      expect(step.length).toBeGreaterThan(0);
      expect(step.filter((l) => tenYearCap.test(l))).toEqual([]);
    },
  );
});
