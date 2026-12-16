import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: Income Tax Law, Pasal 2(3)(a), as amended by UU 6/2023.
// Presence makes an individual a domestic taxpayer only after more than 183
// days within 12 months counted from arrival.
const articlesDir = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const families: [string, string[]][] = [
  [
    "business/kbli-2025-legal-accounting-tax-advisory-bali-2026",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "business/retiring-in-bali-2026-what-foreign-buyers-must-know-before-they-sign",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "digital-nomad/freelancing-legally-indonesia",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  ["digital-nomad/remote-work-tax", ["", ".id", ".it", ".fr", ".ru"]],
  [
    "immigration/e31b-spouse-dependent-kitas-guide",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/golden-visa-case-studies-indonesia",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/golden-visa-investment-vehicles",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/indonesia-tax-for-expats-who-owes-what-in-2026",
    ["", ".id", ".it"],
  ],
  [
    "immigration/kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life",
    ["", ".id", ".it"],
  ],
  [
    "immigration/kitas-for-digital-nomads-reality",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/kitas-transfer-change-sponsor",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/kitas-upgrade-downgrade-conversion",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/stm-exit-reentry-permit-guide",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/zero-tax-countries-are-temptingbut-indonesia-has-rules-of-its-own",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/digital-nomads-in-bali-face-2026-insurance-blind-spots",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now",
    [".id", ".it"],
  ],
  [
    "tax-legal/indonesia-tax-2024-what-every-expat-and-investor-must-know-now",
    [".id", ".it"],
  ],
  [
    "tax-legal/irish-expats-in-bali-skip-the-crowds-build-a-real-life",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/southeast-asias-digital-nomad-visa-race-who-wins-in-2026",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/indonesias-tax-filing-amnesty-fails-to-move-the-compliance-needle",
    ["", ".id", ".it"],
  ],
  ["tax/double-tax-agreement-claiming-benefits", ["", ".id", ".it"]],
  ["tax/freelancer-tax-guide", ["", ".id", ".it"]],
  ["tax/indonesia-tax-guide-for-foreigners", ["", ".id", ".it"]],
  ["tax/indonesia-zero-tax-foreign-income-2026", ["", ".id", ".it"]],
  ["tax/pph-21-expat-guide", ["", ".id", ".it"]],
  ["tax/pph-26-foreign-withholding-tax", ["", ".id", ".it"]],
  ["tax/tax-planning-expats", ["", ".id", ".it"]],
  ["tax/tax-residency-indonesia", ["", ".id", ".it"]],
  ["tech/blockchain-crypto-indonesia-2026", ["", ".id", ".it", ".fr", ".ru"]],
];

const targets = families.flatMap(([family, locales]) =>
  locales.map((locale) => `${family}${locale}.mdx`),
);

const names183 = /(?<![\d.])183(?![\d])/u;
const wrongFrame = new RegExp(
  [
    "183\\+",
    "calendar year|fiscal year|per year|annually|/year|a year(?![\\p{L}])",
    "across the year",
    "année civile|jours/an|par an(?![\\p{L}])|sur l[’']année",
    "anno solare|giorni/anno|all'anno|nell'arco dell'anno",
    "tahun kalender|tahun kalendar|per tahun|hari/tahun|selama satu tahun|dalam satu tahun",
    "календарном году|в году(?![\\p{L}])|в год(?![\\p{L}])|дней/год|за год(?![\\p{L}])",
    "(?<![\\p{L}])(?:or more|atau lebih|ou plus|o più|или более)",
  ].join("|"),
  "iu",
);
const thresholdFloor = new RegExp(
  [
    "183 (?:days|hari|giorni|jours|дн\\p{L}+) (?:this|each|every|in a) year|183 jours et plus|183 jours (?:cette|dans l[’']) ?année",
    "183 giorni (?:l[’']anno|in un anno|nell[’']anno|quest[’']anno)(?! (?:d[’']imposta|fiscale))|183 hari (?:dalam )?(?:setahun|tahun ini)|183 дн\\p{L}+ (?:в этом году|в течение года)",
    "183 days per year|183 hari per tahun|183 giorni all[’']anno|183 jours par an|183 дн\\p{L}+ в год",
    "(?:at least|minimal|setidaknya|almeno|au moins|не менее)\\s+183|>=\\s*183",
    "(?<!(?:more than|lebih dari|più di|oltre|plus de|более) )183 (?:days|hari|giorni|jours|дн\\p{L}+) =",
    "(?:triggers? at|after|after staying|dopo|soggiornato|scatta a|si attiva a|setelah|tinggal(?: selama)?|après|после) 183",
  ].join("|"),
  "iu",
);
// Calendar window; on this corpus it hits only the six lines of B3 and B4.
const calendarWindow =
  /183 (?:days|hari|giorni)[^.|]{0,30}(?:\b(?:in|pada|nel) 20\d\d|year 1\b|pada tahun pertama|nel primo anno)/iu;
const remoteWorkResidentCheck =
  /label: "(?:More than 183 days|Plus de 183 jours|Более 183 дней)", next: "resident-check"/u;
const e31bTaxList =
  /^- (?:For a foreign national|Bagi warga negara asing|Per uno straniero|Pour un ressortissant étranger|Для иностранца)/u;
const nonresidentFloor =
  /(?:less than 183 days in (?:any )?12 months|kurang dari 183 hari dalam (?:periode )?12 bulan|meno di 183 giorni (?:in 12 mesi|in (?:un qualsiasi )?periodo di 12 mesi))/iu;
const wrongOrder =
  /(?:183 days in any 12-month period in Indonesia|183 hari dalam periode 12 bulan mana pun di Indonesia|183 giorni in un qualsiasi periodo di 12 mesi in Indonesia)/iu;
const staleAuthority = /UU 36\/2008, Pasal 2\(3\)\(a\)/u;
const frenchFutureAfterSi = /si vos séjours dépasseront/iu;
const outsideCount =
  /(?:183 days outside Indonesia|183 hari di luar Indonesia|183 giorni fuori dall['’]Indonesia|183 jours en dehors d['’]Indonésie|183 дн\p{L}+ за пределами Индонезии)/iu;
const badExampleWindow =
  /(?:October 1, 2024[^.]{0,80}September 30, 2026|1 Oktober 2024[^.]{0,80}30 September 2026|1° ottobre 2024[^.]{0,80}30 settembre 2026)/iu;
const standaloneYearWindow =
  /(?:Days in Indonesia This Year|Jours en Indonésie cette année|Дни в Индонезии в этом году|How long in Indonesia this year|Combien de temps avez-vous passé en Indonésie cette année|Как долго вы находились в Индонезии в этом году|for the current fiscal year|untuk tahun fiskal saat ini|per l['’]anno fiscale corrente)/iu;
const fileSpecificWrong = new Map<string, RegExp[]>([
  [
    "business/retiring-in-bali-2026-what-foreign-buyers-must-know-before-they-sign.fr.mdx",
    [frenchFutureAfterSi],
  ],
  ...["", ".id", ".it", ".fr", ".ru"].flatMap(
    (locale): [string, RegExp[]][] => [
      [
        `digital-nomad/freelancing-legally-indonesia${locale}.mdx`,
        [standaloneYearWindow],
      ],
      [
        `digital-nomad/remote-work-tax${locale}.mdx`,
        [standaloneYearWindow, remoteWorkResidentCheck],
      ],
      [
        `immigration/e31b-spouse-dependent-kitas-guide${locale}.mdx`,
        [outsideCount, e31bTaxList],
      ],
      [
        `immigration/kitas-transfer-change-sponsor${locale}.mdx`,
        [staleAuthority],
      ],
    ],
  ),
  ...["", ".id", ".it"].flatMap((locale): [string, RegExp[]][] => [
    [
      `immigration/zero-tax-countries-are-temptingbut-indonesia-has-rules-of-its-own${locale}.mdx`,
      [standaloneYearWindow],
    ],
    [`tax/indonesia-tax-guide-for-foreigners${locale}.mdx`, [badExampleWindow]],
    [`tax/pph-26-foreign-withholding-tax${locale}.mdx`, [nonresidentFloor]],
    [`tax/double-tax-agreement-claiming-benefits${locale}.mdx`, [wrongOrder]],
    [
      `tax-legal/indonesias-tax-filing-amnesty-fails-to-move-the-compliance-needle${locale}.mdx`,
      [wrongOrder],
    ],
  ]),
]);
const supplemental183 = [thresholdFloor, calendarWindow];
const taxYear =
  /tax year|année fiscale|anno fiscale|tahun pajak|налоговом году/iu;
const intention =
  /intend|intention|bermaksud|niat|intende|intenzione|entend|намерен/iu;
const filingCadence =
  /annual(?:ly)? (?:SPT|tax return|filing)|file an annual SPT|lapor SPT tahunan|dichiarazione[^.]{0,20}annuale|déclaration fiscale annuelle|ежегодн\p{L}* [^.]{0,20}декларац/iu;
const negatedYear =
  /(?:not|never|rather than)[^.]{0,25}(?:calendar|fiscal|tax)[ -]year|non (?:coincide|segue)[^.]{0,15}anno|tidak mengikuti tahun|bukan tahun|pas (?:l['’])?ann[ée]e|не календарн/iu;

const wrongSentence = (sentence: string) => {
  if (/placeholder=/iu.test(sentence)) return false;
  return (
    names183.test(sentence) &&
    !negatedYear.test(sentence) &&
    ((wrongFrame.test(sentence) && !filingCadence.test(sentence)) ||
      supplemental183.some((pattern) => pattern.test(sentence)) ||
      (taxYear.test(sentence) && !intention.test(sentence)))
  );
};

const sentences = (raw: string) => {
  const result: string[] = [];
  for (const line of raw.split("\n")) {
    let start = 0;
    const boundary = /[.!?](?:["'’”\)\]}]*)?(?=\s+[\p{Lu}\d_*`"']|$)/gu;
    for (const match of line.matchAll(boundary)) {
      const end = (match.index ?? 0) + match[0].length;
      result.push(line.slice(start, end));
      start = end;
    }
    if (start < line.length) result.push(line.slice(start));
  }
  return result.filter(Boolean);
};

const twelve = "(?:12|twelve|dua belas|dodici|douze|двенадцат)";
const openWindow = new RegExp(
  [
    `(?:any|rolling|consecutive)[^.|]{0,20}${twelve}(?:[- ](?:month|consecutive|rolling))`,
    `${twelve} bulan (?:mana ?pun|apa ?pun|bergulir|berjalan|berturut)`,
    `(?:qualsiasi|qualunque|mobile)[^.|]{0,20}${twelve} mesi|${twelve} mesi (?:consecutivi|mobili)`,
    `${twelve} mois (?:quelconque|glissant|consécutif)|(?:glissante|quelconque|toute période) de ${twelve} mois`,
    `(?:люб|скользящ)[^.|]{0,20}${twelve}\\p{L}*[- ]`,
  ].join("|"),
  "iu",
);
const treatyCondition =
  /(?:employee|karyawan|dipendente|salarié|сотрудник)[^.]{0,60}(?:at most|tidak lebih dari|al massimo|pas plus de|не более) 183/iu;
// The number 183 or 184, or days counted in Indonesia without naming the number.
const countsDays =
  /(?<![\d.])18[34](?!\d)|(?:days|hari|giorni|jours|дней)[^.|]{0,60}(?:Indonesia|Indonésie|Индонези)/iu;
const windowWithoutArrival = (sentence: string) =>
  countsDays.test(sentence) &&
  openWindow.test(sentence) &&
  !treatyCondition.test(sentence);

const wrongClaims = (raw: string) => sentences(raw).filter(wrongSentence);

// The intention to reside counts only for a person who is in Indonesia in the tax
// year (PER-23/PJ/2025 art. 3 letter a no. 3): planning to move is not enough.
const intentionAlone =
  /\b(?:live|lives|living) (?:here|in Indonesia),? (?:or )?(?:you |who |they )?intend(?:s|ing)? to reside|bertempat tinggal di (?:sini|Indonesia),? (?:atau )?berniat|\b(?:viv|abit)\p{L}+ (?:qui|in Indonesia),? (?:o )?(?:se |che )?inten\p{L}+ risiedere|(?:habite|vive)\p{L}* (?:ici|en Indonésie),? (?:ou )?(?:s['’]il a |ont |avez )?l['’]intention|жив\p{L}+ (?:здесь|в Индонезии),? (?:или )?намерен|\bresidence or (?:the |an )?inten(?:t|tion) to reside|tempat tinggal atau niat (?:untuk )?(?:bertempat tinggal|menetap)|\bresidenza o l['’]intenzione di risiedere|\brésidence ou l['’]intention d(?:e |['’]y )résider|проживани\p{L} или намерени\p{L} проживать/iu;

const allArticles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const absolute = path.join(dir, entry.name);
    if (entry.isDirectory()) return allArticles(absolute);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [absolute] : [];
  });

const detectorCases: [string, RegExp, string, string][] = [
  [
    "threshold/en",
    thresholdFloor,
    "Tax residency triggers at 183 days.",
    "Tax residency starts after more than 183 days.",
  ],
  [
    "threshold/id",
    thresholdFloor,
    "Residensi pajak berlaku setelah 183 hari.",
    "Residensi pajak berlaku setelah lebih dari 183 hari.",
  ],
  [
    "threshold/it",
    thresholdFloor,
    "La residenza fiscale scatta a 183 giorni.",
    "La residenza fiscale scatta dopo più di 183 giorni.",
  ],
  [
    "threshold/fr",
    thresholdFloor,
    "La résidence fiscale commence après 183 jours.",
    "La résidence fiscale commence après plus de 183 jours.",
  ],
  [
    "threshold/ru",
    thresholdFloor,
    "Резидентство начинается после 183 дней.",
    "Резидентство начинается после более 183 дней.",
  ],
  [
    "threshold/id/tinggal",
    thresholdFloor,
    "Tinggal 183 hari memicu residensi pajak.",
    "Tinggal lebih dari 183 hari memicu residensi pajak.",
  ],
  [
    "calendar/en",
    calendarWindow,
    "May not hit 183 days year 1.",
    "The 12-month count runs on into the next year.",
  ],
  [
    "calendar/id",
    calendarWindow,
    "Mungkin tidak mencapai 183 hari pada tahun pertama.",
    "Hitungan 12 bulan berlanjut ke tahun berikutnya.",
  ],
  [
    "calendar/it",
    calendarWindow,
    "Potrebbe non raggiungere 183 giorni nel primo anno.",
    "Il conteggio su 12 mesi prosegue nell'anno successivo.",
  ],
  [
    "tree/en",
    remoteWorkResidentCheck,
    'label: "More than 183 days", next: "resident-check"',
    'label: "More than 183 days", next: "resident"',
  ],
  [
    "tree/id",
    remoteWorkResidentCheck,
    'label: "More than 183 days", next: "resident-check"',
    'label: "More than 183 days", next: "resident"',
  ],
  [
    "tree/it",
    remoteWorkResidentCheck,
    'label: "More than 183 days", next: "resident-check"',
    'label: "More than 183 days", next: "resident"',
  ],
  [
    "tree/fr",
    remoteWorkResidentCheck,
    'label: "Plus de 183 jours", next: "resident-check"',
    'label: "Plus de 183 jours", next: "resident"',
  ],
  [
    "tree/ru",
    remoteWorkResidentCheck,
    'label: "Более 183 дней", next: "resident-check"',
    'label: "Более 183 дней", next: "resident"',
  ],
  [
    "e31b/en",
    e31bTaxList,
    "- For a foreign national, tax residency depends on presence.",
    "**Tax residency is a separate matter:** for a foreign national, the threshold applies.",
  ],
  [
    "e31b/id",
    e31bTaxList,
    "- Bagi warga negara asing, residensi pajak bergantung pada keberadaan.",
    "**Residensi pajak adalah soal terpisah:** bagi warga negara asing, ambang batasnya berlaku.",
  ],
  [
    "e31b/it",
    e31bTaxList,
    "- Per uno straniero, la residenza fiscale dipende dalla presenza.",
    "**La residenza fiscale è una questione separata:** per uno straniero la soglia si applica.",
  ],
  [
    "e31b/fr",
    e31bTaxList,
    "- Pour un ressortissant étranger, la résidence fiscale dépend de la présence.",
    "**La résidence fiscale est une question distincte :** pour un ressortissant étranger, le seuil s'applique.",
  ],
  [
    "e31b/ru",
    e31bTaxList,
    "- Для иностранца налоговое резидентство зависит от присутствия.",
    "**Налоговое резидентство — отдельный вопрос:** для иностранца применяется порог.",
  ],
  [
    "nonresident/en",
    nonresidentFloor,
    "Non-resident when present less than 183 days in 12 months.",
    "Non-resident when present 183 days or fewer within 12 months counted from arrival.",
  ],
  [
    "nonresident/id",
    nonresidentFloor,
    "Bukan penduduk jika kurang dari 183 hari dalam 12 bulan.",
    "Bukan penduduk jika 183 hari atau kurang dalam jangka waktu 12 bulan sejak kedatangan.",
  ],
  [
    "nonresident/it",
    nonresidentFloor,
    "Non residente se presente meno di 183 giorni in 12 mesi.",
    "Non residente se presente 183 giorni o meno in 12 mesi contati dall’arrivo.",
  ],
  [
    "order/en",
    wrongOrder,
    "more than 183 days in any 12-month period in Indonesia",
    "more than 183 days in Indonesia in any 12-month period",
  ],
  [
    "order/id",
    wrongOrder,
    "lebih dari 183 hari dalam periode 12 bulan mana pun di Indonesia",
    "lebih dari 183 hari di Indonesia dalam periode 12 bulan mana pun",
  ],
  [
    "order/it",
    wrongOrder,
    "più di 183 giorni in un qualsiasi periodo di 12 mesi in Indonesia",
    "più di 183 giorni in Indonesia in un qualsiasi periodo di 12 mesi",
  ],
  [
    "authority/en",
    staleAuthority,
    "Income Tax Law (UU 36/2008, Pasal 2(3)(a)).",
    "Income Tax Law, Pasal 2(3)(a), as amended by UU 6/2023.",
  ],
  [
    "authority/id",
    staleAuthority,
    "UU 36/2008, Pasal 2(3)(a).",
    "UU PPh, Pasal 2(3)(a), sebagaimana diubah dengan UU 6/2023.",
  ],
  [
    "authority/it",
    staleAuthority,
    "Legge fiscale (UU 36/2008, Pasal 2(3)(a)).",
    "Legge fiscale, Pasal 2(3)(a), modificata da UU 6/2023.",
  ],
  [
    "authority/fr",
    staleAuthority,
    "Loi fiscale (UU 36/2008, Pasal 2(3)(a)).",
    "Loi fiscale, Pasal 2(3)(a), modifiée par UU 6/2023.",
  ],
  [
    "authority/ru",
    staleAuthority,
    "Закон (UU 36/2008, Pasal 2(3)(a)).",
    "Закон, Pasal 2(3)(a), в редакции UU 6/2023.",
  ],
  [
    "grammar/fr",
    frenchFutureAfterSi,
    "si vos séjours dépasseront 183 jours",
    "si vos séjours dépassent 183 jours",
  ],
  [
    "outside/en",
    outsideCount,
    "Do not exceed 183 days outside Indonesia.",
    "Spend more than 183 days in Indonesia.",
  ],
  [
    "outside/id",
    outsideCount,
    "Jangan melebihi 183 hari di luar Indonesia.",
    "Berada lebih dari 183 hari di Indonesia.",
  ],
  [
    "outside/it",
    outsideCount,
    "Non superare 183 giorni fuori dall'Indonesia.",
    "Essere presenti più di 183 giorni in Indonesia.",
  ],
  [
    "outside/fr",
    outsideCount,
    "Ne dépassez pas 183 jours en dehors d'Indonésie.",
    "Soyez présent plus de 183 jours en Indonésie.",
  ],
  [
    "outside/ru",
    outsideCount,
    "Не превышайте 183 дня за пределами Индонезии.",
    "Находитесь более 183 дней в Индонезии.",
  ],
  [
    "example/en",
    badExampleWindow,
    "Count from October 1, 2024 to September 30, 2026.",
    "Count from October 1, 2024 to September 30, 2025.",
  ],
  [
    "example/id",
    badExampleWindow,
    "Hitung dari 1 Oktober 2024 hingga 30 September 2026.",
    "Hitung dari 1 Oktober 2024 hingga 30 September 2025.",
  ],
  [
    "example/it",
    badExampleWindow,
    "Conta dal 1° ottobre 2024 al 30 settembre 2026.",
    "Conta dal 1° ottobre 2024 al 30 settembre 2025.",
  ],
  [
    "window/en",
    standaloneYearWindow,
    "Days in Indonesia This Year",
    "Days in Indonesia within 12 Months of Your Arrival",
  ],
  [
    "window/id",
    standaloneYearWindow,
    "Hitung kehadiran untuk tahun fiskal saat ini",
    "Hitung kehadiran dalam jangka waktu 12 bulan sejak kedatangan",
  ],
  [
    "window/it",
    standaloneYearWindow,
    "Calcola la presenza per l'anno fiscale corrente",
    "Calcola la presenza in 12 mesi contati dall’arrivo",
  ],
  [
    "window/fr",
    standaloneYearWindow,
    "Jours en Indonésie cette année",
    "Jours en Indonésie sur 12 mois comptés à partir de l’arrivée",
  ],
  [
    "window/ru",
    standaloneYearWindow,
    "Дни в Индонезии в этом году",
    "Дни в Индонезии в течение 12 месяцев с даты прибытия",
  ],
];

describe("tax residence starts after more than 183 days within 12 months counted from arrival", () => {
  it.each(detectorCases)(
    "%s detector distinguishes guilty and innocent wording",
    (_name, detector, guilty, innocent) => {
      expect(detector.test(guilty)).toBe(true);
      expect(detector.test(innocent)).toBe(false);
    },
  );

  it.each([
    [
      "en",
      "Do I become resident if I stay 183+ days per year?",
      "Do I become resident after more than 183 days within 12 months counted from arrival?",
    ],
    [
      "id",
      "Apakah saya menjadi residen setelah 183 hari per tahun?",
      "Apakah saya menjadi residen setelah lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan?",
    ],
    [
      "it",
      "Divento residente dopo 183 giorni all'anno?",
      "Divento residente dopo più di 183 giorni in 12 mesi contati dall’arrivo?",
    ],
    [
      "fr",
      "Devient-on résident après 183 jours par an ?",
      "Devient-on résident après plus de 183 jours sur 12 mois comptés à partir de l’arrivée ?",
    ],
    [
      "ru",
      "Становлюсь ли я резидентом после 183 дней в год?",
      "Становлюсь ли я резидентом после более 183 дней в течение 12 месяцев с даты прибытия?",
    ],
  ])("checks wrong and correct %s questions", (_locale, guilty, innocent) => {
    expect(wrongSentence(guilty)).toBe(true);
    expect(wrongSentence(innocent)).toBe(false);
  });

  it.each([
    [
      "en",
      "More than 183 days in a calendar year creates residency.",
      "More than 183 days within 12 months counted from arrival, not in a calendar year, creates residency.",
    ],
    [
      "id",
      "Lebih dari 183 hari dalam tahun kalender menciptakan residensi.",
      "Lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan; tidak mengikuti tahun kalender.",
    ],
    [
      "it",
      "Più di 183 giorni nell'anno solare creano la residenza.",
      "Più di 183 giorni in 12 mesi contati dall’arrivo; il conteggio non segue l'anno solare.",
    ],
    [
      "fr",
      "Plus de 183 jours dans l'année civile créent la résidence.",
      "Plus de 183 jours sur 12 mois comptés à partir de l’arrivée, pas l'année civile.",
    ],
    [
      "ru",
      "Более 183 дней в календарном году создают резидентство.",
      "Более 183 дней в течение 12 месяцев с даты прибытия, не календарного года.",
    ],
  ])(
    "spares an explicit %s annual-window negation",
    (_locale, guilty, innocent) => {
      expect(wrongSentence(guilty)).toBe(true);
      expect(wrongSentence(innocent)).toBe(false);
    },
  );

  it.each([
    [
      "en",
      "More than 183 days per year; file an annual SPT.",
      "More than 183 days within 12 months counted from arrival; file an annual SPT once per year.",
    ],
    [
      "id",
      "Lebih dari 183 hari per tahun; lapor SPT tahunan.",
      "Lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan; lapor SPT tahunan.",
    ],
    [
      "it",
      "Più di 183 giorni all'anno; presenta la dichiarazione annuale.",
      "Più di 183 giorni in 12 mesi contati dall’arrivo; presenta la dichiarazione annuale.",
    ],
    [
      "fr",
      "Plus de 183 jours par an; déclaration fiscale annuelle.",
      "Plus de 183 jours sur 12 mois comptés à partir de l’arrivée; déclaration fiscale annuelle.",
    ],
    [
      "ru",
      "Более 183 дней в год; ежегодная декларация.",
      "Более 183 дней в течение 12 месяцев с даты прибытия; ежегодная декларация.",
    ],
  ])(
    "separates wrong %s thresholds from filing cadence",
    (_locale, guilty, innocent) => {
      expect(wrongSentence(guilty)).toBe(true);
      expect(wrongSentence(innocent)).toBe(false);
    },
  );

  it.each([
    ["en", "Present 183+ days in a calendar year"],
    ["id", "Lebih dari 183 hari per tahun"],
    ["it", "183 giorni o più in un anno solare"],
    ["fr", "183 jours ou plus par an"],
    ["ru", "183+ дней в календарном году"],
  ])("rejects the wrong %s framing", (_locale, sample) => {
    expect(wrongSentence(sample)).toBe(true);
  });

  it.each([
    ["en", "more than 183 days within 12 months counted from arrival"],
    ["id", "lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan"],
    ["it", "più di 183 giorni in 12 mesi contati dall’arrivo"],
    ["fr", "plus de 183 jours sur 12 mois comptés à partir de l’arrivée"],
    ["ru", "более 183 дней в течение 12 месяцев с даты прибытия"],
  ])("spares the correct %s framing", (_locale, sample) => {
    expect(wrongSentence(sample)).toBe(false);
  });

  it.each(targets)(
    "%s contains no wrong threshold or annual window",
    (file) => {
      const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
      const specific = fileSpecificWrong.get(file) ?? [];
      const hits = [
        ...wrongClaims(raw),
        ...sentences(raw).filter((sentence) =>
          specific.some((pattern) => pattern.test(sentence)),
        ),
      ];
      expect(hits).toEqual([]);
    },
  );

  it.each([
    "More than 183 days in any 12-month period makes you a resident.",
    "Day 184 within any rolling 12 months crosses it.",
    "Lebih dari 183 hari dalam periode 12 bulan mana pun.",
    "Più di 183 giorni in un qualsiasi periodo mobile di 12 mesi.",
    "Plus de 183 jours sur une période glissante de 12 mois.",
    "Более 183 дней в любом скользящем 12-месячном периоде.",
    'question: "How many days in Indonesia in any 12-month period?",',
    'question: "Combien de jours avez-vous passés en Indonésie sur une période de 12 mois quelconque ?",',
    'question: "Сколько дней вы провели в Индонезии в течение любого 12-месячного периода?",',
    "Hitung hari kehadiran fisik Anda di Indonesia dalam periode 12 bulan mana pun.",
    "Superando i 183 giorni in qualsiasi periodo di dodici mesi.",
  ])("rejects a 12-month window without the arrival: %s", (sample) => {
    expect(windowWithoutArrival(sample)).toBe(true);
  });
  it.each([
    "More than 183 days within 12 months counted from arrival in Indonesia.",
    "Lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan.",
    "The employee spends at most 183 days in Indonesia in any 12-month period.",
    "Le salarié ne séjourne pas plus de 183 jours en Indonésie au cours de toute période de 12 mois.",
    "The permit can be renewed in any 12-month period.",
    "Spend 330 full days in a foreign country in any 12-month period.",
    "How many days have you spent in Indonesia in the 12 months counted from your arrival?",
  ])(
    "spares the window from arrival and the treaty condition: %s",
    (sample) => {
      expect(windowWithoutArrival(sample)).toBe(false);
    },
  );
  it.each([
    "You are a tax resident if you live here, intend to reside, or stay more than 183 days.",
    "Living here, or intending to reside, does too, even with fewer days.",
    "Foreign individuals who live in Indonesia, who intend to reside, or who are present more than 183 days",
    "jika bertempat tinggal di sini, berniat untuk bertempat tinggal, atau tinggal lebih dari 183 hari",
    "chi vive qui, intende risiedere o resta più di 183 giorni",
    "uno straniero è residente se vive qui, se intende risiedere o se passa più di 183 giorni",
    "s'il habite ici, s'il a l'intention d'y résider ou s'il passe plus de 183 jours",
    "если живёт здесь, намерен проживать или проводит более 183 дней",
    "abiti qui, se intendi risiedere o se resti più di 183 giorni",
    "vous vivez ici, avez l'intention d'y résider ou restez plus de 183 jours",
    "residence or intent to reside can establish it sooner",
    "tempat tinggal atau niat untuk menetap dapat menetapkannya lebih awal",
    "la residenza o l'intenzione di risiedere possono anticiparla",
    "la résidence ou l’intention de résider peuvent établir la résidence fiscale plus tôt",
    "проживание или намерение проживать могут установить резидентство раньше",
  ])("catches an intention without the presence: %s", (sample) => {
    expect(intentionAlone.test(sample)).toBe(true);
  });
  it.each([
    "if you live here, if you are here in the tax year with the intention to reside, or if you stay more than 183 days",
    "jika bertempat tinggal di sini, berada di sini dalam tahun pajak dengan niat untuk bertempat tinggal, atau",
    "se vivi qui, sei qui nell'anno fiscale con l'intenzione di risiedere o resti più di 183 giorni",
    "s'il habite ici, s'il est ici pendant l'année fiscale avec l'intention d'y résider ou s'il passe",
    "если вы живёте здесь, находитесь здесь в налоговом году с намерением проживать или находитесь более 183 дней",
    "et vivre ici, ou être ici pendant l’année fiscale avec l’intention d’y résider, peut établir la résidence fiscale plus tôt",
    "through the residence test or the intention test",
  ])("spares the full test: %s", (sample) => {
    expect(intentionAlone.test(sample)).toBe(false);
  });
  it("never gives the intention to reside as enough on its own", () => {
    const hits = allArticles(articlesDir).flatMap((file) =>
      fs
        .readFileSync(file, "utf8")
        .split("\n")
        .filter((line) => intentionAlone.test(line))
        .map(
          (line) =>
            `${path.relative(articlesDir, file)}: ${line.trim().slice(0, 160)}`,
        ),
    );
    expect(hits).toEqual([]);
  });
  it("counts the 12 months from the arrival in every article", () => {
    const hits = allArticles(articlesDir).flatMap((file) =>
      sentences(fs.readFileSync(file, "utf8").replace(/[  ]/gu, " "))
        .filter(windowWithoutArrival)
        .map((s) => `${path.relative(articlesDir, file)}: ${s.trim()}`),
    );
    expect(hits).toEqual([]);
  });

  it("names the regulation that exists, not PMK 18/PJ", () => {
    const hits = allArticles(articlesDir).filter((file) =>
      /PMK[ -]?18[/ -]PJ(?!\w)/iu.test(fs.readFileSync(file, "utf8")),
    );
    expect(hits).toEqual([]);
  });
  it.each(["", ".id", ".it"])(
    "shows an outcome at every end of the tax guide tree%s",
    (locale) => {
      const raw = fs.readFileSync(
        path.join(
          articlesDir,
          `tax/indonesia-tax-guide-for-foreigners${locale}.mdx`,
        ),
        "utf8",
      );
      // DecisionTree reads `description`; a `helpText` is never shown.
      expect(raw).not.toMatch(/helpText:/u);
      const ends = raw.match(/isResult: true/gu)?.length ?? 0;
      expect(ends).toBeGreaterThan(4);
      // DecisionTree renders nothing for a result node without this object.
      expect(raw.match(/isResult: true,\s+result: \{/gu)?.length).toBe(ends);
      const ids = new Set(
        [...raw.matchAll(/^\s+id: "([^"]+)"/gmu)].map((m) => m[1]),
      );
      const targetsOfTree = [...raw.matchAll(/nextNodeId: "([^"]+)"/gu)].map(
        (m) => m[1],
      );
      expect(targetsOfTree.filter((id) => !ids.has(id))).toEqual([]);
    },
  );
  it.each(["", ".id", ".it", ".fr", ".ru"])(
    "sends who lives here or intends to reside to a resident outcome%s",
    (locale) => {
      const raw = fs.readFileSync(
        path.join(articlesDir, `digital-nomad/remote-work-tax${locale}.mdx`),
        "utf8",
      );
      const ids = [...raw.matchAll(/^\s+id: "([^"]+)"/gmu)].map((m) => m[1]);
      const next = [...raw.matchAll(/next: "([^"]+)"/gu)].map((m) => m[1]);
      expect(next).toEqual([
        "lives-here",
        "resident",
        "resident-home",
        "intention",
        "resident-intention",
        "nonresident",
      ]);
      expect(next.filter((id) => !ids.includes(id))).toEqual([]);
    },
  );
  it.each(["", ".id", ".it", ".fr", ".ru"])(
    "asks no minimum of days from who lives here or intends to%s",
    (locale) => {
      const raw = fs.readFileSync(
        path.join(
          articlesDir,
          `digital-nomad/freelancing-legally-indonesia${locale}.mdx`,
        ),
        "utf8",
      );
      expect(raw).toContain('days > 183 || intention === "yes"');
      expect(raw).not.toMatch(/days >= \d+ && intention/u);
    },
  );

  it("finds no wrong framing anywhere in the article corpus", () => {
    const hits = allArticles(articlesDir).flatMap((file) => {
      const relative = path.relative(articlesDir, file);
      return wrongClaims(fs.readFileSync(file, "utf8")).map(
        (sentence) => `${relative}: ${sentence.trim()}`,
      );
    });
    expect(hits).toEqual([]);
  });
});
