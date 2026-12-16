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
  claim: (text: string) => boolean;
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

const courtPractice: RegExp[] = [
  /\b(?:courts?|courtroom|judges?)\b[^.\n]{0,60}?\b(?:(?:consistently|repeatedly|routinely|usually|typically|almost universally|generally|may|can|will) (?:not )?(?:rule|ruled|hold|held|uphold|upheld|find|found|declare|declared|refuse|refused|reject|rejected|enforce|protect|void)|(?:have|has) (?:\w+ )?(?:ruled|held|upheld|found|declared|refused|rejected)(?! on\b)|(?:rules|ruled|declares|declared|refuses|refuse|refused) (?:it|that|the|these|those|to|nominee))\b|\b(?:unenforceable|enforced|defended|struck down)\b[^.\n]{0,8}\b(?:in|by|before) (?:\w+ ){0,2}courts?\b|\bcourtroom\b[^.\n]{0,20}worth almost nothing|no recourse available through the formal legal system|\bcase law\b[^.\n]{0,40}\b(?:is clear|is settled|confirms?|shows?|holds?|treats?)\b/iu,
  /(?:pengadilan|hakim)(?: indonesia)?(?: telah)? (?:secara konsisten|berulang kali|hampir secara universal|hampir selalu|mungkin tidak|tidak akan|biasanya|dapat|telah|menolak|menyatakan(?:nya)?|memutuskan)(?: telah)?(?: (?:menyatakan(?:nya)?|memutuskan|menolak|menegakkan|melindungi)| perjanjian| struktur| pengaturan| bahwa|(?= batal))|(?:tidak dapat|tak dapat) (?:ditegakkan|dipaksakan|dilaksanakan|diberlakukan|dibela secara hukum) di pengadilan|pengadilan indonesia, nilainya hampir nol|tanpa (?:jalan keluar|upaya hukum)[^.\n]{0,60}sistem hukum formal/iu,
  /(?:\btribunal[ei]|\bgiudic[ei])(?: indonesian[oi])? (?:(?:li |lo |le |la )?(?:hanno|ha) (?:costantemente |ripetutamente )?(?:dichiarat|ritenut|stabilit\p{L}* che|annullat|respint)|rifiutano|rifiuta|respinge|respingono|(?:lo |la |li )?dichiara|non applicheranno|potrebbero non|possono dichiarar)|\b(?:non eseguibil[ei]|inapplicabil[ei]|non (?:può|possono) essere (?:legalmente )?dife[ios]\p{L}*)\b[^.\n]{0,12}\b(?:in|nei|dai|davanti ai?) tribunal[ei]|in un tribunale indonesiano, vale quasi nulla|senza alcun rimedio disponibile[^.\n]{0,60}sistema giuridico formale/iu,
  /\b(?:tribuna(?:l|ux)|juges?|cours?)(?: indonésien(?:ne)?s?)? (?:(?:le |la |les |l['’])?(?:ont|a) (?:systématiquement |toujours )?(?:déclaré|jugé|statué que|considéré|annulé|rejeté)|refuse(?:nt)?|(?:le |la |les )?déclare|n['’]exécuter|peuvent (?:ne pas|le déclarer))|(?:inexécutables?|non exécutoires?|pas (?:opposables?|exécutoires?)|ne peuvent pas être défendus légalement)[^.\n]{0,4} devant (?:les?|un)\s*(?:tribuna(?:l|ux)|juges?|$)|dans une cour indonésienne,[^.\n]{0,40} vaut presque rien|sans recours disponible[^.\n]{0,60}système juridique formel/iu,
  /суды?(?: (?:индонезии|последовательно|неоднократно|почти всегда|обычно))* (?:признава|призна(?:ю|[её])т|постанов|отказыва|не исполня|могут не (?:призна|защи|исполн|примен|поддерж)|могут признать)|(?:не подлеж[аи]т исполнению|не может быть юридически защищена)(?: в)?(?: индонезийск\p{L}+)? суд(?:ах|е)|в индонезийском суде она практически ничего не стоит|без возможности обратиться к формальной правовой системе/iu,
];

const increasedEnforcement: RegExp[] = [
  /\b(?:increas\p{L}*|grow\p{L}*|escalat\p{L}*|tighten\p{L}*|intensif\p{L}*)[^.\n]{0,50}\b(?:scrutin\p{L}*|enforcement)|\b(?:enforcement|scrutin\p{L}*)[^.\n]{0,50}\b(?:increas\p{L}*|escalat\p{L}*|tighten\p{L}*|intensif\p{L}*|rising)|with more scrutiny/iu,
  /(?:meningkat\p{L}*|peningkatan|semakin|memperketat|pengetatan)[^.\n]{0,40}(?:pengawasan|penegakan|diperiksa|ditargetkan)|(?:penegakan|pengawasan|pemeriksaan)[^.\n]{0,50}(?:meningkat|diperketat|semakin sering)/iu,
  /(?:intensificat\p{L}*|rafforz\p{L}*|aumentat\p{L}*|maggior\p{L}*|sempre (?:più|maggior\p{L}*))[^.\n]{0,40}(?:controll\p{L}*|scrut\p{L}*|applicazion\p{L}*)|controll\p{L}* sempre maggior\p{L}*|applicazione[^.\n]{0,70}aumentat\p{L}*|controll[io](?!\p{L})[^.\n]{0,50}(?:in aumento|aumentano|si moltiplicano|più frequenti)/iu,
  /(?:surveillance|contrôles?|application|exécution)[^.\n]{0,60}(?:accrue?s?|croissante?s?|renforc\p{L}*|augmenté|intensifi\p{L}*)|(?:intensifi\p{L}*|resserré|renforc\p{L}*)[^.\n]{0,30}(?:contrôles?|application|exécution)|contrôles?(?!\p{L})[^.\n]{0,50}(?:en hausse|augmentent|se multiplient|plus fréquents)/iu,
  /(?:ужесточ\p{L}*|усил\p{L}*|раст\p{L}*)[^.\n]{0,40}(?:контрол\p{L}*|правоприменен\p{L}*|вниман\p{L}*|принудительн\p{L}*|применение законов)|правоприменен\p{L}*[^.\n]{0,50}усил\p{L}*|проверк\p{L}*[^.\n]{0,50}(?:участил|учаща|становится больше|становятся чаще)/iu,
];

const nomineeMention =
  /\bnominees?\b|prestanome|\bnomini\b|accord\p{L}* fiduciari\p{L}*|intestazione fiduciaria|nominativ[oi]\b|tramite nomina\b|prête-nom|nominatifs?(?!\p{L})|\bnommés(?!\p{L})|arrangement de mandataire|structures? de nomination|(?:pengaturan|hubungan|struktur|sebagai) penjamin(?:an)?|penama(?:an)?\b|struktur penunjukan|номинал\p{L}*/iu;
const hasCourtPractice = (text: string) =>
  courtPractice.some((rule) => rule.test(text));
const hasIncreasedEnforcement = (text: string) =>
  increasedEnforcement.some((rule) => rule.test(text));
const isForbiddenCourtPractice = (text: string) =>
  nomineeMention.test(text) && hasCourtPractice(text);
const isForbiddenIncreasedEnforcement = (text: string) =>
  nomineeMention.test(text) && hasIncreasedEnforcement(text);
// UUPA art. 26(2): the land falls to the State. The nominee does not keep it.
const nomineeOwner: RegExp[] = [
  /\bnominees? (?:still |then )?(?:legally owns?|(?:is|remains?|stays?) (?:the )?(?:sole |only |true )?(?:legal|registered legal) owner|holds? the real title)|legal owner of the company and the land is/iu,
  /(?:nominee|penjamin|penama) (?:adalah|tetap(?: menjadi)?|memegang) (?:pemilik (?:sah|hukum|legal)|kepemilikan yang sebenarnya)/iu,
  /terreno (?:resta|rimane) (?:di proprietà )?(?:del|al) (?:cittadino|partner|socio) (?:indonesiano|locale)|(?:nominee|nominativo|prestanome) (?:(?:è|resta|rimane) (?:il |l['’]unico )?(?:legittimo )?proprietario(?: legale| legittimo)?|detiene il titolo reale)/iu,
  /prête-nom (?:est|reste|demeure) (?:le |l['’]unique )?propriétaire l[ée]gal/iu,
  /номинал\p{L}* (?:\p{L}+ )?(?:оста[её]тся|является) (?:\p{L}+ )?(?:законным|юридическим) (?:владельцем|собственником)/iu,
];
// No law read punishes a nominee agreement with a criminal penalty. Four families
// report Bali Regulation 4/2026, whose official text could not be opened: they are
// a declared follow-up.
const regulation42026Families = new Set([
  "business/bali-rice-field-conversion-criminalization-perda-4-2026.mdx",
  "business_regulations/balis-airbnb-era-under-pressure-what-the-2026-rules-mean-for-short-stay-rentals.mdx",
  "property/bali-property-2026-new-laws-reshape-the-market-for-foreign-buyers.mdx",
  "property/property-investment-guide.mdx",
]);
const crime =
  /(?<!\p{L})(?:criminal\p{L}*|prison|jail|pidana|(?:di)?penjara(?:kan)?|penal[ei]|penalmente|carcere|pénal\p{L}*|уголовн\p{L}*|тюрьм\p{L}*)(?!\p{L})/iu;
// A page about a nominee deal that tells the reader to act before the checks come:
// the prediction and the word «nominee» can stand on different lines of a section.
const checksAreComing =
  /\bbefore (?:the )?(?:enforcement|checks?|inspections?|crackdowns?)[^.\n]{0,40}\b(?:escalat|reach|intensif|arriv|com(?:e|es|ing)\b|catch|begin|start|find)|\b(?:do not|don['’]t|rather than|instead of) wait(?:ing)? for (?:an? |the )?(?:enforcement|regulatory trigger|inspection|audit)|(?:jangan|daripada) menunggu (?:tindakan |pemicu )?(?:penegakan|pemeriksaan|regulasi)|non aspettare (?:che )?(?:i controlli|un trigger)|plutôt que d['’]attendre (?:un |une |l['’])?(?:événement d['’]application|contrôle)|не ждите (?:события )?(?:применения|проверк\p{L}*)|\bincreasingly (?:being )?(?:targeted|scrutini[sz]ed|audited|investigated)|sebelum (?:operasi )?(?:penegakan|pemeriksaan)[^.\n]{0,40}(?:diperparah|menjangkau|mencapai|meningkat|diperketat|datang)|semakin (?:sering )?(?:ditargetkan|diincar|diperiksa)|prima che (?:i controlli|l['’]applicazione)[^.\n]{0,40}(?:raggiung|intensific|arriv|inaspr)|sempre più (?:spesso )?(?:presi di mira|controllat)|avant que (?:l['’]application|les contrôles)[^.\n]{0,40}(?:attei|intensif|arriv|renforc)|de plus en plus (?:souvent )?(?:ciblé|contrôlé|visé)|(?:до|прежде чем|раньше,? чем) (?:эскалации|усилени\p{L}*|принудительн\p{L}*|проверк\p{L}*)|вс[её] чаще (?:становятся|попадают|проверя)/iu;
// Advice tied to checks that may come, whatever the verb: a window that will close, a
// notice that will arrive, a wait that costs more.
const waitsForChecks = new RegExp(
  [
    "(?:not|never) remain open|not after the first enforcement|waiting for enforcement|(?:increasing|growing) enforcement risk",
    "tidak akan (?:tetap )?terbuka|bukan setelah pemberitahuan penegakan|menunggu tindakan penegakan|risiko penegakan meningkat",
    "non (?:rimarrà|resterà) aperta|non dopo l['’]arrivo del primo avviso|attendere un['’]azione di controllo|rischio di applicazione crescente",
    "n['’]attendez pas (?:un |une |l['’])?(?:déclencheur|événement|contrôle|application)|ne restera pas ouverte|d['’]attendre le premier avis|attendre que l['’](?:action d['’])?application|risque d['’]application croissant",
    "не ждите (?:регуляторного )?триггера|не останется открыт|ждать первого уведомления|ожидание действий по применению|увеличение риска принудительного",
  ].join("|"),
  "iu",
);
// The same pressure without a date: a chance of being caught, a window, a delay
// that costs more, a campaign that will widen.
const pressesTheReader = new RegExp(
  [
    "era of tolerated|probability of being caught|window to (?:restructure|regulari[sz]e)|the longer such|is a fraction of the cost|now is the time to (?:engage|audit|regulari[sz]e|restructure)|pilot project|wider campaign|(?:risk|posture)[^.\\n]{0,40} materially increased|compounding legal risk|will continue and intensify|enforcement has intensified",
    "era ambiguitas|probabilitas tertangkap|jendela untuk (?:restrukturisasi|regularisasi)|semakin lama pengaturan|hanya sebagian kecil dari biaya|kini adalah waktunya|proyek percontohan|secara material meningkat|risiko hukum berlapis|operasi penegakan[^.\\n]{0,220} semakin intensif|penegakan hukum telah meningkat",
    "era dell['’]ambiguità|probabilità di essere scoperti|finestra per (?:ristrutturare|regolarizzare)|più a lungo durano|è una frazione del costo|è il momento di (?:rivolgersi|regolarizzare)|progetto pilota|aumentato materialmente|rischio legale crescente|si intensificheranno|si è intensificata negli ultimi anni",
    "fenêtre pour (?:restructurer|régulariser)|plus ces arrangements persistent|est une fraction du coût|probabilité d['’]être|projet pilote",
    "чем дольше такие схемы|вероятност\\p{L}* быть|окн\\p{L}* для (?:реструктуризации|легализации)|(?:лишь|только) (?:(?:мал|небольш)\\p{L}+ )?(?:част\\p{L}+|дол\\p{L}+) (?:от )?(?:стоимост|расход|затрат)\\p{L}*|пилотн\\p{L}* проект",
  ].join("|"),
  "iu",
);
// How many people do it, who sells it and how it is watched: no source counts it.
const saysHowCommon = new RegExp(
  [
    "alarmingly common|historically widespread|common but (?:extremely risky|\\*\\*prohibited)|most common risk for foreign buyers|greatest legal risk our clients|quiet fiction|whispered alternative|overwhelming majority of foreign transactions|usually nominee|clearest enforcement signal|subject to immediate audit|simple nominee tax structures is over|many foreign investors hold nominee|not a theoretical risk|not recognise a grace period",
    "masih sangat umum|secara historis praktik ini tersebar luas|lazim terjadi, tetapi|umum dilakukan, tetapi|risiko paling umum bagi pembeli asing|risiko hukum terbesar yang dihadapi klien|wajib diaudit segera|bukan risiko teoretis|sinyal penegakan hukum paling jelas|tidak mengakui masa tenggang",
    "allarmantemente diffusa|storicamente diffusi|comune,? ma (?:estremamente|\\*\\*vietato)|rischio più comune per gli acquirenti stranieri|più grande rischio legale affrontato|soggetti a verifica immediata|alternativa sussurrata|segnale di applicazione più chiaro|non come un rischio teorico|periodo di grazia per la regolarizzazione",
    "alarmamment courante|courant mais (?:extrêmement|\\*\\*interdit)|risque le plus courant pour les acheteurs étrangers|soumises à un audit immédiat",
    "тревожно распростран|распространено, но (?:крайне|\\*\\*запрещено)|распростран[её]нный риск для иностранных покупателей|подлежит немедленной проверке",
  ].join("|"),
  "iu",
);
const nomineeSectionsWithChecks = (raw: string) => {
  let line = 1;
  return raw.split(/^(?=#{1,6} )/mu).flatMap((section) => {
    const start = line;
    const lines = section.split("\n");
    line += lines.length - 1;
    if (!nomineeMention.test(section)) return [];
    return lines.flatMap((text, index) =>
      checksAreComing.test(text) ||
      waitsForChecks.test(text) ||
      pressesTheReader.test(text) ||
      saysHowCommon.test(text)
        ? [`${start + index}: ${text.slice(0, 180)}`]
        : [],
    );
  });
};
// «The article names no criminal penalty» is the correct sentence.
const deniesCrime =
  /\b(?:no|not|never|nothing|without)\b[^.\n]{0,40}\bcriminal|\b(?:tidak|tanpa|bukan)\b[^.\n]{0,50}\bpidana|\b(?:non|nessun\p{L}*|senza)\b[^.\n]{0,50}\bpenal|\b(?:aucune?|pas|sans|ni)\b[^.\n]{0,50}(?<!\p{L})pénal|(?<!\p{L})(?:не|нет|без)(?!\p{L})[^.\n]{0,50}уголовн/iu;
const makesNomineeOwner = (text: string) =>
  nomineeOwner.some((rule) => rule.test(text));
const makesNomineeCrime = (text: string) =>
  nomineeMention.test(text) &&
  crime.test(text) &&
  text
    .split(/(?<=[.!?])\s/u)
    .some(
      (sentence) =>
        nomineeMention.test(sentence) &&
        crime.test(sentence) &&
        !deniesCrime.test(sentence),
    );
const isForbiddenNomineeClaim = (text: string) =>
  isForbiddenCourtPractice(text) || isForbiddenIncreasedEnforcement(text);

const nomineeClaimDetectors: NomineeClaimDetector[] = [
  {
    claim: isForbiddenCourtPractice,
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
      {
        locale: "fr",
        text: "Le tribunal déclare l’accord de prête-nom inexécutable.",
      },
      {
        locale: "ru",
        text: "Номинальное соглашение не подлежит исполнению в суде.",
      },
      {
        locale: "en",
        text: "Nominee case law is clear: the foreigner loses.",
      },
      {
        locale: "fr",
        text: "Dans une cour indonésienne, le prête-nom ne vaut presque rien.",
      },
      {
        locale: "fr",
        text: "L’accord de prête-nom n’est pas opposable devant le tribunal.",
      },
      {
        locale: "en",
        text: "The courts have ruled that the nominee deed is void.",
      },
      {
        locale: "it",
        text: "I tribunali hanno stabilito che l’accordo con prestanome è nullo.",
      },
      {
        locale: "ru",
        text: "Суды признают номинальные соглашения недействительными.",
      },
      {
        locale: "ru",
        text: "Суд признает номинальное соглашение недействительным.",
      },
      {
        locale: "ru",
        text: "Суды могут не признать номинальное соглашение.",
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
      {
        locale: "en",
        text: "A nominee dispute is filed at the civil court and typically takes 6 to 24 months.",
      },
      {
        locale: "id",
        text: "Penjamin KITAS harus melapor; jika pengadilan memutuskan perceraian, KITAS berakhir.",
      },
      {
        locale: "it",
        text: "Gli accordi con prestanome sono nulli di diritto; per una lite si va in tribunale.",
      },
      {
        locale: "fr",
        text: "L’accord de prête-nom est nul de plein droit ; un litige se porte devant le tribunal.",
      },
      {
        locale: "ru",
        text: "Номинальное соглашение ничтожно в силу закона; спор подают в суд.",
      },
      {
        locale: "en",
        text: "We found no published decision showing that courts have ruled on this nominee clause.",
      },
      {
        locale: "it",
        text: "Gli accordi nominee sono nulli di diritto; nessuna fonte mostra che i tribunali hanno stabilito una prassi.",
      },
      {
        locale: "ru",
        text: "Номинальный директор отвечает за отчётность; суды могут не принять документы без перевода.",
      },
    ],
  },
  {
    claim: isForbiddenIncreasedEnforcement,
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
const nomineeClaimExceptionFamilies = new Set([
  "business/bali-property-nominee-risks-unverified-85-percent-claim.mdx",
]);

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
  "property/villa-investment-guide.mdx",
  "tax-legal/bali-long-term-rentals-the-tax-traps-landlords-and-tenants-ignore.mdx",
]);
const increasedEnforcementTargetFamilies = new Set([
  "business/foreign-property-ownership-in-indonesia-what-the-law-actually-allows.mdx",
  "business/the-truth-about-foreign-property-ownership-in-indonesia.mdx",
  "business/the-nominee-trap-how-10000-bali-investors-paid-for-land-they-never-legally-owned.mdx",
  "business/buying-a-bali-villa-in-2026-the-legal-structures-that-work-and-the-traps-that-dont.mdx",
  "business/balis-r600k-dream-homes-what-the-leasehold-fine-print-really-means.mdx",
  "business/balis-2026-short-term-rental-rules-what-owners-must-do-now.mdx",
  "business/leasehold-vs-freehold-what-foreign-investors-must-know-in-southeast-asia.mdx",
  "immigration/leasehold-or-freehold-in-bali-what-foreign-buyers-must-know-in-2026.mdx",
  "property/land-ownership-rules.mdx",
  "property/property-disputes-indonesia.mdx",
  "property/title-insurance-indonesia.mdx",
  "tax-legal/bali-long-term-rentals-the-tax-traps-landlords-and-tenants-ignore.mdx",
]);
const landRiskByLocale: Record<Locale, string> = {
  en: "risks losing the land",
  id: "berisiko kehilangan tanahnya",
  it: "rischia di perdere il terreno",
  fr: "risque de perdre le terrain",
  ru: "рискует потерять землю",
};
const canonicalRiskByLocale: Record<Locale, string> = {
  en: "A foreign investor behind such a structure risks losing the land",
  id: "Investor asing di balik struktur semacam itu berisiko kehilangan tanahnya",
  it: "Lo straniero dietro una simile struttura rischia di perdere il terreno",
  fr: "L’étranger derrière une telle structure risque de perdre le terrain",
  ru: "Иностранец, стоящий за такой структурой, рискует потерять землю",
};
const nomineeTrapRiskByLocale: Record<Locale, string> = {
  en: "By law it is void, and the foreigner risks losing the land",
  id: "Namun pengaturan itu batal karena hukum, dan warga asing berisiko kehilangan tanahnya",
  it: "Per legge è nullo, e lo straniero rischia di perdere il terreno",
  fr: "La loi le rend nul de plein droit, et l'étranger risque de perdre le terrain",
  ru: "По закону она ничтожна, и иностранец рискует потерять землю",
};
const sideAgreementByLocale: Record<Locale, string> = {
  en: "A side agreement does not make the arrangement valid",
  id: "Perjanjian sampingan tidak membuat pengaturan itu sah",
  it: "Un accordo collaterale non rende valida la struttura",
  fr: "Un accord annexe ne rend pas l'arrangement valable",
  ru: "Дополнительное соглашение не делает схему действительной",
};
const courtPracticeCorrection = (family: string, locale: Locale) => {
  if (
    family === "property/land-ownership-rules.mdx" ||
    family === "property/property-disputes-indonesia.mdx"
  ) {
    return landRiskByLocale[locale];
  }
  if (
    family ===
    "business/the-nominee-trap-how-10000-bali-investors-paid-for-land-they-never-legally-owned.mdx"
  ) {
    return nomineeTrapRiskByLocale[locale];
  }
  if (family === "property/title-insurance-indonesia.mdx") {
    return sideAgreementByLocale[locale];
  }
  if (family === "property/villa-investment-guide.mdx") {
    return {
      en: "Void by law",
      id: "Batal karena hukum",
      it: "Nullo di diritto",
      fr: "Nul de plein\n  droit",
      ru: "Ничтожно\n  в силу закона",
    }[locale];
  }
  return canonicalRiskByLocale[locale];
};
const increasedEnforcementCorrection = (family: string, locale: Locale) => {
  if (courtPracticeTargetFamilies.has(family)) {
    return courtPracticeCorrection(family, locale);
  }
  if (
    family ===
    "business/balis-2026-short-term-rental-rules-what-owners-must-do-now.mdx"
  ) {
    return {
      en: "Some properties are managed under a [nominee arrangement]",
      id: "Sebagian properti dikelola berdasarkan [pengaturan nominee]",
      it: "Alcuni immobili sono gestiti nell'ambito di un [accordo nominee]",
      fr: "",
      ru: "",
    }[locale];
  }
  return {
    en: "Nominee arrangements — structures where foreign nationals",
    id: "Pengaturan nominee — struktur di mana warga negara asing",
    it: "Gli accordi nominee — strutture in cui cittadini stranieri",
    fr: "Les arrangements de prête-nom — structures où des nationaux étrangers",
    ru: "Номинальные соглашения — структуры, где иностранные граждане",
  }[locale];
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
        expect(detector.claim(text)).toBe(true);
      },
    );

    it.each(detector.innocent)(
      `spares nominee claim detector ${index + 1} $locale innocence: $text`,
      ({ text }) => {
        expect(detector.claim(text)).toBe(false);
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
      const hasForbiddenClaim = raw.split("\n").some(hasCourtPractice);
      const hasCorrection = raw.includes(
        courtPracticeCorrection(family, articleLocale(name)),
      );
      const corrected = !hasForbiddenClaim && hasCorrection;

      return corrected ? [] : [name];
    });

    expect(requestedFiles).toHaveLength(49);
    expect(failures).toEqual([]);
  });

  it("makes every corrected family replace increased-enforcement copy with the reviewed text", () => {
    const requestedFiles = files.filter((name) =>
      increasedEnforcementTargetFamilies.has(articleFamily(name)),
    );
    const failures = requestedFiles.flatMap((name) => {
      const raw = fs.readFileSync(path.join(articles, name), "utf8");
      const family = articleFamily(name);
      const corrected =
        !raw.split("\n").some(isForbiddenIncreasedEnforcement) &&
        raw.includes(
          increasedEnforcementCorrection(family, articleLocale(name)),
        );

      return corrected ? [] : [name];
    });

    expect(requestedFiles).toHaveLength(52);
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

  it("keeps nominee court-practice claims out of every non-exempt locale", () => {
    const hits = files.flatMap((name) => {
      if (nomineeClaimExceptionFamilies.has(articleFamily(name))) return [];

      return fs
        .readFileSync(path.join(articles, name), "utf8")
        .split("\n")
        .flatMap((line, index) =>
          isForbiddenCourtPractice(line)
            ? [`${name}:${index + 1}: ${line.slice(0, 180)}`]
            : [],
        );
    });

    expect(hits).toEqual([]);
  });

  it.each([
    "- The nominee legally owns the property; the foreigner has only a private agreement",
    "Strip away the side-letters and the legal owner of the company and the land is the local partner.",
    "| Nominee Indonesia | Berisiko secara hukum, nominee adalah pemilik sah secara hukum |",
    "Legale rischioso, il nominativo è il proprietario legale",
    "Con un prestanome il terreno resta di proprietà del cittadino indonesiano.",
    "Номинальный держатель остаётся законным владельцем земли.",
  ])("rejects the nominee as the owner: %s", (line) => {
    expect(makesNomineeOwner(line)).toBe(true);
  });
  it.each([
    "Nominee deals are expressly illegal under Indonesian law and carry criminal exposure for both parties.",
    "Les accords de prête-nom exposent les deux parties à des poursuites pénales.",
    "Perjanjian nominee membawa risiko pidana bagi kedua belah pihak.",
    "Chi usa un prestanome rischia il carcere.",
    "Pengguna nominee dapat dipenjara.",
    "A nominee deal can end in prison for both parties.",
  ])("rejects a criminal penalty for the nominee: %s", (line) => {
    expect(makesNomineeCrime(line)).toBe(true);
  });
  it.each([
    "The transfer to a nominee is void by law and the land falls to the State.",
    "Illegal work exposes individuals to criminal liability. A nominee arrangement is not a way around it: it is void by law.",
    "The legal owner of the land is on the certificate.",
    "For a nominee share agreement, art. 33 names no criminal penalty: the agreement is void.",
    "Article 33 says nothing of a criminal penalty for a nominee agreement.",
    "Per l'accordo con il prestanome la legge non prevede una sanzione penale: è nullo.",
  ])("spares: %s", (line) => {
    expect(makesNomineeOwner(line) || makesNomineeCrime(line)).toBe(false);
  });

  it.each([
    "**Your situation:**\n- You own a villa via nominee arrangement\n\n- Consider selling property before enforcement escalates",
    "If you're in a nominee structure, consider legitimate options before enforcement reaches your area.",
    "Nominee arrangements are increasingly being targeted.",
    "I controlli sui prestanome sono in aumento.",
    "Pemeriksaan terhadap nominee meningkat.",
    "Les contrôles sur les prête-noms sont en hausse.",
    "Проверки номинальных схем участились.",
    "Nominee deals over land are prohibited. Now is the time to audit, not after the first enforcement notice arrives.",
    "Nominee structures: the window to regularize will not remain open indefinitely.",
    "Accordi con prestanome: attendere un'azione di controllo prima di intervenire costa di più.",
    "Si vous exploitez une entreprise via des arrangements nominatifs, commencez une revue. N'attendez pas un déclencheur réglementaire.",
    "Если бизнес ведётся через номинальные договорённости, начните обзор. Не ждите регуляторного триггера.",
    "If you hold a nominee arrangement, ask whether restructuring is advisable before enforcement actions begin.",
    "Nominee arrangements: ask for a structured compliance audit before enforcement finds you.",
    "If you hold property through a nominee structure, consult a notary. Do not wait for enforcement actions to begin.",
    "Struktur nominee: konsultasikan dengan notaris. Jangan menunggu tindakan penegakan hukum dimulai.",
    "Under a nominee arrangement, commission a review now rather than waiting for a regulatory trigger.",
    "Jika Anda menggunakan struktur nominee, bertindaklah sebelum penegakan diperparah.",
    "Struttura con prestanome: considera di vendere prima che i controlli raggiungano la tua zona.",
    "Structure de prête-nom : vendez avant que l'application ne s'intensifie.",
    "Номинальная схема: рассмотрите продажу до эскалации принуждения.",
    "Penindakan nominee: fokus operasi mengindikasikan bahwa ini adalah proyek percontohan yang kemungkinan besar akan diperluas.",
    "Running a business through a local nominee: the era of tolerated ambiguity is closing.",
    "A local nominee: what changes now is the probability of being caught.",
    "Menjalankan bisnis melalui nominee lokal: yang berubah sekarang adalah probabilitas tertangkap.",
    "Gestire un'azienda con un prestanome: ciò che cambia ora è la probabilità di essere scoperti.",
    "If you hold property under a nominee arrangement, the window to restructure into a compliant format is best pursued proactively.",
    "Pengaturan penama: jendela untuk restrukturisasi sebaiknya dilakukan secara proaktif.",
    "You hold property through a nominee arrangement. The longer such arrangements persist, the harder they are to unwind.",
    "Pengaturan nominee: semakin lama pengaturan semacam itu bertahan, semakin sulit untuk menguraikannya.",
    "Arrangement de mandataire : plus ces arrangements persistent, plus ils sont difficiles à défaire.",
    "Схема номинала: чем дольше такие схемы сохраняются, тем сложнее их распутать.",
    "Nominee arrangement: the cost of voluntary remediation is a fraction of the cost of an immigration audit.",
    "Arrangement nominatif : le coût de ce conseil est une fraction du coût d'une expulsion.",
    "Аранжировка с номиналом: стоимость добровольной коррекции составляет лишь малую часть стоимости аудита BKPM.",
    "Номинальные договорённости: стоимость этого совета составляет лишь малую часть стоимости депортации.",
    "Nominee structures: now is the time to engage qualified legal counsel.",
    "The nominee arrangement remains alarmingly common.",
    "Nominee: common but **prohibited and void**",
    "Nominee fraud: the most common risk for foreign buyers in Bali.",
    "Nominee-held land in agricultural zones is subject to immediate audit.",
    "Nominee: Umum dilakukan, tetapi **dilarang dan batal karena hukum**",
    "Pengaturan nominee: struktur yang masih sangat umum.",
    "L'accordo con prestanome, una struttura che rimane allarmantemente diffusa.",
    "Prestanome: comune, ma estremamente rischioso",
    "Arrangement de prête-nom : courant mais extrêmement risqué",
    "Номинальный владелец: распространено, но крайне рискованно",
  ])("rejects checks that are coming: %s", (text) => {
    expect(nomineeSectionsWithChecks(text)).toHaveLength(1);
  });
  it.each([
    "A nominee deal over land is void by law.\n\n## Rentals\nGet the licence before enforcement reaches your area.",
    "A nominee structure is checked by the notary before the deed is signed.",
    "If you hold property through a nominee arrangement, seek a legal review.",
    "Nominee deals are void by law.\n\n## Costs\nThe deed fee is a fraction of the cost of the land.",
    "Nominee arrangements were the target of the checks in Badung in 2025.",
    "A nominee deal is void by law; a lease is the most common form of use for a foreigner.",
    "Accordo con prestanome: nullo di diritto. Il contratto di locazione è comune.",
  ])("spares: %s", (text) => {
    expect(nomineeSectionsWithChecks(text)).toEqual([]);
  });
  it("no page about a nominee deal says that the checks are coming", () => {
    const hits = files.flatMap((name) =>
      nomineeSectionsWithChecks(
        fs.readFileSync(path.join(articles, name), "utf8"),
      ).map((hit) => `${name}:${hit}`),
    );
    expect(hits).toEqual([]);
  });

  it("no article gives the land to the nominee, a crime without its law, or more checks", () => {
    const hits = files.flatMap((name) => {
      const family = articleFamily(name);
      if (nomineeClaimExceptionFamilies.has(family)) return [];
      const regulation = regulation42026Families.has(family);

      return fs
        .readFileSync(path.join(articles, name), "utf8")
        .split("\n")
        .flatMap((line, index) =>
          makesNomineeOwner(line) ||
          isForbiddenIncreasedEnforcement(line) ||
          (!regulation && makesNomineeCrime(line))
            ? [`${name}:${index + 1}: ${line.slice(0, 180)}`]
            : [],
        );
    });

    expect(hits).toEqual([]);
  });
});
