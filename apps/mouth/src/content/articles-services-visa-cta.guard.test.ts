import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * DK-16: ranking KITAS articles did not link to the service page that sells
 * it. /services/kitas does not exist yet, so each English article now
 * carries one InfoCard that links to /services/visa, with no price and no
 * figure in the card. Same pattern as articles-services-company-cta.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow.
 */
const ARTICLES = [
  "immigration/kitas-extension-renewal-guide.mdx",
  "immigration/kitas-renewal-denied-common-reasons.mdx",
  "immigration/indonesia-visa-timeline-comparison.mdx",
  "immigration/e25b-director-kitas-guide.mdx",
  "immigration/e28a-investor-kitas-guide.mdx",
  "immigration/e23-employee-kitas-guide.mdx",
  "immigration/director-vs-employee-kitas.mdx",
  "immigration/e31b-spouse-dependent-kitas-guide.mdx",
  "immigration/golden-visa-indonesia-complete-guide.mdx",
  // Five spouse, child, family and investor KITAS guides (Ahrefs gap, 2 Dec 2026).
  "immigration/e31a-spouse-visa-married-expats-can-work-in-indonesia-without-a-sponsor.mdx",
  "immigration/e31e-child-dependent-kitas-guide.mdx",
  "immigration/family-reunification-indonesia.mdx",
  "immigration/indonesia-family-kitas-2026-what-spouses-and-dependents-must-know.mdx",
  "immigration/from-c12-to-e28a-indonesias-investor-kitas-pathway-for-pt-pma-shareholders.mdx",
];
// Five Golden Visa guides (7 Dec 2026). No golden-visa slug exists under
// /services, so they link to /services/visa. A topic word the card itself does
// not contain. No twin is pinned by a test.
const GOLDEN_VISA_GUIDES: [file: string, topic: string][] = [
  ["immigration/golden-visa-2026-updates.mdx", "Imigrasi"],
  ["immigration/golden-visa-investment-vehicles.mdx", "government bonds"],
  ["immigration/golden-visa-case-studies-indonesia.mdx", "Tech Entrepreneur"],
  [
    "immigration/indonesia-golden-visa-rules-tightened-what-changed-and-what-it-costs.mdx",
    "KITAP",
  ],
  [
    "immigration/indonesia-golden-visa-2025-no-sponsor-no-merp-usd-25m-minimum.mdx",
    "MERP",
  ],
];
// Five evergreen visa and entry guides (3 Dec 2026). Not all of them mention
// KITAS, so each carries a topic word the card itself does not contain as its
// positive control. Their twins are not pinned to the English body by any test.
const ENTRY_GUIDES: [file: string, topic: string][] = [
  [
    "immigration/apply-golden-visa-for-indonesia-long-term-stay-bali-visas.mdx",
    "Golden Visa",
  ],
  ["immigration/au-pair-visa-indonesia.mdx", "nanny"],
  [
    "immigration/bali-immigration-law-what-expats-need-to-know-in-2026.mdx",
    "Imigrasi",
  ],
  [
    "immigration/bali-2026-the-rules-every-visitor-must-know-before-landing.mdx",
    "deportation",
  ],
  ["immigration/airport-procedures.mdx", "Ngurah Rai"],
  // Five KITAS and e-Visa guides (Ahrefs gap, 4 Dec 2026), same rule: a topic
  // word the card itself does not contain. No twin is pinned by a test.
  [
    "immigration/indonesia-investor-kitas-the-complete-immigration-playbook-for-2025.mdx",
    "PT PMA",
  ],
  [
    "immigration/indonesias-e-visa-overhaul-what-every-foreign-national-must-know-in-2026.mdx",
    "e-VOA",
  ],
  [
    "immigration/kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life.mdx",
    "KITAP",
  ],
  [
    "immigration/indonesias-kitas-work-visa-what-foreign-workers-must-know-in-2026.mdx",
    "RPTKA",
  ],
  [
    "immigration/indonesia-kills-online-only-visa-extensions-what-the-june-2025-shift-means.mdx",
    "Circular Letter",
  ],
  // Five KITAS status-change guides (7 Dec 2026): address or sponsor change,
  // visitor to resident, divorce and overstay. A topic word the card itself
  // does not contain. No twin is pinned by a test.
  [
    "immigration/changing-address-or-sponsor-on-kitas-timelines-offices.mdx",
    "Kantor Imigrasi",
  ],
  [
    "immigration/from-visitor-to-resident-bali-visas-vskitas.mdx",
    "digital nomads",
  ],
  ["immigration/divorce-kitas-implications.mdx", "custody"],
  [
    "immigration/divorce-in-indonesia-what-happens-to-your-spouse-kitas-e31a.mdx",
    "E31A",
  ],
  [
    "immigration/bali-overstay-case-visa-validity-stay-permit-checks.mdx",
    "overstay",
  ],
  // Five long multi-company, address-change, work-permit and RPTKA guides
  // (14 Dec 2026). A topic word the card itself does not contain. No test
  // names these files, so only the English files change. Skipped:
  // immigration-lounge-bali-malls-2026, whose English file is written in
  // Italian.
  ["immigration/multiple-kitas-indonesia.mdx", "holding company"],
  ["immigration/kitas-address-change-procedure.mdx", "SKTT"],
  ["immigration/work-permit-timeline.mdx", "Rush"],
  ["immigration/work-permit-costs.mdx", "DKP-TKA"],
  ["immigration/rptka-imta-explained.mdx", "Notifikasi"],
  // Five bridging, residency, C1 crackdown, investor-permit and holiday-closure
  // guides (8 Dec 2026). A topic word the card itself does not contain. No twin
  // is pinned by a test.
  ["immigration/bridging-visa-indonesia.mdx", "KITAP"],
  [
    "immigration/bali-residency-in-2025-2026-which-visa-actually-works-for-you.mdx",
    "B211A",
  ],
  [
    "immigration/bali-cracks-down-pt-pma-shareholders-banned-from-c1-visa-extensions.mdx",
    "Permenkumham",
  ],
  [
    "immigration/bali-investor-itas-visa-agency-deportation-case-november-2026.mdx",
    "E28A",
  ],
  [
    "immigration/bali-immigration-offices-close-for-holidays-plan-visa-services-now.mdx",
    "overstay",
  ],
  // Five work-permit, crackdown and permit-service guides (9 Dec 2026), three
  // of them filed under tax-legal/. A topic word the card itself does not
  // contain. No twin is pinned by a test.
  [
    "tax-legal/bali-cracks-down-on-influencer-barter-deals-work-permit-or-deportation.mdx",
    "barter",
  ],
  [
    "tax-legal/bali-cracks-down-social-media-work-on-tourist-visas-risks-deportation.mdx",
    "Instagram",
  ],
  [
    "tax-legal/bali-halts-emergency-stay-permits-for-foreigners-in-immigration-crackdown.mdx",
    "emergency",
  ],
  ["immigration/business-visit-vs-work-visa-indonesia-guide.mdx", "B211"],
  [
    "immigration/bali-immigration-brings-permit-services-to-discovery-mall.mdx",
    "Discovery Mall",
  ],
  // Five long digital-service, emergency, entry-type, exit permit and
  // permanent residence guides (9 Dec 2026). A topic word the card itself does
  // not contain. Their twins carry a source_sha256 that no test pins, so only
  // the English files change.
  ["immigration/ina-digital-immigration-indonesia-2026.mdx", "Autogate"],
  ["immigration/emergency-visa-procedures-indonesia-guide.mdx", "embassy"],
  [
    "immigration/multiple-entry-vs-single-entry-visa-indonesia.mdx",
    "single-entry",
  ],
  ["immigration/stm-exit-reentry-permit-guide.mdx", "re-entry"],
  ["immigration/kitap-permanent-residence-guide.mdx", "KITAP"],
  // Five long document-check, border-run, blacklist, passport-renewal and
  // RPTKA guides (10 Dec 2026). A topic word the card itself does not contain.
  // No twin is pinned by a test, so only the English files change.
  [
    "immigration/immigration-checks-documents-carry-indonesia.mdx",
    "Kantor Imigrasi",
  ],
  ["immigration/border-runs-indonesia-reality-check-2026.mdx", "Changi"],
  ["immigration/indonesia-immigration-blacklist-guide.mdx", "Cekal"],
  ["immigration/passport-renewal-active-kitas-guide.mdx", "new passport"],
  ["immigration/rptka-foreign-worker-plan-guide.mdx", "DKP-TKA"],
  // Five long reporting, overstay, conversion, sponsor-transfer and fines
  // guides (11 Dec 2026). A topic word the card itself does not contain.
  // Skipped: visa-free-vs-evoa and kitas-cancellation (their translations'
  // source_sha256 is pinned by b1-guides.truth.test.ts), e33g-remote-worker
  // (pinned by tax-accounting-prices.truth.test.ts) and second-home-visa
  // (already ends with its own /visa/second-home call to action).
  ["immigration/wajib-lapor-reporting-obligations-guide.mdx", "Wajib Lapor"],
  ["immigration/visa-overstay-penalties-indonesia-guide.mdx", "detention"],
  ["immigration/kitas-upgrade-downgrade-conversion.mdx", "downgrade"],
  ["immigration/kitas-transfer-change-sponsor.mdx", "IMTA"],
  ["immigration/immigration-fines-penalties-complete.mdx", "deportation"],
  // Five long overstay, agent-or-DIY, photo, lost-passport and student-visa
  // guides (14 Dec 2026). A topic word the card itself does not contain. No
  // test names these files, so only the English files change.
  ["immigration/overstay-case-studies-resolution.mdx", "Case Study"],
  ["immigration/visa-agent-vs-diy-indonesia.mdx", "DIY"],
  ["immigration/kitas-photo-biometric-requirements.mdx", "biometric"],
  ["immigration/lost-passport-active-kitas.mdx", "police report"],
  ["immigration/e31-student-visa-indonesia.mdx", "E31"],
  // Five long dependent, retirement, school-child, working and influencer
  // guides (15 Dec 2026). A topic word the card itself does not contain. No
  // test names these files, so only the English files change.
  [
    "immigration/indonesias-dependent-kitas-overhauled-what-spouses-and-families-must-know-in-2025.mdx",
    "TIMPORA",
  ],
  [
    "immigration/indonesias-retirement-kitas-the-definitive-guide-for-expats-over-55.mdx",
    "pension",
  ],
  [
    "immigration/indonesia-updates-e30a-student-visa-rules-for-expat-school-children-from-june-8.mdx",
    "kindergarten",
  ],
  [
    "immigration/working-kitas-e23-indonesias-revised-legal-framework-explained.mdx",
    "RPTKA",
  ],
  [
    "immigration/indonesia-tightens-grip-on-influencers-working-on-tourist-visas.mdx",
    "B211A",
  ],
];
const CASES: [file: string, topic: string][] = [
  ...ARTICLES.map((file): [string, string] => [file, "KITAS"]),
  ...ENTRY_GUIDES,
  ...GOLDEN_VISA_GUIDES,
];
// A self-closing <InfoCard ... /> (a summary card) is not a card body: the
// opening tag must not end in "/>", or the match would run on into the next
// card's closing tag.
const CARD = /<InfoCard\b[^>]*(?<!\/)>[\s\S]*?<\/InfoCard>/g;
const LINK = "](/services/visa)";

const cardsWithLink = (src: string) =>
  [...src.matchAll(CARD)].map((m) => m[0]).filter((c) => c.includes(LINK));

describe.each(CASES)("%s links to /services/visa", (file, topic) => {
  const src = readFileSync(join(__dirname, "articles", file), "utf8");

  it(`positive control: the article is read and talks about ${topic}`, () => {
    expect(src).toContain(topic);
  });

  it("has exactly one link, inside one InfoCard", () => {
    expect(src.split(LINK).length - 1).toBe(1);
    expect(cardsWithLink(src)).toHaveLength(1);
  });

  it("the card carries no price or figure", () => {
    const [card] = cardsWithLink(src);
    expect(card).toBeDefined();
    expect(card).not.toMatch(/\d|IDR|USD|Rp/);
  });
});
