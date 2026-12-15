import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type Locale = "en" | "id" | "it" | "fr" | "ru";
type Sample = { locale: Locale; text: string };

// Sources of record: UUPA (UU 5/1960) arts. 21(1) and 26(2), and
// Investment Law (UU 25/2007) art. 33. Hak Milik is reserved to Indonesian
// citizens. A direct or indirect transfer to a foreigner is void by law and
// the land falls to the State. A nominee agreement or statement for PT shares
// held for and in the name of another person is prohibited and void by law.
const articles = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const wrongClaims = [
  /nominee[^.\n]{0,140}not (?:explicitly|expressly|strictly) (?:prohibited|banned|forbidden)/iu,
  /nominee[^.\n]{0,140}tidak dilarang secara eksplisit/iu,
  /nominee[^.\n]{0,100}non (?:siano )?esplicitamente vietat/iu,
  /nominee (?:shareholding|arrangements?|structures?)[^.\n]{0,40}(?:is|are|remains?) (?:a )?(?:legal )?gr[ae]y (?:zone|area)/iu,
  /kepemilikan saham nominee[^.\n]{0,60}area abu-abu secara hukum/iu,
  /(?:2023|two thousand (?:and )?twenty-three)\s+Land Law|Land Law[^.\n]{0,40}(?:2023|two thousand (?:and )?twenty-three)/iu,
  /Undang-Undang Pertanahan[^.\n]{0,40}(?:2023|dua ribu dua puluh tiga)/iu,
  /(?:Land Law|legge (?:sui terreni|fondiaria))[^.\n]{0,40}(?:2023|duemila(?:ventitr[eé]| ventitr[eé]))/iu,
  /loi sur les terres[^.\n]{0,40}(?:2023|deux mille vingt-trois)/iu,
  /Земельному закону[^.\n]{0,40}(?:2023|две тысячи двадцать (?:три|третьего))/iu,
  /(?:legal structures (?:allow|include)|available instruments include)[^.\n]{0,300}nominee/iu,
  /(?:struktur hukum memungkinkan|instrumen yang tersedia mencakup)[^.\n]{0,300}(?:pengaturan|struktur) nominee/iu,
  /(?:strutture legali disponibili includono|gli strumenti disponibili includono)[^.\n]{0,300}(?:nominee|prestanome)/iu,
  /structures juridiques permettent[^.\n]{0,300}prête-nom/iu,
  /правовых структур позволяют[^.\n]{0,300}номинальн/iu,
  /(?:lock in|mengamankan|assicurarsi)[^.\n]{0,60}(?:nominee structures|struktur nominee|strutture nominee)/iu,
  /Hak Pakai (?:or|atau|o) nominee/iu,
  /(?:grey zone|wilayah abu-abu|zona grigia|zone grise|серой зоне)[^.\n]{0,300}(?:informal nominee|pengaturan nominee|accordi informali di prestanome|montages informels de prête-nom|неформальными номинальными)/iu,
];

const isWrong = (text: string) => wrongClaims.some((rule) => rule.test(text));

const guilty: Sample[] = [
  {
    locale: "en",
    text: "While nominee arrangements are not explicitly prohibited, they carry legal risk.",
  },
  {
    locale: "en",
    text: "The two thousand twenty-three Land Law amendments tightened enforcement.",
  },
  {
    locale: "id",
    text: "Meskipun pengaturan nominee tidak dilarang secara eksplisit, pengaturan tersebut membawa risiko hukum.",
  },
  {
    locale: "id",
    text: "Amandemen Undang-Undang Pertanahan dua ribu dua puluh tiga memperketat penegakan.",
  },
  {
    locale: "it",
    text: "Sebbene gli accordi nominee non siano esplicitamente vietati, comportano un rischio legale.",
  },
  {
    locale: "it",
    text: "Le modifiche alla Land Law duemilaventitré hanno rafforzato l'applicazione.",
  },
  {
    locale: "fr",
    text: "Plusieurs structures juridiques permettent des arrangements de prête-nom juridiquement risqués.",
  },
  {
    locale: "fr",
    text: "Les amendements de la loi sur les terres de deux mille vingt-trois ont resserré l'application.",
  },
  {
    locale: "ru",
    text: "Несколько правовых структур позволяют номинальные соглашения, хотя это юридически рискованно.",
  },
  {
    locale: "ru",
    text: "Поправки к Земельному закону две тысячи двадцать третьего года ужесточили применение.",
  },
];

const innocent: Sample[] = [
  {
    locale: "en",
    text: "Nominee arrangements are explicitly prohibited under Indonesian law.",
  },
  {
    locale: "id",
    text: "Pengaturan nominee atas tanah dilarang dan batal karena hukum.",
  },
  {
    locale: "it",
    text: "Gli accordi nominee sui terreni sono vietati e nulli.",
  },
  {
    locale: "fr",
    text: "Les montages de prête-nom sur des terrains sont interdits et nuls de plein droit.",
  },
  {
    locale: "ru",
    text: "Номинальные схемы владения землёй запрещены и ничтожны.",
  },
];

const targets: [string, string][] = [
  [
    "business/balis-2026-short-term-rental-rules-what-owners-must-do-now.mdx",
    "Nominee arrangements over land are prohibited and void under Indonesian law",
  ],
  [
    "business/balis-2026-short-term-rental-rules-what-owners-must-do-now.id.mdx",
    "Pengaturan nominee atas tanah dilarang dan batal karena hukum menurut hukum Indonesia",
  ],
  [
    "business/balis-2026-short-term-rental-rules-what-owners-must-do-now.it.mdx",
    "Gli accordi nominee sui terreni sono vietati e nulli ai sensi della legge indonesiana",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.mdx",
    "prohibited for foreigners and void under Indonesian land law, with the risk of losing the land",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.id.mdx",
    "dilarang bagi warga asing dan batal karena hukum menurut hukum agraria Indonesia, dengan risiko kehilangan tanah",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.it.mdx",
    "vietata agli stranieri e nulla di diritto secondo la legge agraria indonesiana, con il rischio di perdere il terreno",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.fr.mdx",
    "interdite aux étrangers et nulle de plein droit selon la loi agraire indonésienne, avec le risque de perdre le terrain",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.ru.mdx",
    "запрещена для иностранцев и ничтожна в силу закона согласно земельному законодательству Индонезии, с риском потери земли",
  ],
  [
    "business/bali-business-setup-in-2026-what-every-foreign-entrepreneur-must-know.mdx",
    "any agreement or statement that the shares are held for and in the name of another person is void by law (Investment Law, UU 25/2007, art. 33)",
  ],
  [
    "business/bali-business-setup-in-2026-what-every-foreign-entrepreneur-must-know.id.mdx",
    "perjanjian atau pernyataan bahwa saham dipegang untuk dan atas nama orang lain batal demi hukum (UU Penanaman Modal, UU 25/2007, Pasal 33)",
  ],
  [
    "business/bali-2026-eco-luxury-villas-and-the-new-american-expat-playbook.mdx",
    "Nominee ownership](/business/buying-property-in-bali-as-a-foreigner-whats-legal-whats-not) via an Indonesian entity is not among them: it is prohibited and void under Indonesian law, and the foreign investor risks losing the land",
  ],
  [
    "business/bali-2026-eco-luxury-villas-and-the-new-american-expat-playbook.it.mdx",
    "proprietà tramite prestanome](/business/buying-property-in-bali-as-a-foreigner-whats-legal-whats-not) attraverso un'entità indonesiana non rientra tra queste: è vietata e nulla ai sensi della legge indonesiana, e l'investitore straniero rischia di perdere il terreno",
  ],
  [
    "business/can-foreigners-buy-property-in-bali-in-2025-ultimate-guide.mdx",
    "Nominee arrangements through Indonesian citizens are not among them: they are prohibited and void, and the foreign investor risks losing the land",
  ],
  [
    "business/can-foreigners-buy-property-in-bali-in-2025-ultimate-guide.id.mdx",
    "Pengaturan nominee melalui warga negara Indonesia tidak termasuk di antaranya: dilarang dan batal karena hukum, dan investor asing berisiko kehilangan tanahnya",
  ],
  [
    "business/can-foreigners-buy-property-in-bali-in-2025-ultimate-guide.fr.mdx",
    "Les arrangements de prête-nom par l'intermédiaire de citoyens indonésiens n'en font pas partie : ils sont interdits et nuls de plein droit, et l'investisseur étranger risque de perdre le terrain",
  ],
  [
    "business/can-foreigners-buy-property-in-bali-in-2025-ultimate-guide.ru.mdx",
    "Номинальные соглашения через граждан Индонезии к ним не относятся: они запрещены и ничтожны в силу закона, а иностранный инвестор рискует потерять землю",
  ],
  [
    "business/bali-defies-global-headwinds-with-70-occupancy-and-rising-foreign-investment.mdx",
    "lock in business licensing or PT PMA formations",
  ],
  [
    "business/bali-defies-global-headwinds-with-70-occupancy-and-rising-foreign-investment.id.mdx",
    "mengamankan perizinan usaha atau pembentukan PT PMA",
  ],
  [
    "business/bali-defies-global-headwinds-with-70-occupancy-and-rising-foreign-investment.it.mdx",
    "assicurarsi licenze commerciali o costituzioni di PT PMA",
  ],
  [
    "business/bali-aparthotels-the-only-asset-class-hitting-17-20-returns.mdx",
    "Hak Pakai structures for foreign buyers",
  ],
  [
    "business/bali-aparthotels-the-only-asset-class-hitting-17-20-returns.it.mdx",
    "strutture di Hak Pakai per gli acquirenti stranieri",
  ],
  [
    "business_regulations/legal-500-2026-indonesias-regulatory-landscape-gets-global-benchmark-review.mdx",
    "Nominee structures are not among them: they are prohibited and void",
  ],
  [
    "business_regulations/legal-500-2026-indonesias-regulatory-landscape-gets-global-benchmark-review.id.mdx",
    "Struktur nominee tidak termasuk di dalamnya: dilarang dan batal karena hukum",
  ],
  [
    "business_regulations/legal-500-2026-indonesias-regulatory-landscape-gets-global-benchmark-review.it.mdx",
    "Le strutture con prestanome non rientrano tra questi: sono vietate e nulle",
  ],
  [
    "business/indonesias-60-year-land-law-overhauled-what-every-foreign-investor-must-know.mdx",
    "Nominee arrangements over land are not part of that grey zone: they are prohibited and void",
  ],
  [
    "business/indonesias-60-year-land-law-overhauled-what-every-foreign-investor-must-know.id.mdx",
    "Pengaturan nominee atas tanah bukan bagian dari wilayah abu-abu itu: dilarang dan batal karena hukum",
  ],
  [
    "business/indonesias-60-year-land-law-overhauled-what-every-foreign-investor-must-know.it.mdx",
    "Gli accordi di prestanome sui terreni non fanno parte di quella zona grigia: sono vietati e nulli",
  ],
  [
    "business/indonesias-60-year-land-law-overhauled-what-every-foreign-investor-must-know.fr.mdx",
    "Les montages de prête-nom sur des terrains ne font pas partie de cette zone grise : ils sont interdits et nuls de plein droit",
  ],
  [
    "business/indonesias-60-year-land-law-overhauled-what-every-foreign-investor-must-know.ru.mdx",
    "Номинальные схемы владения землёй не входят в эту серую зону: они запрещены и ничтожны",
  ],
];

const files = (
  fs.readdirSync(articles, { recursive: true }) as string[]
).filter((name) => name.endsWith(".mdx"));

describe("land and nominee claims follow the UUPA and Investment Law", () => {
  it.each(guilty)("rejects $locale guilt: $text", ({ text }) => {
    expect(isWrong(text)).toBe(true);
  });

  it.each(innocent)("spares $locale innocence: $text", ({ text }) => {
    expect(isWrong(text)).toBe(false);
  });

  it.each(targets)("%s carries the reviewed correction", (name, expected) => {
    const raw = fs.readFileSync(path.join(articles, name), "utf8");
    expect(raw).toContain(expected);
    expect(raw.split("\n").filter(isWrong)).toEqual([]);
  });

  it("scans the whole article corpus in all locales", () => {
    const hits = files.flatMap((name) =>
      fs
        .readFileSync(path.join(articles, name), "utf8")
        .split("\n")
        .filter(isWrong)
        .map((line, index) => `${name}:${index + 1}: ${line.slice(0, 180)}`),
    );
    expect(hits).toEqual([]);
  });
});
