import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: PP 55/2022 as amended by PP 20/2026 (LN 2026 No. 43, in
// force 22 April 2026), JDIH BPK. Art. 57(1): the 0.5% final tax is open to
// individuals, a PT perorangan founded by one person and cooperatives, up to
// IDR 4.8 billion of gross turnover a tax year. Art. 56(3)(a),(4) and
// 57(2)(b): independent professional services are excluded. Pasal I no. 6
// repeals art. 59 (the 3/4/7 year windows). No text admits a PT PMA. The first
// IDR 500 million of an individual's turnover is an exemption (art. 60(2)),
// never the ceiling. PP 23/2018 was revoked by PP 55/2022 art. 72.
// UMKM_ARTICLES_DIR points the scan at another articles tree (used to prove the
// test is RED on a copy of origin/main).
const root =
  process.env.UMKM_ARTICLES_DIR ?? path.join(process.cwd(), "src/content/articles");

const norm = (s: string) => s.normalize("NFC").replace(/\*\*/g, "");

const MARK = /0[.,]5\s?%|final tax|pph final|umkm|pp 55|skema ini|this (?:scheme|regime)|questo regime|ce r[eé]gime/iu;
const MARK05 = /0[.,]5\s?%|pph final|final tax/iu;

// R-PMA: a PT PMA presented as able to use the 0.5% regime.
const PMA_POS =
  /may qualify|qualif(?:y|ies)|qualificarsi|can (?:still )?(?:use|benefit|take)|eligible|dapat memanfaatkan|dapat menggunakan|memenuhi syarat|berhak|potreste beneficiare|pu[oò] beneficiare|possono comunque avvalersi|ammissibil|ha diritto|peut b[eé]n[eé]ficier|vous pouvez b[eé]n[eé]ficier|[eé]ligible|может воспользоваться|можете воспользоваться|может претендовать|име(?:ет|ют) право|иметь право/iu;
const PMA_NEG =
  /\bnot\b|cannot|never|excluded|ineligible|tidak|dikecualikan|\bnon\b|escluse?\b|\bne\b|\bpas\b|exclu|(?<![\p{L}])не(?![\p{L}])|исключ/iu;
export const pmaGuilt = (u: string) =>
  /PT PM(?:A|DA)/iu.test(u) && MARK.test(u) && PMA_POS.test(u) && !PMA_NEG.test(u);

// R-YEARS: the 3/4/7 year windows as a present fact.
const YEARS: RegExp[] = [
  /\b(?:first|primi|premi(?:er|ers))\s+(?:4|7)\s+(?:fiscal\s+|tax\s+)?(?:years?|anni|esercizi|ans)/iu,
  /\b(?:4|7)\s+(?:tahun|years?)\s+(?:fiskal\s+)?pertama/iu,
  /первые\s+(?:4|7)\s+(?:лет|года)/iu,
  /4 years from registration|4 tahun sejak pendaftaran|4 anni dalla registrazione/iu,
  /Up to 4 years \(PT\) or 7 years|Hingga 4 tahun \(PT\) atau 7 tahun|Fino a 4 anni \(PT\) o 7 anni/iu,
  /\b3\s?(?:y|thn|tahun|anni)\s+PT\s*\/\s*4\s?(?:y|thn|tahun|anni)\s+CV\s*\/\s*7/iu,
  /\b3\s+years?\s+PT\s*\/\s*4\s+years?\s+CV\s*\/\s*7\s+years?\s+individuals?/iu,
  /4-year incentive period|periode insentif 4 tahun|periodo di incentivazione di 4 anni/iu,
];
const PERMANENT_GUILT =
  /(?:individuals?|individual entrepreneurs?|individu|wirausaha individu|imprenditori individuali).{0,220}(?:(?:0[.,]5\s?%|access|final tax|pajak final|rate|tarif|aliquota).{0,100}(?:permanent(?:ly)?|permanen(?:te)?|selamanya)|(?:permanent(?:ly)?|permanen(?:te)?|selamanya).{0,80}(?:simplified rate|tarif sederhana|aliquota semplificata))/iu;
const DJP_CONFIRM_GUILT =
  /(?:Directorate General of Taxes|Direktorat Jenderal Pajak).{0,100}(?:confirmed|mengonfirmasi|confermato).{0,140}(?:not capped|tidak dibatasi|non (?:è|e) limitato).{0,80}(?:fixed year|tahun tetap|anno fisso)/iu;
const YEARS_OK =
  /repeal|abolish|\bgone\b|removed|dihapus|menghapus|eliminat|soppress|abrogat|could access|under PP 55\/2022|original window|grandfather|koperasi|cooperative|cooperativ/iu;
// The first three patterns are loose and need a 0.5% marker; the rest name the
// old windows exactly and stand on their own (a table row has no marker).
export const yearsGuilt = (u: string, para: string = u) =>
  (YEARS.some((r, i) => r.test(u) && (i >= 3 || MARK.test(u) || /PT Perorangan/iu.test(u))) ||
    PERMANENT_GUILT.test(u) ||
    DJP_CONFIRM_GUILT.test(u)) &&
  !YEARS_OK.test(para);

// R-PP23: PP 23 as the current basis of the 0.5% rate.
export const pp23Guilt = (u: string) =>
  /0[.,]5\s?%.{0,40}PP 23(?!\/2018)/iu.test(u) ||
  /PP 23(?!\/2018).{0,40}0[.,]5\s?%/iu.test(u);

// R-WHO: freelancers / SMEs / small PT / content creators presented as able to
// use the 0.5% with the 4.8 billion ceiling, with no professional-services
// exclusion in the paragraph.
const WHO_SUBJ =
  /\b(?:freelancers?|freelance|SMEs?|small PT|PT Kecil|PT piccola|PMI|UKM|usaha kecil|small businesses)\b/iu;
const WHO_POS =
  /can use|can opt|qualify|can continue|dapat|berhak|possono|hanno diritto|use PP 55|using PP 55|menggunakan PP 55|gunakan PP 55|utilizzare il PP 55/iu;
const WHO_EXCL =
  /professional|profesional|pekerjaan bebas|excluded|dikecualikan|escluse?\b|esclus|exclu|PP 20/iu;
export const whoGuilt = (u: string, para: string = u) => {
  if (WHO_EXCL.test(para)) return false;
  if (/PP 55 for freelance income|PP 55 untuk pendapatan freelance/iu.test(u)) return true;
  if (!/4[.,]8/.test(u) || !MARK05.test(u) && !/pp 55/iu.test(u)) return false;
  if (u.trimStart().startsWith("|")) return WHO_SUBJ.test(u) && MARK05.test(u);
  if (/(?:PPh Final|Final Income Tax)[^.]{0,80}0[.,]5\s?%[^.]{0,120}4[.,]8/iu.test(u)) return true;
  return WHO_SUBJ.test(u) && WHO_POS.test(u);
};
// A creator or NIB paragraph that sells the 0.5% regime as something to elect.
export const nibGuilt = (u: string) =>
  /\bNIB\b/.test(u) &&
  /pph final/iu.test(u) &&
  MARK05.test(u) &&
  /prerequisite|prasyarat|prerequisito|electing|pemilihan|optare|accessing it|mengaksesnya|accedervi/iu.test(u) &&
  !WHO_EXCL.test(u);

// R-500: the first 500 million is an exemption, never the ceiling.
export const r500Guilt = (u: string) =>
  /0[.,]5\s?%.{0,120}(?:up to|hingga|fino a|до)\s*(?:IDR|Rp|IDR\s)?\s*500(?:[.,]000[.,]000|\s?(?:million|juta|milioni|M\b))/iu.test(u);

const RULES: [string, (u: string, p: string) => boolean][] = [
  ["R-PMA", (u) => pmaGuilt(u)],
  ["R-YEARS", (u, p) => yearsGuilt(u, p)],
  ["R-PP23", (u) => pp23Guilt(u)],
  ["R-WHO", (u, p) => whoGuilt(u, p) || nibGuilt(u)],
  ["R-500", (u) => r500Guilt(u)],
];

const walk = (dir: string): string[] =>
  fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((e) =>
      e.isDirectory()
        ? walk(path.join(dir, e.name))
        : e.name.endsWith(".mdx")
          ? [path.join(dir, e.name)]
          : [],
    );

// A table row or a bullet is one unit; any other line splits at . ! ? followed
// by space, and a wrapped prose paragraph is read as one block.
const isSingle = (line: string) =>
  /^\s*(?:\||[-*]\s|#|[\w-]+:\s|[{<])/u.test(line);
const isRow = (text: string) => /^\s*(?:\||[-*]\s)/u.test(text);
const unitsOf = (text: string): string[] =>
  isRow(text) ? [text] : text.split(/(?<=[.!?])\s+/u);
const blocksOf = (lines: string[]): [number, string][] => {
  const out: [number, string][] = [];
  for (let i = 0; i < lines.length; i++) {
    if (!lines[i].trim()) continue;
    if (isSingle(lines[i])) {
      out.push([i + 1, lines[i]]);
      continue;
    }
    const start = i;
    let text = lines[i].trim();
    while (i + 1 < lines.length && lines[i + 1].trim() && !isSingle(lines[i + 1])) {
      i++;
      text += " " + lines[i].trim();
    }
    out.push([start + 1, text]);
  }
  return out;
};

const scan = () => {
  const hits: Record<string, string[]> = {};
  for (const [r] of RULES) hits[r] = [];
  for (const f of walk(root)) {
    const rel = path.relative(root, f);
    const lines = norm(fs.readFileSync(f, "utf8")).split("\n");
    for (const [lineNo, para] of blocksOf(lines)) {
      for (const u of unitsOf(para)) {
        for (const [r, fn] of RULES) {
          if (fn(u, para)) hits[r].push(`${rel}:${lineNo}`);
        }
      }
    }
  }
  return hits;
};

const guilty = {
  pma: [
    "If your PT PMA's annual revenue is below IDR 4.8 billion, you may qualify for the **0.5% final tax rate** on turnover (PP 55/2022).",
    "- PT PMA yang menjalankan usaha perdagangan atau manufaktur tetap dapat memanfaatkan skema ini selama memenuhi syarat omzet dan jangka waktu yang ditentukan regulasi.",
    "Se il fatturato annuo della vostra PT PMA è inferiore a IDR 4.8 miliardi, potreste beneficiare dell'aliquota fiscale finale dello 0.5% sul fatturato (PP 55/2022).",
    "Si le chiffre d'affaires de votre PT PMA est inférieur à 4,8 milliards IDR, vous pouvez bénéficier du taux final de 0,5 % (PP 55/2022).",
    "Если годовая выручка вашего PT PMA ниже 4,8 млрд IDR, вы можете воспользоваться финальным налогом 0,5% (PP 55/2022).",
    "- Le PT PMA che svolgono attività commerciali possono comunque avvalersi di questo regime 0,5% purché soddisfino i requisiti.",
    "Le società con un fatturato lordo inferiore a IDR 4,8 miliardi annui possono qualificarsi per un regime semplificato di imposta finale sul reddito dello 0,5%, sebbene la maggior parte delle PT PMA con attività di investimento effettive supererà tale soglia.",
    "Les entreprises dont le chiffre d'affaires brut est inférieur à 4,8 milliards IDR par an peuvent éligibles à un régime d'impôt sur le revenu final simplifié de 0,5 %, bien que la plupart des PT PMDA avec une activité d'investissement réelle dépasseront ce seuil.",
    "Компании с годовым оборотом ниже 4,8 млрд рупий могут иметь право на упрощенную систему окончательного подоходного налога в размере 0,5%, хотя большинство PT PMDA с реальной инвестиционной деятельностью превысят этот порог.",
  ],
  years: [
    "- PT companies: First 4 fiscal years (0.5% final tax)",
    "- Individuals: First 7 fiscal years (0.5% final tax)",
    "- Perusahaan PT: 4 tahun fiskal pertama (pajak final 0.5%)",
    "- Società PT: primi 4 esercizi fiscali (imposta finale 0.5%)",
    "| 0.5% rate duration | N/A | 4 years from registration |",
    "| Duration | Permanent | Up to 4 years (PT) or 7 years (individual) |",
    "| Durasi | Permanen | Hingga 4 tahun (PT) atau 7 tahun (individu) |",
    "| Durata | Permanente | Fino a 4 anni (PT) o 7 anni (persona fisica) |",
    "\"Applies To\": \"Turnover < IDR 4.8B (3y PT / 4y CV / 7y OP)\" 0.5% final tax",
    "PT Perorangan is dramatically cheaper during the 4-year incentive period under PP 55.",
    "The 0.5% final regime remains within statutory time limits — 3 years PT / 4 years CV / 7 years individuals.",
    "Plain-language guide to PP 20/2026: individuals keep the 0.5% final tax permanently.",
    "Individuals: relax. Your access is now permanent; no action needed.",
    "Individual entrepreneurs come out better than before — a permanent simplified rate.",
    "The Directorate General of Taxes has separately confirmed that the scheme is not capped at a fixed year for individuals.",
    "Direktorat Jenderal Pajak secara terpisah telah mengonfirmasi bahwa skema ini tidak dibatasi oleh tahun tetap untuk individu.",
    "La Directorate General of Taxes ha inoltre confermato separatamente che il regime non è limitato a un anno fisso per le persone fisiche.",
  ],
  pp23: [
    "final tax regimes (like the 0.5% PP 23 for UMKM)",
    "rezim pajak final (seperti PP 23 sebesar 0,5% untuk UMKM)",
    "regimi fiscali finali (come lo 0,5% PP 23 per UMKM)",
  ],
  who: [
    "Freelancers with gross revenue under IDR 4.8 billion/year can opt for 0.5% final tax on turnover (PP 55/2022).",
    "| Small PT (revenue < 4.8B) | Under IDR 4.8 billion | 0.5% of gross revenue (PP 55/2022) |",
    "Yes, SMEs with gross revenue under IDR 4.8 billion/year qualify for 0.5% final income tax on turnover (PP 55/2022).",
    "using PP 55 for freelance income under IDR 4.8B, and proper compensation structuring.",
    "access to the Final Income Tax regime (PPh Final) at a flat rate of 0.5% on gross turnover for businesses below the IDR 4.8 billion annual threshold.",
    "Freelancers earning under IDR 4.8B/year can use PP 55 (0.5% tax).",
    "Freelancer dengan pendapatan di bawah IDR 4,8M/tahun dapat menggunakan PP 55 (pajak 0,5%).",
    "I freelance che guadagnano meno di 4,8 miliardi di IDR all'anno possono utilizzare il PP 55 (tassa dello 0,5%).",
  ],
  nib: [
    "The 0.5% PPh Final rate is one of the most favourable tax regimes, and NIB registration is the prerequisite to accessing it.",
    "Once your NIB is issued, consult a tax advisor on electing the PPh Final 0.5% regime.",
  ],
  r500: [
    "PT Perorangan offers a 0.5% final tax rate on gross revenue up to IDR 500,000,000 per year.",
    "PT Perorangan menawarkan tarif pajak final 0,5% dari pendapatan bruto hingga Rp 500.000.000 per tahun.",
    "La PT Perorangan offre un'aliquota fiscale finale dello 0,5% sui ricavi lordi fino a 500.000.000 IDR all'anno.",
  ],
};

const innocent = {
  pma: [
    "**PT PMA companies are NOT eligible** for the 0.5% UMKM final tax rate under PP 20/2026.",
    "A PT PMA should therefore not infer eligibility for a final small-business tax regime.",
    "**Perusahaan PT PMA TIDAK memenuhi syarat** untuk tarif PPh Final UMKM 0,5%.",
    "**Le società PT PMA NON sono ammissibili** all'aliquota fiscale finale UMKM dello 0,5%.",
    "PKP registration is mandatory once turnover passes IDR 4.8 billion, also for a PT PMA.",
    "PT PMA sellers: PPh Final still applies on the property sale.",
    "A PT PMA is a regular PT: since PP 20/2026 (22 April 2026) the 0.5% final tax is open only to individuals, PT perorangan and cooperatives.",
  ],
  years: [
    "Under PP 55/2022 individuals had 7 years for the 0.5% final tax; PP 20/2026 repealed the 7-year limit.",
    "A PT, CV or Firma already on the 0.5% keeps it for 3 years for a PT, 4 for a CV or Firma, counted from registration.",
    "foreign-sourced income for the first 4 years",
    "Cooperatives lose the 0.5% after 4 tax years from registration.",
  ],
  pp23: [
    "The 0.5% regime was first introduced under PP 23/2018 and later extended by PP 55/2022.",
    "PP 23/2018 created the 0.5% rate and PP 55/2022 continued it.",
  ],
  who: [
    "Freelancers can use PP 55 up to IDR 4.8B, but independent professional services are excluded (PP 20/2026).",
    "PKP registration is mandatory once turnover passes IDR 4.8 billion for freelancers and SMEs.",
    "Art. 31E gives a 50% discount on the portion of taxable income tied to IDR 4.8 billion for SMEs.",
    "ecommerce sellers pay a 0.5% final tax if qualifying as UMKM",
  ],
  nib: ["An NIB is needed to open dedicated business bank accounts."],
  r500: [
    "The first IDR 500 million of an individual's annual turnover is taxed at zero; above it the 0.5% applies.",
    "Marketplace sellers below Rp500 million are exempt from the 0.5% collection.",
  ],
};

const ruleOf: Record<string, (u: string) => boolean> = {
  pma: pmaGuilt,
  years: (u) => yearsGuilt(u),
  pp23: pp23Guilt,
  who: (u) => whoGuilt(u) || nibGuilt(u),
  nib: (u) => nibGuilt(u),
  r500: r500Guilt,
};

describe("0.5% final tax claims follow PP 55/2022 as amended by PP 20/2026", () => {
  describe("detectors: guilt and innocence", () => {
    for (const [k, list] of Object.entries(guilty)) {
      for (const s of list) {
        it(`flags (${k}): ${s.slice(0, 60)}`, () => {
          expect(ruleOf[k](norm(s))).toBe(true);
        });
      }
    }
    for (const [k, list] of Object.entries(innocent)) {
      for (const s of list) {
        it(`passes (${k}): ${s.slice(0, 60)}`, () => {
          expect(ruleOf[k](norm(s))).toBe(false);
        });
      }
    }
  });

  describe("articles", () => {
    const hits = scan();
    it("scans every locale, fr and ru included", () => {
      const files = walk(root).map((f) => path.relative(root, f));
      for (const f of [
        "tax/pp-20-2026-who-keeps-the-05-tax-and-who-loses-it.mdx",
        "tax/pp-20-2026-who-keeps-the-05-tax-and-who-loses-it.id.mdx",
        "tax/pp-20-2026-who-keeps-the-05-tax-and-who-loses-it.it.mdx",
        "tax/corporate-income-tax.mdx",
        "tax/corporate-income-tax.id.mdx",
        "tax/corporate-income-tax.it.mdx",
        "digital-nomad/freelancing-legally-indonesia.fr.mdx",
        "digital-nomad/freelancing-legally-indonesia.ru.mdx",
        "business/ecommerce-business-guide.fr.mdx",
        "business/ecommerce-business-guide.ru.mdx",
      ]) {
        expect(files, f).toContain(f);
      }
    });
    for (const [r] of RULES) {
      it(`${r}: no article carries the stale claim`, () => {
        expect(hits[r]).toEqual([]);
      });
    }
  });
});
