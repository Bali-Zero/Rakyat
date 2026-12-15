import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesRoot = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];

// FIX-1212 Q7 facts families. This named base-level inventory is generated
// from the same fresh plan used to edit the corpus; missing locale twins are
// intentionally skipped, while every existing one is checked.
const touchedFactsFamilies: readonly [string, string][] = [
  [
    "business_regulations",
    "2026-guide-to-company-registration-in-indonesia-for-foreign",
  ],
  [
    "business_regulations",
    "bank-indonesia-stops-publishing-weekly-rupiah-stability-indicators-news-entempoco",
  ],
  [
    "business_regulations",
    "beri-kepastian-hukum-kantor-perwakilan-pvl-ojk-terbitkan-pojk-412025-antara-news",
  ],
  ["business_regulations", "fintech-laws-and-regulations-2025-indonesia"],
  [
    "business_regulations",
    "how-to-open-a-pma-company-in-sumba-indoned-consultancy",
  ],
  [
    "business_regulations",
    "how-to-set-up-a-company-in-indonesia-2026-complete-guide",
  ],
  [
    "business_regulations",
    "iran-war-pushes-rupiah-close-to-historic-low-economy-the-jakarta-post",
  ],
  [
    "business_regulations",
    "komisi-i-dpr-pp-tunas-beri-perlindungan-anak-di-ruang-digital-antara-news",
  ],
  [
    "business_regulations",
    "ojk-atur-kantor-perwakilan-lembaga-pembiayaan-asing-di-indonesia",
  ],
  [
    "business_regulations",
    "ojk-indonesia-issues-rules-for-representative-offices-of-foreign-fis-regulation-asia",
  ],
  [
    "business_regulations",
    "ojk-issues-regulation-and-guideline-to-support-banking",
  ],
  ["business_regulations", "pdf-legal-500-country-comparative-guides-2026"],
  [
    "business_regulations",
    "pemerintah-tetapkan-70-juta-anak-ditunda-akses-medsos-mulai-28-maret",
  ],
  [
    "business_regulations",
    "press-release-february-2026-board-of-commissioners",
  ],
  [
    "business_regulations",
    "rupiah-menguat-lagi-cek-kurs-bank-mandiri-bca-bri-dan-bni-hari-ini-selasa-1032026",
  ],
  [
    "business_regulations",
    "rupiah-pressure-seen-keeping-indonesias-key-rate-at-475-on-march-17-the-milli-chronicle",
  ],
  [
    "business_regulations",
    "the-price-isnt-right-oil-spike-fuels-risks-in-south-east-asias-tech-scene-the-business-times",
  ],
  [
    "business",
    "business-set-up-transaction-support-finance-and-accounting-outsourcing-regulatory-compliance-tax-advisory-transfer-prici",
  ],
  [
    "business",
    "buy-property-in-bali-as-a-foreigner-2026-legal-investment-guide",
  ],
  ["business", "can-foreigners-buy-property-in-bali-in-2025-ultimate-guide"],
  ["business", "how-pp-282025-reshapes-property-and-hospitality-investment"],
  [
    "business",
    "indonesia-moves-to-bar-under-16s-from-social-media-in-sweeping-digital-safety-push",
  ],
  [
    "business",
    "investing-in-bali-2026-all-you-need-to-know-before-buying-bali",
  ],
  ["business", "living-in-bali-as-an-expat-2026-visa-and-residency-guide"],
  [
    "business",
    "new-rules-for-foreign-property-ownership-in-indonesia-explained",
  ],
  ["business", "practical-bali-apartment-investment-for-foreigners-expected"],
  [
    "business",
    "the-convergence-of-early-life-stress-and-autism-spectrum-disorder-on-the-epigenetics-of-genes-key-to-the-hpa-axis",
  ],
  ["business", "what-happens-after-a-99-year-lease-on-your-bali-villa-expires"],
  [
    "emerging_trends",
    "indonesia-sets-three-month-deadline-for-online-child-safety-compliance-the-straits-times",
  ],
  [
    "emerging_trends",
    "indonesia-to-overhaul-oss-business-registration-with-ai-upgrade",
  ],
  ["emerging_trends", "indonesias-ai-national-roadmap-white-paper-ps-engage"],
  [
    "emerging_trends",
    "mendagri-tandatangani-skb-7-menteri-terkait-pedoman-pemanfaatan-teknologi-digital-dan-ai",
  ],
  [
    "emerging_trends",
    "pemerintah-siapkan-perpres-ai-untuk-tata-kelola-nasional-dorong-inovasi-sekaligus-kendalikan-risiko-pantaucom",
  ],
  [
    "emerging_trends",
    "pemerintah-terbitkan-pedoman-ai-untuk-pendidikan-siswa-sd-sma-dilarang-pakai-chatgpt",
  ],
  [
    "emerging_trends",
    "the-3-rules-of-ai-trust-that-southeast-asias-consumers-demand",
  ],
  [
    "emerging_trends",
    "vietnam-becomes-first-southeast-asian-nation-to-implement-ai-law-mugglehead-investment-magazine",
  ],
  [
    "emerging_trends",
    "vietnam-fast-out-of-the-box-to-pass-first-ai-law-in-southeast-asia",
  ],
  [
    "emerging_trends",
    "why-vietnams-landmark-ai-law-is-first-major-regulatory-test-for-southeast-asia-south-china-morning-post",
  ],
  [
    "immigration",
    "10-bandara-dengan-layanan-imigrasi-terbaik-di-dunia-ada-soekarno-hatta",
  ],
  [
    "immigration",
    "440-flights-at-ngurah-rai-airport-will-halt-operations-during-nyepi-ferry-operations-suspended",
  ],
  [
    "immigration",
    "5-fakta-penangkapan-13-wn-jepang-di-bogor-terlibat-online-scamming-berkedok-polisi",
  ],
  [
    "immigration",
    "6-countries-where-expats-say-life-is-simpler-calmer-and-cheaper",
  ],
  [
    "immigration",
    "a-catch-up-with-dr-howard-menand-of-global-jaya-school-and-how-to-ensure-smooth-academic-transitions",
  ],
  [
    "immigration",
    "ai-in-the-classroom-opportunity-or-overshoot-for-international-schools-in-indonesia",
  ],
  ["immigration", "akbar-travels-blog-your-travel-partner"],
  ["immigration", "apply-golden-visa-for-indonesia-long-term-stay-bali-visas"],
  [
    "immigration",
    "bali-regional-police-introduces-digital-platform-cakrawasi-for-monitoring-foreign-nationals",
  ],
  [
    "immigration",
    "bogor-immigration-detains-13-japanese-citizens-suspected-of-online-fraud",
  ],
  ["immigration", "bridging-visa-indonesia"],
  ["immigration", "brisbane-times-brisbane-news-queensland-news-world-news"],
  ["immigration", "changing-address-or-sponsor-on-kitas-timelines-offices"],
  [
    "immigration",
    "charter-flight-boss-charged-over-alleged-plot-to-smuggle-australians-into-indonesia",
  ],
  ["immigration", "choose-the-right-bali-visa-stay-in-bali-long-term-in-2026"],
  ["immigration", "cost-of-living-in-canggu-bali-prices-updated-mar-2026"],
  [
    "immigration",
    "ditjen-imigrasi-dan-kemenlu-inisiasi-penerbitan-paspor-dinas-dan-diplomatik-di-kantor-imigrasi-direktorat-jenderal-imigr",
  ],
  [
    "immigration",
    "ditjen-imigrasi-imbau-masyarakat-urus-dokumen-sebelum-libur-idul-fitri-dan-nyepi",
  ],
  ["immigration", "efin-registration-indonesia"],
  [
    "immigration",
    "embracing-stillness-the-westin-resort-nusa-dua-bali-presents-a-holistic-journey-of-renewal-for-the-balinese-day-of-silen",
  ],
  ["immigration", "ending-our-lombok-journey-in-laid-back-kuta"],
  [
    "immigration",
    "eor-services-in-indonesia-reduce-hiring-costs-and-minimize-risk",
  ],
  [
    "immigration",
    "february-2026-global-immigration-recap-apac-work-visas-worldwide",
  ],
  [
    "immigration",
    "foreign-nationals-entering-central-java-increase-most-coming-from-east-asia-and-us",
  ],
  ["immigration", "from-visitor-to-resident-bali-visas-vskitas"],
  ["immigration", "golden-visa-indonesia-lets-move-indonesia"],
  ["immigration", "hop-into-a-warm-easter-at-padma-resort-legian"],
  [
    "immigration",
    "how-soekarno-hatta-airport-prepares-for-2026-eid-travel-season",
  ],
  [
    "immigration",
    "imigrasi-bali-bebaskan-denda-overstay-35-wna-akibat-krisis-timur-tengah",
  ],
  [
    "immigration",
    "imigrasi-bali-beri-dispensasi-denda-overstay-rp-0-bagi-wna-terdampak-konflik-timur-tengah",
  ],
  [
    "immigration",
    "imigrasi-siaga-antisipasi-dampak-penutupan-ruang-udara-timur-tengah-direktorat-jenderal-imigrasi",
  ],
  [
    "immigration",
    "indonesia-eyes-asia-oceania-tourism-to-offset-middle-east-risk-antara-news",
  ],
  [
    "immigration",
    "indonesia-golden-visa-for-foreign-investments-global-talents-lmi-consultancy",
  ],
  [
    "immigration",
    "indonesia-govt-steps-up-vaccination-as-measles-outbreak-in-indonesia-spreads-to-australia-asiaviews",
  ],
  [
    "immigration",
    "indonesia-immigration-grants-emergency-stay-permits-as-middle",
  ],
  [
    "immigration",
    "indonesia-seeks-to-attract-more-tourists-but-challenges-remain",
  ],
  [
    "immigration",
    "indonesia-visa-requirements-2026-complete-guide-for-foreigners",
  ],
  [
    "immigration",
    "indonesian-minister-dissuades-fuel-panic-buying-amidst-iran-war",
  ],
  [
    "immigration",
    "indonesiaswiss-perkuat-kolaborasi-bidang-ketenagakerjaan-melalui-the-5th-tripartite-labour-dialogue-berita-kementerian-k",
  ],
  [
    "immigration",
    "ingin-perbanyak-mahasiswa-asing-ke-indonesia-kemendikti-bahas-penyederhanaan-visa",
  ],
  ["immigration", "iran-war-how-long-before-gulf-nations-stop-pumping-oil"],
  ["immigration", "jakarta-to-hold-car-free-night-on-takbiran-evening"],
  [
    "immigration",
    "jelang-lebaran-imigrasi-tangerang-banten-buka-layanan-bikin-paspor-akhir-pekan",
  ],
  [
    "immigration",
    "joanne-osman-discusses-bsjs-primary-school-student-wellbeing-curiosity-approach-and-more",
  ],
  ["immigration", "letsmoveindonesia-wins-the-best-visa-business-consultancy"],
  [
    "immigration",
    "liam-oshea-discusses-bali-island-school-ib-education-since-early-age-and-creating-globally-minded-citizens",
  ],
  [
    "immigration",
    "live-long-term-in-indonesia-second-home-golden-visa-pnb-immigration-law-firm",
  ],
  ["immigration", "lombok-bali-crossing-set-to-close-during-nyepi-day"],
  [
    "immigration",
    "menparekraf-golden-visa-tingkatkan-investasi-di-labuan-bajo-ntt-antara-news-yogyakarta-berita-terkini-yogyakarta",
  ],
  [
    "immigration",
    "minister-purbaya-indonesia-could-withstand-global-market-turmoil",
  ],
  ["immigration", "multiple-entry-tourist-visa-lets-move-indonesia"],
  [
    "immigration",
    "mybca-international-java-jazz-festival-2026-21-years-of-java-festival-production-connecting-generations",
  ],
  ["immigration", "npwp-of-wives-automatically-deactivated-in-coretax"],
  [
    "immigration",
    "pln-perkuat-infrastruktur-kendaraan-listrik-sambut-wisatawan-di-bali-antara-news",
  ],
  [
    "immigration",
    "singapore-surpasses-bali-to-be-voted-as-worlds-best-culture-destination-vnexpress-international",
  ],
  ["immigration", "spain-permanently-withdraws-ambassador-to-israel"],
  ["immigration", "thailand-to-cut-visa-on-arrival-fees-by-50-percent-for"],
  [
    "immigration",
    "thailand-vietnam-push-remote-work-as-iran-war-disrupts-fuel-supply",
  ],
  [
    "immigration",
    "the-most-popular-long-term-visas-and-kitas-in-indonesia-in-2026",
  ],
  [
    "immigration",
    "the-westin-resort-nusa-dua-bali-celebrates-world-sleep-day-2026-with-restorative-wellness-experiences",
  ],
  ["immigration", "top-10-countries-where-life-abroad-is-cheap-and-joyful"],
  [
    "immigration",
    "tpjc-2026-still-open-for-registration-until-march-31-2026-announces-international-judges-and-total-prize-of-idr-100-mill",
  ],
  [
    "immigration",
    "us-tightens-grip-on-visa-overstays-with-mandatory-bond-system",
  ],
  ["immigration", "visa-policy-of-indonesia-wikipedia"],
  [
    "lifestyle",
    "5-ways-moving-to-europe-changed-my-perspective-on-life-by-tim-groot-mar-2026-medium",
  ],
  [
    "lifestyle",
    "bali-cracks-down-on-unruly-tourists-governor-koster-issues-new",
  ],
  ["lifestyle", "djokovic-and-the-esoteric-by-corvath-draemir"],
  ["lifestyle", "expat-life-in-bali"],
  ["lifestyle", "indonesia-puts-moratorium-on-new-bali-hotels-amid"],
  ["lifestyle", "smiling-stairway-and-silly-stories-travel-tales-and-mishaps"],
  [
    "lifestyle",
    "tougher-citizenship-rules-in-bali-what-tourists-and-expats-need-to-know",
  ],
  [
    "social_media",
    "blak-blakan-adi-prayitno-soal-program-presiden-prabowo-hingga-ikn-profiling-2029-istana-presiden",
  ],
  [
    "social_media",
    "mengingat-momen-jokowi-dan-prabowo-saat-ingin-gelar-upacara-hut-ke-80-ri-di-ikn-istana-presiden",
  ],
  [
    "tax-legal",
    "3-digital-nomads-share-the-career-pivots-that-led-them-to-bali-business-insider",
  ],
  ["tax-legal", "bali-digital-nomad-visa-guide-2024-pumble"],
  [
    "tax-legal",
    "imbas-konflik-timur-tengah-270-wna-di-bali-ajukan-izin-tinggal-darurat-kalteng-lima",
  ],
  [
    "tax-legal",
    "indonesia-sepakat-bebaskan-pajak-jasa-digital-perusahaan-perusahaan-as-di-tanah-air",
  ],
  ["tax-legal", "investment-climate-statements-custom-report-excerpts"],
  [
    "tax-legal",
    "jamaicas-digital-nomad-opportunity-more-than-tourism-top-7-industries-to-benefit-silicon-caribe-caribbean-tech-news-and-",
  ],
  ["tax-legal", "the-best-places-to-be-a-6-figure-nomad-in-2025"],
  [
    "tax-legal",
    "uk-joins-canada-germany-india-saudi-arabia-oman-indonesia-and-more-countries-in-emergency-agreement-as-uae-implements-me",
  ],
  [
    "tax-legal",
    "understanding-the-new-usindonesia-trade-agreement-and-what-it-means-for-businesses-assegaf-hamzah-partners",
  ],
  ["tax-legal", "worldwide-personal-tax-and-immigration-guide"],
];

// These two existing twins belong to touched base families but have no facts
// entry in the fresh plan. Pin them visibly instead of editing an unplanned
// line or silently pretending that the legacy ending is a whole sentence.
const outOfPlanLegacyEndings = new Map<string, string>([
  [
    "immigration/ditjen-imigrasi-dan-kemenlu-inisiasi-penerbitan-paspor-dinas-dan-diplomatik-di-kantor-imigrasi-direktorat-jenderal-imigr.ru.mdx",
    "выдаваемым...",
  ],
  [
    "tax-legal/investment-climate-statements-custom-report-excerpts.fr.mdx",
    "spécifique n'",
  ],
]);

// Same terminal rule used by news-bases-complete-sentence.truth.test.ts.
const END_BODY = /[.!?…»”"]\s*(\*\*)?\s*$/;

function isFiveLanguageArticle(file: string): boolean {
  if (!file.endsWith(".mdx")) return false;
  const locale = file.match(/\.([a-z]{2})\.mdx$/)?.[1];
  return locale === undefined || ["id", "it", "fr", "ru"].includes(locale);
}

function articleFiles(root: string): string[] {
  const found: string[] = [];
  for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
    const target = path.join(root, entry.name);
    if (entry.isDirectory()) found.push(...articleFiles(target));
    else if (entry.isFile() && isFiveLanguageArticle(entry.name))
      found.push(target);
  }
  return found;
}

function isProseLine(line: string): boolean {
  const text = line.trim();
  if (!text || text.startsWith("#") || text === "---") return false;
  if (/^(?:[-+*]\s|\d+[.)]\s|[|<>!`{}]|\/>)/.test(text)) return false;
  return true;
}

function factsProseLines(raw: string): string[] {
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  const headings = lines
    .map((line, index) => (line.startsWith("## ") ? index : -1))
    .filter((index) => index >= 0);
  const start = headings[1];
  if (start === undefined) return [];
  const end = lines.findIndex(
    (line, index) => index > start && line.trim() === "---",
  );
  const block = lines.slice(start + 1, end < 0 ? lines.length : end);
  return block.filter(isProseLine);
}

describe("Facts whole-sentence helpers", () => {
  it("flags guilty cut lines at the generator boundary", () => {
    for (const length of [499, 500]) {
      const line = "A".repeat(length);
      expect(Array.from(line).length).toBe(length);
      expect(END_BODY.test(line)).toBe(false);
    }
  });

  it("accepts abbreviations, parentheses, closed bold, and quotes", () => {
    expect(END_BODY.test("The filing names PT Example Tbk.")).toBe(true);
    expect(END_BODY.test("The filing is complete (with the annex).")).toBe(
      true,
    );
    expect(END_BODY.test("**The filing is complete.**")).toBe(true);
    expect(END_BODY.test("The authority said “complete.”")).toBe(true);
  });

  it("keeps the last prose sentence when a list follows", () => {
    const raw =
      "## TL;DR\n\n**Done.**\n\n---\n\n## Facts\n\nThe filing is complete.\n\n- First item\n- Second item\n\n---\n";
    expect(factsProseLines(raw)).toEqual(["The filing is complete."]);
  });
});

describe("all five-language Facts blocks avoid the 499/500 cut signature", () => {
  it("has no generator-boundary prose line without final punctuation", () => {
    const guilty: string[] = [];
    for (const file of articleFiles(articlesRoot)) {
      const lines = factsProseLines(fs.readFileSync(file, "utf8"));
      for (const line of lines) {
        const text = line.trimEnd();
        if (
          [499, 500].includes(Array.from(text).length) &&
          !END_BODY.test(text)
        ) {
          guilty.push(
            `${path.relative(articlesRoot, file)}: ${text.slice(-80)}`,
          );
        }
      }
    }
    expect(guilty).toEqual([]);
  });
});

describe("FIX-1212 Q7 touched Facts families end on whole sentences", () => {
  for (const [category, slug] of touchedFactsFamilies) {
    for (const locale of locales) {
      const file = path.join(articlesRoot, category, `${slug}${locale}.mdx`);
      if (!fs.existsSync(file)) continue;
      const relative = path.relative(articlesRoot, file);
      const legacyEnding = outOfPlanLegacyEndings.get(relative);
      if (legacyEnding) {
        it(`${slug}${locale} keeps its explicit out-of-plan legacy ending`, () => {
          const prose = factsProseLines(fs.readFileSync(file, "utf8"));
          expect(prose[prose.length - 1]?.endsWith(legacyEnding)).toBe(true);
        });
        continue;
      }
      it(`${slug}${locale} ends with sentence punctuation`, () => {
        const prose = factsProseLines(fs.readFileSync(file, "utf8"));
        const last = prose[prose.length - 1] ?? "";
        expect(last, `${relative}: ${last.slice(-80)}`).toMatch(END_BODY);
        expect(last.endsWith("...")).toBe(false);
      });
    }
  }

  it("pins the complete base-level family inventory", () => {
    expect(touchedFactsFamilies).toHaveLength(121);
    for (const [category, slug] of touchedFactsFamilies) {
      expect(
        fs.existsSync(path.join(articlesRoot, category, `${slug}.mdx`)),
      ).toBe(true);
    }
  });
});
