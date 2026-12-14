import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Settled position (primary sources, see the aligned articles
// business_regulations/the-virtual-office-is-dead-for-pma-in-bali and
// business/kbli-2025-location-restrictions-bali): the Governor of Bali's letter
// of 28 January 2026 is only a REQUEST to the Minister of Investment; no
// regulation in force bans or allows a virtual-office address as the registered
// domicile of a PT PMA in Bali. Acceptance is NOT SETTLED: check the activity
// and the address with OSS and the DPMPTSP. These articles must not assert
// acceptance (legal, accepted, satisfies the domicile requirement) as settled.
const root = path.join(process.cwd(), "src/content/articles/business");
const langs = ["", ".id", ".it", ".fr", ".ru"] as const;
type Lang = (typeof langs)[number];

// What the articles used to claim, per language (the guilt side).
const forbidden: Record<Lang, string[]> = {
  "": [
    "100%\\s+legal",
    "satisfies\\s+the\\s+company\\s+domicile\\s+requirement",
    "accepted\\s+by\\s+most\\s+authorities",
    "keeps\\s+your\\s+company\\s+address\\s+valid",
    "virtual\\s+offices\\s+are\\s+accepted\\s+for\\s+most",
    "virtual\\s+office\\s+is\\s+legitimate",
    "accepted\\s+by\\s+OSS\\s+and\\s+the\\s+local\\s+government",
    "satisfying\\s+domicile\\s+requirements",
    "physical\\s+or\\s+virtual\\s+office\\s+address",
    "downgrade\\s+to\\s+a\\s+virtual\\s+office",
    "downgrade\\s+office\\s+to\\s+virtual\\s+office",
  ],
  ".id": [
    "100%\\s+legal",
    "memenuhi\\s+persyaratan\\s+domisili",
    "diterima\\s+oleh\\s+OSS",
    "menjaga\\s+alamat\\s+perusahaan\\s+Anda\\s+tetap\\s+valid",
    "alamat\\s+kantor\\s+fisik\\s+atau\\s+virtual",
    "menurunkan\\s+ke\\s+kantor\\s+virtual",
    "turunkan\\s+kantor\\s+ke\\s+kantor\\s+virtual",
  ],
  ".it": [
    "legali\\s+al\\s+100%",
    "soddisfa\\s+il\\s+requisito\\s+di\\s+domicilio",
    "accettata\\s+da\\s+OSS",
    "soddisfa\\s+i\\s+requisiti\\s+di\\s+domicilio",
    "mantiene\\s+l'indirizzo\\s+della\\s+società\\s+valido",
    "ufficio\\s+fisico\\s+o\\s+virtuale\\s+\\(leasing",
    "passare\\s+a\\s+un\\s+ufficio\\s+virtuale\\s+per\\s+ridurre",
    "passare\\s+dall'ufficio\\s+fisico\\s+a\\s+uno\\s+virtuale",
  ],
  ".fr": [
    "100\\s?%\\s+légaux",
    "satisfait\\s+à\\s+l'exigence\\s+de\\s+domicile",
    "acceptée\\s+par\\s+l'OSS",
    "satisfaisant\\s+aux\\s+exigences\\s+de\\s+domicile",
    "maintient\\s+la\\s+validité\\s+de\\s+l'adresse",
    "physique\\s+ou\\s+virtuel\\s+\\(bail",
    "passer\\s+à\\s+un\\s+bureau\\s+virtuel\\s+pour\\s+réduire",
    "passer\\s+d'un\\s+bureau\\s+physique\\s+à\\s+un\\s+bureau\\s+virtuel",
  ],
  ".ru": [
    "на\\s+100%\\s+легальны",
    "удовлетворяет\\s+требованию\\s+юридического\\s+адреса",
    "принимается\\s+OSS",
    "отвечающий\\s+требованиям\\s+юридического\\s+адреса",
    "сохраняет\\s+юридический\\s+адрес\\s+вашей\\s+компании\\s+действительным",
    "физический\\s+или\\s+виртуальный\\s+адрес\\s+офиса",
    "перейти\\s+на\\s+виртуальный\\s+офис,\\s+чтобы\\s+сократить",
    "переведите\\s+офис\\s+на\\s+виртуальный",
  ],
};
const asRe = (l: Lang) => new RegExp(forbidden[l].join("|"), "giu");
const claimHits = (l: Lang, raw: string) => raw.match(asRe(l)) ?? [];

// The statement that must stand where the claim was: "not settled" next to
// OSS / DPMPTSP, in the file's language or in English (fr/it/ru/id frontmatter
// is still English).
const notSettled: Record<Lang, string> = {
  "": "not\\s+settled",
  ".id": "belum\\s+pasti",
  ".it": "non\\s+è\\s+(?:ancora\\s+)?definit[ao]",
  ".fr": "n'est\\s+pas\\s+tranchée",
  ".ru": "не\\s+урегулирован",
};
const presence = (l: Lang) =>
  new RegExp(
    "(?:" + notSettled[""] + "|" + notSettled[l] + ")[\\s\\S]{0,400}?DPMPTSP",
    "giu",
  );
const presenceHits = (l: Lang, raw: string) => raw.match(presence(l))?.length ?? 0;

// [slug, minimum not-settled statements per language]
const articles: [string, Record<Lang, number>][] = [
  ["company-domicile-guide", { "": 3, ".id": 3, ".it": 3, ".fr": 3, ".ru": 3 }],
  [
    "kbli-2025-capital-investment-requirements",
    { "": 1, ".id": 1, ".it": 1, ".fr": 1, ".ru": 1 },
  ],
  [
    "kbli-2025-it-tech-software-cloud-bali-2026",
    { "": 1, ".id": 1, ".it": 1, ".fr": 1, ".ru": 1 },
  ],
  ["pt-pma-dormant-company", { "": 1, ".id": 1, ".it": 1, ".fr": 1, ".ru": 1 }],
];

describe("virtual office as PT PMA domicile in Bali is not settled", () => {
  // Guilt: the old settled-acceptance claims, every language.
  it.each([
    ["", "Virtual offices are cheapest and accepted by most authorities for service businesses."],
    ["", "Yes. Virtual offices are accepted for most service-based PT PMA companies."],
    ["", "Virtual offices are 100% legal and accepted by: Kemenkumham"],
    ["", "A registered virtual office address satisfies the company domicile requirement for PT PMA establishment."],
    ["", "The domicile letter is accepted by OSS and the local government."],
    ["", "Registered business address satisfying domicile requirements, mail handling"],
    ["", "3. Physical or virtual office address (minimum 1-year lease)"],
    ["", "you can downgrade to a virtual office to reduce costs"],
    ["", "- Downgrade office to virtual office"],
    ["", "this keeps your company address valid and is the most cost-effective"],
    [".id", "Virtual office 100% legal dan diterima oleh:"],
    [".id", "Alamat kantor virtual yang terdaftar memenuhi persyaratan domisili perusahaan"],
    [".id", "Surat keterangan domisili diterima oleh OSS dan pemerintah daerah."],
    [".id", "ini menjaga alamat perusahaan Anda tetap valid dan merupakan"],
    [".id", "3. Alamat kantor fisik atau virtual (sewa minimal 1 tahun)"],
    [".id", "Anda dapat menurunkan ke kantor virtual untuk mengurangi biaya."],
    [".id", "- Turunkan kantor ke kantor virtual"],
    [".it", "I Virtual Office sono legali al 100% e accettati da:"],
    [".it", "Un indirizzo di ufficio virtuale registrato soddisfa il requisito di domicilio aziendale"],
    [".it", "è accettata da OSS e dall'amministrazione locale"],
    [".it", "Indirizzo aziendale registrato che soddisfa i requisiti di domicilio"],
    [".it", "questo mantiene l'indirizzo della società valido ed è"],
    [".it", "3. Indirizzo ufficio fisico o virtuale (leasing minimo 1 anno)"],
    [".it", "potete passare a un ufficio virtuale per ridurre i costi."],
    [".it", "- Passare dall'ufficio fisico a uno virtuale"],
    [".fr", "Les bureaux virtuels sont 100% légaux et acceptés par :"],
    [".fr", "satisfait à l'exigence de domicile de l'entreprise"],
    [".fr", "est acceptée par l'OSS et le gouvernement local"],
    [".fr", "Adresse commerciale enregistrée satisfaisant aux exigences de domicile"],
    [".fr", "cela maintient la validité de l'adresse de votre entreprise"],
    [".fr", "3. Adresse de bureau physique ou virtuel (bail minimum d'un an)"],
    [".fr", "vous pouvez passer à un bureau virtuel pour réduire les coûts."],
    [".fr", "- Passer d'un bureau physique à un bureau virtuel"],
    [".ru", "Виртуальные офисы на 100% легальны и принимаются:"],
    [".ru", "удовлетворяет требованию юридического адреса компании для учреждения PT PMA"],
    [".ru", "принимается OSS и местными органами власти"],
    [".ru", "отвечающий требованиям юридического адреса, обработка почты"],
    [".ru", "это сохраняет юридический адрес вашей компании действительным и является"],
    [".ru", "3. Физический или виртуальный адрес офиса (минимум 1 год аренды)"],
    [".ru", "вы можете перейти на виртуальный офис, чтобы сократить расходы."],
    [".ru", "- Переведите офис на виртуальный"],
  ] as [Lang, string][])("flags the old claim [%s] %s", (l, sample) => {
    expect(claimHits(l, sample).length).toBeGreaterThan(0);
  });

  // Innocence: prices, generic wording, the Jakarta line and the new
  // not-settled wording are not claims.
  it.each([
    ["", "Virtual offices are the cheapest option, but for a PT PMA in Bali acceptance is not settled."],
    ["", "Many PT PMAs use a virtual office as their registered address."],
    ["", "Virtual Office (Bali): IDR 5,000,000 -- Registered business address, mail handling"],
    ["", "Virtual office in Jakarta is accepted for a PT PMA."],
    ["", "- Consider a virtual office (check the activity and address with OSS and the DPMPTSP first)"],
    ["", "Office setup (virtual or physical)"],
    [".id", "Banyak PT PMA menggunakan virtual office sebagai alamat terdaftarnya."],
    [".id", "Kantor Virtual (Bali): IDR 5.000.000 -- Alamat bisnis terdaftar"],
    [".it", "Molte PT PMA usano un virtual office come indirizzo registrato."],
    [".it", "Allestimento ufficio (virtuale o fisico)"],
    [".fr", "De nombreuses PT PMA utilisent un bureau virtuel comme adresse enregistrée."],
    [".fr", "Aménagement de bureau (virtuel ou physique)"],
    [".ru", "Многие PT PMA используют виртуальный офис как зарегистрированный адрес."],
    [".ru", "Обустройство офиса (виртуального или физического)"],
  ] as [Lang, string][])("does not flag [%s] %s", (l, sample) => {
    expect(claimHits(l, sample)).toEqual([]);
  });

  it("recognises the not-settled statement in every language", () => {
    const samples: [Lang, string][] = [
      ["", "acceptance is not settled: check with OSS and the DPMPTSP"],
      [".id", "penerimaannya belum pasti: periksa dengan OSS dan DPMPTSP"],
      [".it", "l'accettazione non è definita: verifica con OSS e DPMPTSP"],
      [".fr", "son acceptation n'est pas tranchée : vérifiez auprès de l'OSS et du DPMPTSP"],
      [".ru", "принятие такого адреса не урегулировано: проверьте в OSS и DPMPTSP"],
    ];
    for (const [l, s] of samples) expect(presenceHits(l, s)).toBe(1);
    expect(presenceHits("", "Virtual offices are accepted by most authorities")).toBe(0);
  });

  for (const [slug, mins] of articles) {
    for (const l of langs) {
      const file = path.join(root, slug + l + ".mdx");
      it(`${slug}${l}: no settled-acceptance claim, not-settled statement present`, () => {
        const raw = fs.readFileSync(file, "utf8");
        expect(claimHits(l, raw)).toEqual([]);
        expect(presenceHits(l, raw)).toBeGreaterThanOrEqual(mins[l]);
      });
    }
  }
});
