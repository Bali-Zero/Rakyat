import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type Locale = "en" | "id" | "it" | "fr" | "ru";
type Sample = { locale: Locale; text: string };
type DetectorCase = {
  rule: RegExp;
  guilty: Sample[];
  innocent: Sample[];
};
type NomineeClaimDetector = {
  rule: RegExp;
  guilty: Sample[];
  innocent: Sample[];
};

// Sources of record: UUPA (UU 5/1960) arts. 21(1) and 26(2), and
// Investment Law (UU 25/2007) art. 33. Hak Milik is reserved to Indonesian
// citizens. A direct or indirect transfer to a foreigner is void by law and
// the land falls to the State. A nominee agreement or statement for PT shares
// held for and in the name of another person is prohibited and void by law.
const articles = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const reviewedDetectors: DetectorCase[] = [
  {
    rule: /titolarità azionaria fiduciaria[^.\n]{0,60}zona grigia/iu,
    guilty: [
      {
        locale: "it",
        text: "La titolarità azionaria fiduciaria resta una zona grigia.",
      },
    ],
    innocent: [
      {
        locale: "it",
        text: "La titolarità azionaria tramite prestanome è vietata e nulla.",
      },
    ],
  },
  {
    rule: /strutture giuridiche consentono[^.\n]{0,300}accordi fiduciari/iu,
    guilty: [
      {
        locale: "it",
        text: "Le strutture giuridiche consentono Hak Pakai e accordi fiduciari.",
      },
    ],
    innocent: [
      {
        locale: "it",
        text: "Le strutture giuridiche consentono Hak Pakai. Gli accordi fiduciari sono vietati e nulli.",
      },
    ],
  },
  {
    rule: /struktur legal yang tersedia termasuk[^.\n]{0,400}pemilik nama/iu,
    guilty: [
      {
        locale: "id",
        text: "Struktur legal yang tersedia termasuk Hak Pakai dan pemilik nama.",
      },
    ],
    innocent: [
      {
        locale: "id",
        text: "Struktur legal yang tersedia termasuk Hak Pakai. Pemilik nama dilarang dan batal karena hukum.",
      },
    ],
  },
  {
    rule: /Hak Pakai (?:or|atau|o) nomi(?:nee|ne)\b/iu,
    guilty: [
      { locale: "en", text: "Hak Pakai or nominee ownership is available." },
      { locale: "id", text: "Hak Pakai atau nominee tersedia." },
      { locale: "it", text: "Hak Pakai o nomine sono disponibili." },
    ],
    innocent: [
      {
        locale: "en",
        text: "Hak Pakai is available; nominee ownership is prohibited and void.",
      },
      {
        locale: "id",
        text: "Hak Pakai tersedia; nominee dilarang dan batal karena hukum.",
      },
      {
        locale: "it",
        text: "Hak Pakai è disponibile; il prestanome è vietato e nullo.",
      },
    ],
  },
  {
    rule: /nominee structures using an Indonesian citizen|struktur penamaan menggunakan warga negara|strutture fiduciarie che utilizzano un cittadino|structures de prête-nom utilisant un citoyen|структуры номинального владения с использованием гражданина/iu,
    guilty: [
      {
        locale: "en",
        text: "Nominee structures using an Indonesian citizen remain available.",
      },
      {
        locale: "id",
        text: "Struktur penamaan menggunakan warga negara Indonesia tetap tersedia.",
      },
      {
        locale: "it",
        text: "Strutture fiduciarie che utilizzano un cittadino indonesiano restano disponibili.",
      },
      {
        locale: "fr",
        text: "Structures de prête-nom utilisant un citoyen indonésien restent disponibles.",
      },
      {
        locale: "ru",
        text: "Структуры номинального владения с использованием гражданина Индонезии остаются доступными.",
      },
    ],
    innocent: [
      {
        locale: "en",
        text: "Nominee structures are prohibited and void.",
      },
      {
        locale: "id",
        text: "Struktur nominee dilarang dan batal karena hukum.",
      },
      {
        locale: "it",
        text: "Le strutture di prestanome sono vietate e nulle.",
      },
      {
        locale: "fr",
        text: "Les structures de prête-nom sont interdites et nulles de plein droit.",
      },
      {
        locale: "ru",
        text: "Номинальные структуры запрещены и ничтожны в силу закона.",
      },
    ],
  },
  {
    rule: /WNI nominee|nominee WNI|номинальный WNI/iu,
    guilty: [
      { locale: "en", text: "A WNI nominee holds the land." },
      { locale: "id", text: "Nominee WNI memegang tanah." },
      { locale: "it", text: "Un WNI nominee detiene il terreno." },
      { locale: "fr", text: "Un nominee WNI détient le terrain." },
      { locale: "ru", text: "Номинальный WNI владеет землёй." },
    ],
    innocent: [
      { locale: "en", text: "A genuine Indonesian owner holds the land." },
      { locale: "id", text: "Pemilik WNI yang sebenarnya memegang tanah." },
      {
        locale: "it",
        text: "Un proprietario indonesiano effettivo detiene il terreno.",
      },
      {
        locale: "fr",
        text: "Un véritable propriétaire indonésien détient le terrain.",
      },
      { locale: "ru", text: "Реальный гражданин Индонезии владеет землёй." },
    ],
  },
  {
    rule: /\*\*(?:If you use nominee|Jika Anda menggunakan nominee|Se si utilizza un prestanome|Si vous utilisez un nominee|Если вы используете номинального владельца)/iu,
    guilty: [
      { locale: "en", text: "**If you use nominee:**" },
      { locale: "id", text: "**Jika Anda menggunakan nominee:**" },
      { locale: "it", text: "**Se si utilizza un prestanome:**" },
      { locale: "fr", text: "**Si vous utilisez un nominee :**" },
      { locale: "ru", text: "**Если вы используете номинального владельца:**" },
    ],
    innocent: [
      { locale: "en", text: "**If you already have a nominee arrangement:**" },
      {
        locale: "id",
        text: "**Jika Anda sudah memiliki pengaturan nominee:**",
      },
      { locale: "it", text: "**Se si ha già un accordo con prestanome:**" },
      {
        locale: "fr",
        text: "**Si vous avez déjà un arrangement de nominee :**",
      },
      {
        locale: "ru",
        text: "**Если у вас уже есть соглашение с номинальным владельцем:**",
      },
    ],
  },
  {
    rule: /can be void if challenged|dapat batal apabila digugat|può essere nullo se contestato|peut être annulé si contesté|может быть аннулировано при оспаривании/iu,
    guilty: [
      { locale: "en", text: "It can be void if challenged." },
      { locale: "id", text: "Dapat batal apabila digugat." },
      { locale: "it", text: "Può essere nullo se contestato." },
      { locale: "fr", text: "Peut être annulé si contesté." },
      { locale: "ru", text: "Может быть аннулировано при оспаривании." },
    ],
    innocent: [
      { locale: "en", text: "It is void by law." },
      { locale: "id", text: "Batal karena hukum." },
      { locale: "it", text: "È nullo di diritto." },
      { locale: "fr", text: "Il est nul de plein droit." },
      { locale: "ru", text: "Оно ничтожно в силу закона." },
    ],
  },
  {
    rule: /nominee arrangements without proper documentation|these structures, when poorly documented|struktur-struktur ini, bila didokumentasikan dengan buruk|queste strutture, quando sono scarsamente documentate/iu,
    guilty: [
      {
        locale: "en",
        text: "Nominee arrangements without proper documentation carry significant risk.",
      },
      {
        locale: "id",
        text: "Struktur-struktur ini, bila didokumentasikan dengan buruk, merugikan pembeli.",
      },
      {
        locale: "it",
        text: "Queste strutture, quando sono scarsamente documentate, espongono gli acquirenti.",
      },
    ],
    innocent: [
      {
        locale: "en",
        text: "Nominee arrangements over land are prohibited and void.",
      },
      {
        locale: "id",
        text: "Pengaturan nominee atas tanah dilarang dan batal karena hukum.",
      },
      {
        locale: "it",
        text: "Gli accordi di prestanome sui terreni sono vietati e nulli.",
      },
    ],
  },
];

const nomineeClaimDetectors: NomineeClaimDetector[] = [
  {
    rule: /(?:courts?[^.\n]{0,120}(?:consistently|repeatedly|almost universally|usually|typically|will not|may not|have ruled|rules?|ruled|held|upheld|refuse|decline|unenforceable)|(?:unenforceable|not enforceable|cannot be legally defended)[^.\n]{0,80}(?:courts?|courtroom)|courtroom[^.\n]{0,80}worth almost nothing|no recourse available through the formal legal system|pengadilan[^.\n]{0,140}(?:secara konsisten|berulang kali|hampir secara universal|mungkin tidak|tidak akan|tidak dapat dipaksakan|telah memutuskan|telah menyatakan|memutuskan|menyatakan|menolak|nilainya hampir nol)|(?:tidak dapat dipaksakan|tidak dapat dilaksanakan|tidak dapat dibela secara hukum)[^.\n]{0,80}pengadilan|tanpa (?:jalan keluar|upaya hukum)[^.\n]{0,100}sistem hukum formal|(?:tribunali?|tribunale)[^.\n]{0,140}(?:costantemente|ripetutamente|quasi universalmente|potrebbero non|non applicheranno|non eseguibili|hanno dichiarato|ha dichiarato|hanno stabilito|ha stabilito|hanno ritenuto|dichiara|non possono essere legalmente difese|vale quasi nulla)|(?:non eseguibili|non possono essere legalmente difese)[^.\n]{0,80}tribunali|senza alcun rimedio disponibile[^.\n]{0,100}sistema giuridico formale|tribunaux?[^.\n]{0,140}(?:syst[eé]matiquement|presque syst[eé]matiquement|peuvent ne pas|n['’]ex[eé]cuteront pas|ont d[eé]clar[eé]|a jug[eé]|d[eé]clare|refusent|non ex[eé]cutoires|ne peuvent pas [eê]tre d[eé]fendus|vaut presque rien)|(?:non ex[eé]cutoires?|ne peuvent pas [eê]tre d[eé]fendus)[^.\n]{0,80}tribunaux|sans recours disponible[^.\n]{0,100}syst[eè]me juridique formel|(?:суды?|суде)[^.\n]{0,160}(?:последовательно|неоднократно|почти всегда|могут не|не исполняют|не подлежат исполнению|призна[eё]т|признавали|постановил|отказываются|не может быть юридически защищена|практически ничего не стоит)|(?:не подлежат исполнению|не может быть юридически защищена)[^.\n]{0,80}судах?|без возможности[^.\n]{0,100}правов(?:ой|ую) систем)/iu,
    guilty: [
      {
        locale: "en",
        text: "Nominee agreements: courts have consistently ruled them unenforceable.",
      },
      {
        locale: "id",
        text: "Perjanjian nominee: pengadilan secara konsisten menyatakannya tidak dapat dilaksanakan.",
      },
      {
        locale: "it",
        text: "Accordi con prestanome: i tribunali li hanno costantemente dichiarati inapplicabili.",
      },
      {
        locale: "fr",
        text: "Accords de prête-nom : les tribunaux les ont systématiquement déclarés inexécutables.",
      },
      {
        locale: "ru",
        text: "Номинальные соглашения: суды последовательно признавали их неисполнимыми.",
      },
    ],
    innocent: [
      {
        locale: "en",
        text: "Nominee land arrangements are prohibited and void by law; the land falls to the State.",
      },
      {
        locale: "id",
        text: "Pengaturan nominee atas tanah dilarang dan batal karena hukum; tanahnya jatuh kepada Negara.",
      },
      {
        locale: "it",
        text: "Gli accordi con prestanome sui terreni sono vietati e nulli di diritto; il terreno passa allo Stato.",
      },
      {
        locale: "fr",
        text: "Les accords de prête-nom fonciers sont interdits et nuls de plein droit ; le terrain revient à l’État.",
      },
      {
        locale: "ru",
        text: "Номинальные соглашения в отношении земли запрещены и ничтожны в силу закона; земля переходит государству.",
      },
    ],
  },
  {
    rule: /(?:enforcement against the foreign party has increased since 2021|penegakan terhadap pihak asing telah meningkat sejak 2021|applicazione delle norme nei confronti della parte straniera [èe] aumentata dal 2021|application des r[eè]gles [àa] l['’]encontre de la partie [eé]trang[eè]re a augment[eé] depuis 2021|правоприменение в отношении иностранной стороны усилилось с 2021 года)/iu,
    guilty: [
      {
        locale: "en",
        text: "For nominee arrangements, enforcement against the foreign party has increased since 2021.",
      },
      {
        locale: "id",
        text: "Untuk pengaturan nominee, penegakan terhadap pihak asing telah meningkat sejak 2021.",
      },
      {
        locale: "it",
        text: "Per gli accordi con prestanome, l'applicazione delle norme nei confronti della parte straniera è aumentata dal 2021.",
      },
      {
        locale: "fr",
        text: "Pour les accords de prête-nom, l’application des règles à l’encontre de la partie étrangère a augmenté depuis 2021.",
      },
      {
        locale: "ru",
        text: "Для номинальных соглашений правоприменение в отношении иностранной стороны усилилось с 2021 года.",
      },
    ],
    innocent: [
      {
        locale: "en",
        text: "A foreigner behind a nominee arrangement risks losing the land.",
      },
      {
        locale: "id",
        text: "Orang asing di balik pengaturan nominee berisiko kehilangan tanahnya.",
      },
      {
        locale: "it",
        text: "Lo straniero dietro un accordo con prestanome rischia di perdere il terreno.",
      },
      {
        locale: "fr",
        text: "L’étranger derrière un accord de prête-nom risque de perdre le terrain.",
      },
      {
        locale: "ru",
        text: "Иностранец, стоящий за номинальным соглашением, рискует потерять землю.",
      },
    ],
  },
];

const nomineeMention =
  /nominee|penjamin|penama|penunjukan|fiduciari|prestanome|prête-nom|mandataire|\bnomina\b|nominativi|\bnomination\b|номинал/iu;
const nomineeClaimExceptionFamilies = new Set([
  "business/bali-property-nominee-risks-unverified-85-percent-claim.mdx",
  "business_regulations/pt-pma-vs-nominee-the-math-of-the-bet.mdx",
]);
const isForbiddenNomineeClaim = (text: string) =>
  nomineeMention.test(text) &&
  nomineeClaimDetectors.some(({ rule }) => rule.test(text));

const wrongClaims = [
  /nominee[^.\n]{0,140}not (?:explicitly|expressly|strictly) (?:prohibited|banned|forbidden)/iu,
  /nominee[^.\n]{0,140}tidak dilarang secara eksplisit/iu,
  /nominee[^.\n]{0,100}non (?:siano )?esplicitamente vietat/iu,
  /nominee (?:shareholding|arrangements?|structures?)[^.\n]{0,40}(?:is|are|remains?) (?:a )?(?:legal )?gr[ae]y (?:zone|area)/iu,
  /kepemilikan saham nominee[^.\n]{0,60}area abu-abu secara hukum/iu,
  /(?<!no )(?:2023|two thousand (?:and )?twenty-three)\s+Land Law|Land Law[^.\n]{0,40}(?:2023|two thousand (?:and )?twenty-three)/iu,
  /Undang-Undang Pertanahan[^.\n]{0,40}(?:2023|dua ribu dua puluh tiga)/iu,
  /(?:Land Law|legge (?:sui terreni|fondiaria))[^.\n]{0,40}(?:2023|duemila(?:ventitr[eé]| ventitr[eé]))/iu,
  /loi sur les terres[^.\n]{0,40}(?:2023|deux mille vingt-trois)/iu,
  /Земельному закону[^.\n]{0,40}(?:2023|две тысячи двадцать (?:три|третьего))/iu,
  /(?:legal structures (?:allow|include)|available instruments include)(?![^.\n]*(?:not one of|not among|never a|, non |non rientra|n['’]en fait|tidak termasuk|не относ))[^.\n]{0,300}nominee/iu,
  /(?:struktur hukum memungkinkan|instrumen yang tersedia mencakup)(?![^.\n]*(?:not one of|not among|never a|, non |non rientra|n['’]en fait|tidak termasuk|не относ))[^.\n]{0,300}(?:pengaturan|struktur) nominee/iu,
  /(?:strutture legali disponibili includono|gli strumenti disponibili includono)(?![^.\n]*(?:not one of|not among|never a|, non |non rientra|n['’]en fait|tidak termasuk|не относ))[^.\n]{0,300}(?:nominee|prestanome)/iu,
  /structures juridiques permettent(?![^.\n]*(?:not one of|not among|never a|, non |non rientra|n['’]en fait|tidak termasuk|не относ))[^.\n]{0,300}prête-nom/iu,
  /правовых структур позволяют(?![^.\n]*(?:not one of|not among|never a|, non |non rientra|n['’]en fait|tidak termasuk|не относ))[^.\n]{0,300}номинальн/iu,
  /(?:lock in|mengamankan|assicurarsi)[^.\n]{0,60}(?:nominee structures|struktur nominee|strutture nominee)/iu,
  /Hak Pakai (?:or|atau|o) nominee/iu,
  /(?:grey zone|wilayah abu-abu|zona grigia|zone grise|серой зоне)[^.\n]{0,300}(?:informal nominee|pengaturan nominee|accordi informali di prestanome|montages informels de prête-nom|неформальными номинальными)/iu,
  ...reviewedDetectors.map(({ rule }) => rule),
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
  {
    locale: "en",
    text: "Several legal structures allow foreigners to use property; nominee arrangements are not one of them.",
  },
  {
    locale: "it",
    text: "Gli strumenti disponibili includono Hak Pakai e leasehold, non le strutture con prestanome.",
  },
  {
    locale: "fr",
    text: "Plusieurs structures juridiques permettent l'usage du bien, mais le prête-nom n'en fait pas partie.",
  },
  {
    locale: "en",
    text: "The available instruments include Hak Pakai and leasehold, never a nominee structure.",
  },
  {
    locale: "en",
    text: "There were no 2023 Land Law amendments behind this ban.",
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
  [
    "business/bali-business-setup-in-2026-what-every-foreign-entrepreneur-must-know.it.mdx",
    "qualsiasi accordo o dichiarazione secondo cui le azioni sono detenute per conto e a nome di un'altra persona è nullo di diritto",
  ],
  [
    "business/can-foreigners-buy-property-in-bali-in-2025-ultimate-guide.it.mdx",
    "Gli accordi di prestanome tramite cittadini indonesiani non rientrano tra queste: sono vietati e nulli",
  ],
  [
    "business/bali-aparthotels-the-only-asset-class-hitting-17-20-returns.id.mdx",
    "struktur Hak Pakai bagi pembeli asing",
  ],
  [
    "business/bali-2026-eco-luxury-villas-and-the-new-american-expat-playbook.id.mdx",
    "Kepemilikan nominee](/business/buying-property-in-bali-as-a-foreigner-whats-legal-whats-not) melalui entitas Indonesia tidak termasuk di antaranya: dilarang dan batal karena hukum",
  ],
  [
    "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.mdx",
    "Nominee structures that register an Indonesian citizen as the titleholder are not an alternative: they are prohibited and void",
  ],
  [
    "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.id.mdx",
    "Struktur nominee yang mendaftarkan warga negara Indonesia sebagai pemegang sertifikat bukan alternatif: dilarang dan batal karena hukum",
  ],
  [
    "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.it.mdx",
    "Le strutture di prestanome che registrano un cittadino indonesiano come titolare non sono un'alternativa: sono vietate e nulle",
  ],
  [
    "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.fr.mdx",
    "Les structures de prête-nom qui enregistrent un citoyen indonésien comme titulaire ne sont pas une alternative : elles sont interdites et nulles de plein droit",
  ],
  [
    "business/balis-sub-50k-villa-boom-accessible-luxury-or-due-diligence-trap.ru.mdx",
    "Номинальное владение, при котором владельцем регистрируют гражданина Индонезии, не является альтернативой: оно запрещено и ничтожно в силу закона",
  ],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.mdx",
    "A nominee holding land for a foreigner is prohibited and void, with the risk of losing the land",
  ],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.id.mdx",
    "Nominee yang memegang tanah untuk orang asing dilarang dan batal karena hukum, dengan risiko kehilangan tanah",
  ],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.it.mdx",
    "L'intestazione del terreno a un prestanome per conto di uno straniero è vietata e nulla, con il rischio di perdere il terreno",
  ],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.fr.mdx",
    "La détention du terrain par un prête-nom pour un étranger est interdite et nulle de plein droit, avec le risque de perdre le terrain",
  ],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.ru.mdx",
    "Номинальное владение землёй в интересах иностранца запрещено и ничтожно в силу закона, с риском потери земли",
  ],
  [
    "property/land-ownership-rules.mdx",
    "If you already have a nominee arrangement",
  ],
  [
    "property/land-ownership-rules.id.mdx",
    "Jika Anda sudah memiliki pengaturan nominee",
  ],
  [
    "property/land-ownership-rules.it.mdx",
    "Se si ha già un accordo con prestanome",
  ],
  [
    "property/land-ownership-rules.fr.mdx",
    "Si vous avez déjà un arrangement de nominee",
  ],
  [
    "property/land-ownership-rules.ru.mdx",
    "Если у вас уже есть соглашение с номинальным владельцем",
  ],
  [
    "business/foreign-investor-defrauded-in-pererenan-property-scam-criminal-case-strong.mdx",
    "some buyers turn to nominee arrangements with Indonesian citizens, which are prohibited and void and put the land at risk",
  ],
  [
    "business/foreign-investor-defrauded-in-pererenan-property-scam-criminal-case-strong.id.mdx",
    "sebagian pembeli memakai pengaturan nominee dengan warga negara Indonesia, yang dilarang dan batal karena hukum, dengan risiko kehilangan tanah",
  ],
  [
    "business/foreign-investor-defrauded-in-pererenan-property-scam-criminal-case-strong.it.mdx",
    "alcuni acquirenti ricorrono ad accordi di prestanome con cittadini indonesiani, che sono vietati e nulli e mettono a rischio il terreno",
  ],
  [
    "tax-legal/irish-expats-in-bali-skip-the-crowds-build-a-real-life.mdx",
    "nominee arrangements over land are prohibited and void, and you risk losing the land",
  ],
  [
    "tax-legal/irish-expats-in-bali-skip-the-crowds-build-a-real-life.id.mdx",
    "nominee arrangements over land are prohibited and void, and you risk losing the land",
  ],
  [
    "tax-legal/irish-expats-in-bali-skip-the-crowds-build-a-real-life.it.mdx",
    "nominee arrangements over land are prohibited and void, and you risk losing the land",
  ],
  [
    "immigration/ini-vie-hospitality-launches-seascape-uluwatu-on-balis-clifftop-coast.mdx",
    "foreign investors seeking leasehold property assets in the area",
  ],
  [
    "immigration/ini-vie-hospitality-launches-seascape-uluwatu-on-balis-clifftop-coast.id.mdx",
    "investor asing yang mencari aset properti hak sewa di area tersebut",
  ],
  [
    "immigration/ini-vie-hospitality-launches-seascape-uluwatu-on-balis-clifftop-coast.it.mdx",
    "investitori stranieri che cercano asset immobiliari con diritto di locazione nell'area",
  ],
  [
    "immigration/lombok-rising-why-indonesias-second-island-is-rewriting-the-expat-playbook.mdx",
    "Land certificates and IMB/PBG permitting require the same rigour",
  ],
  [
    "immigration/lombok-rising-why-indonesias-second-island-is-rewriting-the-expat-playbook.id.mdx",
    "Sertifikat tanah dan perizinan IMB/PBG memerlukan ketelitian yang sama",
  ],
  [
    "immigration/lombok-rising-why-indonesias-second-island-is-rewriting-the-expat-playbook.it.mdx",
    "I certificati fondiari e le autorizzazioni IMB/PBG richiedono qui lo stesso rigore",
  ],
  [
    "immigration/lombok-rising-why-indonesias-second-island-is-rewriting-the-expat-playbook.fr.mdx",
    "Les certificats fonciers et les autorisations IMB/PBG exigent ici la même rigueur",
  ],
  [
    "immigration/lombok-rising-why-indonesias-second-island-is-rewriting-the-expat-playbook.ru.mdx",
    "Земельные сертификаты и разрешения IMB/PBG требуют здесь такой же тщательности",
  ],
  [
    "business_regulations/indonesia-us-banking-data-pact-what-ojks-new-stance-means-for-your-money.mdx",
    "holdings through local entities or PT PMAs should",
  ],
  [
    "business_regulations/indonesia-us-banking-data-pact-what-ojks-new-stance-means-for-your-money.id.mdx",
    "kepemilikan melalui entitas lokal atau PT PMA harus",
  ],
  [
    "business_regulations/indonesia-us-banking-data-pact-what-ojks-new-stance-means-for-your-money.it.mdx",
    "partecipazioni tramite entità locali o PT PMA dovrebbero",
  ],
  [
    "business_regulations/rupiah-eyes-rp20400-per-dollar-as-global-pressures-mount.mdx",
    "holding property on a leasehold",
  ],
  [
    "business_regulations/rupiah-eyes-rp20400-per-dollar-as-global-pressures-mount.id.mdx",
    "memegang properti dengan hak sewa",
  ],
  [
    "business_regulations/rupiah-eyes-rp20400-per-dollar-as-global-pressures-mount.it.mdx",
    "detengano immobili in leasehold",
  ],
  [
    "immigration/indonesias-expat-service-market-what-jakarta-rivals-offer-vs-bali-zero.mdx",
    "Bali-specific leasehold structures, which carry distinct legal considerations",
  ],
  [
    "immigration/indonesias-expat-service-market-what-jakarta-rivals-offer-vs-bali-zero.id.mdx",
    "struktur sewa spesifik Bali, yang membawa pertimbangan hukum tersendiri",
  ],
  [
    "immigration/indonesias-expat-service-market-what-jakarta-rivals-offer-vs-bali-zero.it.mdx",
    "strutture di locazione specifiche per Bali, che comportano considerazioni legali distinte",
  ],
  [
    "immigration/bali-opens-new-dining-frontiers-march-2026s-restaurant-wave.mdx",
    "a nominee arrangement is not an alternative, because it is prohibited and void (UU 25/2007, art. 33)",
  ],
  [
    "immigration/bali-opens-new-dining-frontiers-march-2026s-restaurant-wave.id.mdx",
    "pengaturan nominee bukan alternatif karena dilarang dan batal demi hukum (UU 25/2007, Pasal 33)",
  ],
  [
    "immigration/bali-opens-new-dining-frontiers-march-2026s-restaurant-wave.it.mdx",
    "un accordo con prestanome non è un'alternativa, perché è vietato e nullo (UU 25/2007, art. 33)",
  ],
];

const files = (
  fs.readdirSync(articles, { recursive: true }) as string[]
).filter((name) => name.endsWith(".mdx"));
const targetNames = new Set(targets.map(([name]) => name));
const articleFamily = (name: string) =>
  name.replace(/\.(?:id|it|fr|ru)\.mdx$/u, ".mdx");
const articleLocale = (name: string): Locale => {
  if (name.endsWith(".id.mdx")) return "id";
  if (name.endsWith(".it.mdx")) return "it";
  if (name.endsWith(".fr.mdx")) return "fr";
  if (name.endsWith(".ru.mdx")) return "ru";
  return "en";
};
const courtPracticeTargetFamilies = new Set([
  "business/foreign-property-ownership-in-indonesia-what-the-law-actually-allows.mdx",
  "business/the-truth-about-foreign-property-ownership-in-indonesia.mdx",
  "business/the-nominee-trap-how-10000-bali-investors-paid-for-land-they-never-legally-owned.mdx",
  "business/buying-a-bali-villa-in-2026-the-legal-structures-that-work-and-the-traps-that-dont.mdx",
  "business/balis-r600k-dream-homes-what-the-leasehold-fine-print-really-means.mdx",
  "immigration/leasehold-or-freehold-in-bali-what-foreign-buyers-must-know-in-2026.mdx",
  "property/land-ownership-rules.mdx",
  "property/property-disputes-indonesia.mdx",
  "property/title-insurance-indonesia.mdx",
  "tax-legal/bali-long-term-rentals-the-tax-traps-landlords-and-tenants-ignore.mdx",
]);
const landRiskByLocale: Record<Locale, string> = {
  en: "The foreigner risks losing the land",
  id: "Warga asing berisiko kehilangan tanahnya",
  it: "Lo straniero rischia di perdere il terreno",
  fr: "L'étranger risque de perdre le terrain",
  ru: "Иностранец рискует потерять землю",
};
const canonicalRiskByLocale: Record<Locale, string> = {
  en: "A foreign investor behind such a structure risks losing the land",
  id: "Investor asing di balik struktur semacam itu berisiko kehilangan tanahnya",
  it: "Lo straniero dietro una simile struttura rischia di perdere il terreno",
  fr: "L’étranger derrière une telle structure risque de perdre le terrain",
  ru: "Иностранец, стоящий за такой структурой, рискует потерять землю",
};

describe("land and nominee claims follow the UUPA and Investment Law", () => {
  reviewedDetectors.forEach((detector, index) => {
    it.each(detector.guilty)(
      `rejects detector ${index + 1} $locale guilt: $text`,
      ({ text }) => {
        expect(detector.rule.test(text)).toBe(true);
      },
    );

    it.each(detector.innocent)(
      `spares detector ${index + 1} $locale innocence: $text`,
      ({ text }) => {
        expect(detector.rule.test(text)).toBe(false);
      },
    );
  });

  nomineeClaimDetectors.forEach((detector, index) => {
    it.each(detector.guilty)(
      `rejects nominee claim detector ${index + 1} $locale guilt: $text`,
      ({ text }) => {
        expect(isForbiddenNomineeClaim(text)).toBe(true);
      },
    );

    it.each(detector.innocent)(
      `spares nominee claim detector ${index + 1} $locale innocence: $text`,
      ({ text }) => {
        expect(isForbiddenNomineeClaim(text)).toBe(false);
      },
    );
  });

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

  it("targets every existing locale twin of each corrected family", () => {
    const targetFamilies = new Set([...targetNames].map(articleFamily));
    const missingTwins = files.filter(
      (name) =>
        targetFamilies.has(articleFamily(name)) && !targetNames.has(name),
    );

    expect(targetNames.size).toBe(targets.length);
    expect(missingTwins).toEqual([]);
  });

  it("makes every requested locale file carry the court-practice correction", () => {
    const requestedFiles = files.filter((name) =>
      courtPracticeTargetFamilies.has(articleFamily(name)),
    );
    const failures = requestedFiles.flatMap((name) => {
      const raw = fs.readFileSync(path.join(articles, name), "utf8");
      const family = articleFamily(name);
      const hasForbiddenClaim = raw
        .split("\n")
        .some((line) => isForbiddenNomineeClaim(line));
      const hasLandRisk = raw.includes(landRiskByLocale[articleLocale(name)]);
      const hasCanonicalRisk = raw.includes(
        canonicalRiskByLocale[articleLocale(name)],
      );
      const corrected =
        family === "property/land-ownership-rules.mdx"
          ? hasLandRisk
          : family ===
              "business/balis-r600k-dream-homes-what-the-leasehold-fine-print-really-means.mdx"
            ? hasCanonicalRisk
            : !hasForbiddenClaim;

      return corrected ? [] : [name];
    });

    expect(requestedFiles).toHaveLength(44);
    expect(failures).toEqual([]);
  });

  it("tells a nominee's foreign buyer what the law says, not what courts do", () => {
    const beyondTheLaw =
      /no legal recourse|set a precedent for unwinding|before enforcement actions make|tidak memiliki upaya hukum|menjadi preseden untuk membatalkan|senza alcun ricorso legale|precedente per lo smantellamento/iu;
    expect(
      beyondTheLaw.test(
        "Courts recognize the registered owner, leaving foreigners with no legal recourse.",
      ),
    ).toBe(true);
    expect(
      beyondTheLaw.test(
        "The transfer is void by law and the land falls to the State.",
      ),
    ).toBe(false);
    const hits = [...targetNames].filter((name) =>
      beyondTheLaw.test(fs.readFileSync(path.join(articles, name), "utf8")),
    );
    expect(hits).toEqual([]);
  });

  it("scans the whole article corpus in all locales", () => {
    const hits = files.flatMap((name) =>
      fs
        .readFileSync(path.join(articles, name), "utf8")
        .split("\n")
        .flatMap((line, index) =>
          isWrong(line) ? [`${name}:${index + 1}: ${line.slice(0, 180)}`] : [],
        ),
    );
    expect(hits).toEqual([]);
  });

  it("keeps nominee claims about court practice and increased enforcement out of every locale", () => {
    const hits = files.flatMap((name) => {
      if (nomineeClaimExceptionFamilies.has(articleFamily(name))) return [];

      return fs
        .readFileSync(path.join(articles, name), "utf8")
        .split("\n")
        .flatMap((line, index) =>
          isForbiddenNomineeClaim(line)
            ? [`${name}:${index + 1}: ${line.slice(0, 180)}`]
            : [],
        );
    });

    expect(hits).toEqual([]);
  });
});
