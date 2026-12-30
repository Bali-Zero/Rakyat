import {
  familyPermitNote,
  familyAgeCheck,
  separateVisit,
} from "./family-dates";
import { evaluationDeadline } from "./evaluation-expiry";
import {
  requireEngineResponse,
  validDurationBlock,
  VisaOracleResponseError,
} from "./engine-response";
import {
  annualD12,
  documentedD12Terms,
  investmentVisit,
} from "./investment-visit";
import { initialStay } from "./stay-details";
import { isTransitionalStay, mapStayDays } from "./fact-mapper";
import {
  QUESTIONS,
  questionPromptI18nKey,
  usesGeneralSponsorQuestion,
  isLocallyPaidBusinessVisit,
  isPreinvestmentBusinessVisit,
  type OracleFacts,
} from "./tree";
import {
  E28A_OWN_SHAREHOLDING_THRESHOLD_IDR,
  E28A_PAID_UP_CAPITAL_THRESHOLD_IDR,
} from "./investment-thresholds";
import {
  depositBasisDecisivelyNotChosen,
  resolveConservativeAnswers,
} from "./fact-mapper";
import { followUpPrerequisitesMet, walkQuestionIds } from "./flow";
import { translate, type I18nKey } from "./i18n";
import { trustedPrimarySourceUrl } from "./trusted-source-url";
import { emitVisaOracleTelemetry } from "./telemetry";
import type {
  InterviewAssumption,
  LocalizedText,
  OperationalAvailabilityStatus,
  OutcomeCandidate,
  OutcomeDocument,
  OutcomeMissingInput,
  OutcomeNextSteps,
  OutcomePrice,
  OutcomeReason,
  OutcomeSource,
  OutcomeTimeline,
  OutcomeDuration,
  OutcomeViewModel,
  NoSupportedPathAlternative,
  ServiceAvailabilityStatus,
} from "./outcome-view-model";
import type {
  VisaOracleCandidateDisplay,
  VisaOracleEvaluateResponse,
  VisaOracleSourceRecord,
} from "./visa-oracle-contract";

const text = (en: string, id: string): LocalizedText => ({ en, id });

const SPOUSAL_WORK_ARTICLE_61_COPY = text(
  "Article 61 of UU 6/2011 allows qualifying mixed-marriage stay-permit holders to work and/or conduct business to support themselves or their family. This assessment does not verify the separate requirements, if any, for employment or self-employment/business.",
  "Pasal 61 UU 6/2011 memperbolehkan pemegang izin tinggal yang memenuhi kategori perkawinan campur untuk melakukan pekerjaan dan/atau usaha guna memenuhi kebutuhan hidupnya dan/atau keluarganya. Penilaian ini tidak memverifikasi persyaratan terpisah, jika ada, untuk hubungan kerja atau usaha mandiri.",
);

const KITAP_TWO_YEAR_MARRIAGE_AND_INTEGRATION_COPY = text(
  "Article 60(2) of UU 6/2011 requires two years of marriage and a signed Pernyataan Integrasi for a mixed-marriage KITAP. These prerequisites are not verified by this assessment.",
  "Pasal 60 ayat (2) UU 6/2011 mensyaratkan usia perkawinan mencapai dua tahun dan Pernyataan Integrasi yang ditandatangani untuk KITAP perkawinan campur. Penilaian ini belum memverifikasi kedua prasyarat tersebut.",
);

type OutcomeStateName = OutcomeViewModel["state"];

const step = (
  id: string,
  en: string,
  idText: string,
): OutcomeNextSteps[number] => ({ id, title: text(en, idText) });

// Shared by the generic NO_SUPPORTED_PATH list and the no-door list below,
// so the two can never drift apart in wording.
const TALK_TO_ADVISOR_STEP = step(
  "talk-to-advisor",
  "Talk to a Bali Zero advisor — some routes depend on facts this tool does not ask.",
  "Bicarakan dengan konsultan Bali Zero — beberapa jalur bergantung pada hal yang tidak ditanyakan alat ini.",
);
const KEEP_SUMMARY_STEP = step(
  "keep-summary-checked",
  "Keep this summary: it shows exactly what was checked.",
  "Simpan ringkasan ini: isinya menunjukkan apa saja yang sudah diperiksa.",
);

const NEXT_STEPS_BY_STATE: Record<OutcomeStateName, OutcomeNextSteps> = {
  SUPPORTED_CANDIDATES: [
    step(
      "keep-summary",
      "Keep this summary — it carries your decision reference.",
      "Simpan ringkasan ini — di dalamnya ada referensi keputusan Anda.",
    ),
    step(
      "send-to-advisor",
      "Send it to a Bali Zero advisor on WhatsApp: an advisor can go over the documents, the timing and the price with you.",
      "Kirim ke konsultan Bali Zero lewat WhatsApp: konsultan dapat membahas dokumen, jadwal, dan harganya bersama Anda.",
    ),
    step(
      "book-after-timing",
      "Book travel only once the timing is confirmed.",
      "Pesan perjalanan hanya setelah jadwalnya dipastikan.",
    ),
  ],
  NEEDS_INPUT: [
    step(
      "answer-missing-details",
      "Answer the missing details above.",
      "Lengkapi detail yang masih kurang di atas.",
    ),
    step(
      "run-check-again",
      "Run the check again — it takes a minute.",
      "Jalankan pemeriksaan lagi — hanya butuh semenit.",
    ),
    step(
      "send-what-you-have",
      "Or send what you have to a Bali Zero advisor.",
      "Atau kirim yang sudah ada ke konsultan Bali Zero.",
    ),
  ],
  HUMAN_REVIEW_REQUIRED: [
    step(
      "send-for-review",
      "Send this summary to a Bali Zero advisor — an advisor can look at your case with you.",
      "Kirim ringkasan ini ke konsultan Bali Zero — konsultan dapat meninjau kasus Anda bersama Anda.",
    ),
    step(
      "keep-documents-at-hand",
      "Keep your passport and current permit details at hand.",
      "Siapkan paspor dan detail izin tinggal Anda saat ini.",
    ),
    step(
      "no-travel-before-review",
      "Don't book travel until the review is done.",
      "Jangan pesan perjalanan sebelum peninjauan selesai.",
    ),
  ],
  NO_SUPPORTED_PATH: [
    step(
      "see-open-door",
      "Look at the open door above, if one is shown.",
      "Lihat alternatif di atas, jika ada.",
    ),
    TALK_TO_ADVISOR_STEP,
    KEEP_SUMMARY_STEP,
  ],
  TEMPORARILY_UNAVAILABLE: [
    step(
      "try-again-soon",
      "Try again in a few minutes.",
      "Coba lagi dalam beberapa menit.",
    ),
    step(
      "send-answers-if-failing",
      "If it keeps failing, send your answers to a Bali Zero advisor.",
      "Jika masih gagal, kirim jawaban Anda ke konsultan Bali Zero.",
    ),
    step(
      "no-travel-on-unfinished-check",
      "Don't book travel on an unfinished check.",
      "Jangan pesan perjalanan berdasarkan pemeriksaan yang belum selesai.",
    ),
  ],
};

/**
 * A1 (free visit) when it is the ONLY supported candidate. A1 costs Rp 0 and
 * carries no Bali Zero quote, so the generic "send it to an advisor for the
 * price and the timing" / "book travel only once the timing is confirmed"
 * steps would promise a quote that does not exist. Each step is quoted from
 * the official page https://www.imigrasi.go.id/wna/daftar-visa-indonesia/A1
 * (saved: research/visa/2026-10-14-v05-a1-page/a1-bebas-visa-wisata-*.txt):
 * passport :87 and return/onward ticket :88 (one step), 30 days and no extension or
 * conversion :75/:77, no selling or paid work :95. The page offers an
 * e-form only as one of two alternative routes, so no e-form step is made.
 */
const A1_ONLY_NEXT_STEPS: OutcomeNextSteps = [
  step(
    "free-visit-arrival-documents",
    "At arrival, show a valid passport with at least 6 months left before it expires, and a return ticket or a ticket onward to another country (the official page exempts transport crew who stop over to join their vessel and travel on).",
    "Saat kedatangan, tunjukkan paspor yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis, serta tiket kembali atau tiket terusan ke negara lain (halaman resmi mengecualikan awak alat angkut yang singgah untuk bergabung dengan kapalnya dan melanjutkan perjalanan).",
  ),
  step(
    "free-visit-thirty-days",
    "You can stay up to 30 days from the day you arrive. This stay cannot be extended or converted into another stay permit.",
    "Anda dapat tinggal maksimal 30 hari sejak tanggal kedatangan. Izin tinggal ini tidak dapat diperpanjang dan tidak dapat dialihkan menjadi izin tinggal lain.",
  ),
  step(
    "free-visit-no-selling-or-paid-work",
    "Do not sell goods or services, and do not receive payment or wages for work or business from anyone in Indonesia.",
    "Jangan menjual barang atau jasa, dan jangan menerima imbalan atau upah atas kerja atau usaha dari siapa pun di Indonesia.",
  ),
];

/**
 * The Bridging permit is onshore-only. Source: Imigrasi press release
 * 2024-04-24 (research/visa/2026-10-13-organ-reattest-seq29/text/
 * 3da72c7b-20261013T000748Z.txt:59): "hanya berlaku secara onshore ... Izin
 * tinggal ini tidak berlaku lagi apabila WNA keluar wilayah Indonesia."
 */
const BRIDGING_EXIT_WARNING_STEP = step(
  "bridging-do-not-leave-indonesia",
  "Do not leave Indonesia while the Bridging permit is in use: it stops being valid if you leave.",
  "Jangan keluar dari wilayah Indonesia selama Izin Tinggal Peralihan digunakan: izin ini tidak berlaku lagi apabila Anda keluar.",
);
const BRIDGING_ONLY_NEXT_STEPS: OutcomeNextSteps = [
  NEXT_STEPS_BY_STATE.SUPPORTED_CANDIDATES[0],
  BRIDGING_EXIT_WARNING_STEP,
  step(
    "bridging-send-to-advisor",
    "Send this summary to a Bali Zero advisor on WhatsApp: an advisor can go over your case with you.",
    "Kirim ringkasan ini ke konsultan Bali Zero lewat WhatsApp: konsultan dapat membahas kasus Anda bersama Anda.",
  ),
];
/** BRIDGING next to other products: the generic list with the exit warning in place of the travel-booking step. */
const BRIDGING_MIXED_NEXT_STEPS: OutcomeNextSteps = [
  NEXT_STEPS_BY_STATE.SUPPORTED_CANDIDATES[0],
  step(
    "bridging-do-not-leave-indonesia",
    "If you use the Bridging permit, do not leave Indonesia while it is in use: it stops being valid if you leave.",
    "Jika Anda menggunakan Izin Tinggal Peralihan, jangan keluar dari wilayah Indonesia selama izin itu digunakan: izin ini tidak berlaku lagi apabila Anda keluar.",
  ),
  NEXT_STEPS_BY_STATE.SUPPORTED_CANDIDATES[1],
];

/**
 * A NO_SUPPORTED_PATH that carries no alternative: the generic list's
 * "look at the open door above" would point at nothing, so it is dropped.
 */
const NO_PATH_WITHOUT_DOORS_NEXT_STEPS: OutcomeNextSteps = [
  TALK_TO_ADVISOR_STEP,
  KEEP_SUMMARY_STEP,
];

/**
 * The Second Home Studio-only hold routes to a self-serve calculator and by
 * design never promises a person's review, so it gets its own list.
 */
const STUDIO_NEXT_STEPS: OutcomeNextSteps = [
  step(
    "open-studio",
    "Open the Second Home Studio — it shows the routes and the numbers for your case.",
    "Buka Second Home Studio — di sana tampil jalur dan angkanya untuk kasus Anda.",
  ),
  step(
    "compare-guarantee-figure",
    "Compare the guarantee figure you declared with the thresholds shown there.",
    "Bandingkan angka jaminan yang Anda nyatakan dengan ambang batas yang ditampilkan di sana.",
  ),
  step(
    "return-with-updated-figure",
    "Come back with the updated figure, or send this summary to a Bali Zero advisor.",
    "Kembali dengan angka yang diperbarui, atau kirim ringkasan ini ke konsultan Bali Zero.",
  ),
];

/**
 * The single source of the "What to do next" list for every outcome state.
 * Exported so the gold-oracle SHADOW baseline (`preview-adapter.ts`) and the
 * client-side fallbacks (`outcome-fallbacks.ts`) reproduce the SAME copy a
 * real engine outcome carries — `shadow-parity.ts`'s `semanticProjection`
 * compares `nextSteps` verbatim (id/title/body), so independently worded
 * copy would read as a permanent mismatch on this axis alone.
 */
export function nextStepsFor(
  state: OutcomeStateName,
  options: {
    studioOnly?: boolean;
    noDoors?: boolean;
    /** Product codes of the SUPPORTED candidates, for product-aware steps. */
    productCodes?: readonly string[];
  } = {},
): OutcomeNextSteps {
  if (state === "SUPPORTED_CANDIDATES" && options.productCodes?.length) {
    const codes = options.productCodes;
    if (codes.every((code) => code === "A1")) return A1_ONLY_NEXT_STEPS;
    if (codes.every((code) => code === "BRIDGING")) {
      return BRIDGING_ONLY_NEXT_STEPS;
    }
    if (codes.includes("BRIDGING")) return BRIDGING_MIXED_NEXT_STEPS;
  }
  if (state === "HUMAN_REVIEW_REQUIRED" && options.studioOnly) {
    return STUDIO_NEXT_STEPS;
  }
  if (state === "NO_SUPPORTED_PATH" && options.noDoors) {
    return NO_PATH_WITHOUT_DOORS_NEXT_STEPS;
  }
  return NEXT_STEPS_BY_STATE[state];
}

/** A NO_SUPPORTED_PATH outcome whose `alternatives` list is empty. */
export function isNoPathWithoutDoors(outcome: OutcomeViewModel): boolean {
  return (
    outcome.state === "NO_SUPPORTED_PATH" && outcome.alternatives.length === 0
  );
}

const PUBLIC_ID = /^[a-z0-9]{16,20}$/;

/**
 * Human-readable copy for the pack's SUPPORT reason codes — the "why this
 * path is supported" line. Without it the UI printed the bare machine code
 * (`Verified reason: B1_VOA_ELIGIBLE`) on every candidate of every product.
 *
 * Each sentence is derived from the rule's own `when` clause and may claim
 * NOTHING the rule did not test. `PURPOSE_PRODUCT_MATCH` is deliberately
 * generic: 16 rules share that one code — employment, six family relations,
 * D1/D2/D12 multi-entry and study — so any specific sentence would be false
 * for fifteen of them.
 *
 * Unknown codes keep the existing `Verified reason: <code>` form rather than
 * degrading to a generic sentence: a code we have not written copy for is
 * still information, and silently blanking it would hide a new rule instead
 * of surfacing it. (The REVIEW map above chooses the opposite fallback on
 * purpose — there, a wrong-sounding specific is worse than a safe generic.)
 */
function usd(value: number, locale: "en-US" | "id-ID"): string {
  return `USD ${value.toLocaleString(locale)}`;
}

// Indonesian writes rupiah as "Rp", English as "IDR" (I-M02).
function idr(value: number, locale: "en-US" | "id-ID"): string {
  return `${locale === "id-ID" ? "Rp" : "IDR"} ${value.toLocaleString(locale)}`;
}

// Exported so `engine-adapter.test.ts` can pin these against the signed
// pack's own `el.e33.property-basis` / `el.e33.deposit-basis` `gte` values
// (same technique as fact-mapper.test.ts's "AMBIGUOUS_SPONSOR relation
// proxy tracks the signed pack") — a second copy of a number the pack owns
// is a silent-drift risk with a seq-21 threshold revision already in
// preparation, and a wrong VERDICT is caught by other tests while a stale
// NUMBER INSIDE A SENTENCE is not. Declared ahead of `SUPPORT_REASON_COPY`
// (D3c/C-D5, 2026-09-13) because the E33 Second Home entries below
// interpolate them instead of restating the digits a third time.
export const SECOND_HOME_PROPERTY_THRESHOLD_USD = 1_000_000;
export const SECOND_HOME_DEPOSIT_THRESHOLD_USD = 130_000;

// The retirement pair, pinned the same way. `RETIREMENT_INCOME_THRESHOLD_USD`
// is the monthly passive income below which `hf.e33e/e33f.retirement-income-
// below-minimum` (`lt`) excludes both retirement visas; the E33E deposit
// figure is `el.e33e.retirement`'s `secondhome.bank_deposit_usd` `gte`.
export const RETIREMENT_INCOME_THRESHOLD_USD = 3_000;
export const E33E_DEPOSIT_THRESHOLD_USD = 50_000;
export const E33G_ANNUAL_INCOME_THRESHOLD_USD = 60_000;
export {
  E28A_OWN_SHAREHOLDING_THRESHOLD_IDR,
  E28A_PAID_UP_CAPITAL_THRESHOLD_IDR,
};

// Visit-visa proof-of-funds minimums (V03, 2026-10-13). The signed pack models
// NO funds fact (its `el.d1/d2/d12-funds-*` rules test purpose/stay only), so
// these are not `gte` nodes: they are quoted from the official pages the
// rules cite, and engine-adapter.test.ts pins each constant to its rule id and
// to the source record (canonical_url) in the highest signed pack. Official
// text (imigrasi.go.id, snapshots 2026-10-13T00:07Z under
// research/visa/2026-10-13-organ-reattest-seq29/text/): D1 `ca5a2ce8-*.txt:86`
// and D2 `d3ad622e-*.txt:94` "rekening koran 3 bulan terakhir ... minimal
// USD2000"; D12 `5e64ec6b-*.txt:87` "... minimal USD5000".
export const D1_PROOF_OF_FUNDS_USD = 2_000;
export const D2_PROOF_OF_FUNDS_USD = 2_000;
export const D12_PROOF_OF_FUNDS_USD = 5_000;

// D23 "OPTION B-STUDIO" (2026-09-16): the one review reason code that routes
// to a self-serve page instead of a person — named here so OutcomeSheet.tsx
// never types the code or the route a second time.
export const SECOND_HOME_STUDIO_REVIEW_REASON_CODE =
  "SECOND_HOME_BELOW_THRESHOLD_STUDIO";
export const SECOND_HOME_STUDIO_URL = "/visa/second-home/studio";

/**
 * True when the Studio code is the ONLY review reason on a
 * `HUMAN_REVIEW_REQUIRED` outcome — the one case D23 "OPTION B-STUDIO"
 * forbids from reading as a human/consultant hold anywhere on the page.
 * Exported so `OutcomeSheet` (body copy + share text) and `OracleShell`'s
 * `VerdictReveal` call (headline + description) derive the SAME boolean
 * from the SAME outcome instead of two independent computations drifting
 * apart. A case that also carries a different review reason is deliberately
 * excluded — `reviewReasons.every(...)` on a mixed set is false, so that
 * case keeps the generic human wording (Studio link still shown alongside).
 * The length check is not redundant with the non-empty tuple type: that
 * tuple is a cast over the server's `review_reasons`, and `every` on an
 * empty list is true.
 */
export function isSecondHomeStudioOnly(outcome: OutcomeViewModel): boolean {
  return (
    outcome.state === "HUMAN_REVIEW_REQUIRED" &&
    outcome.reviewReasons.length > 0 &&
    outcome.reviewReasons.every(
      (reason) => reason.code === SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
    )
  );
}

// A3'-M (Slice A3'-M, M1): dead-end codes the mouth may show WITHOUT a
// decisive source ref, because no rule in the signed pack — today or ever
// — could name one for this answer: the pack does not decide it at all, so
// there is no rule reference to demand. Narrow by design:
// `requireDecisiveRefs` stays the default gate on every other
// NO_SUPPORTED_PATH code, and this exemption fires only when BOTH the code
// is listed here AND `source_refs` is actually empty — a listed code that
// arrives with a non-empty, non-decisive ref still throws
// `RESPONSE_INVARIANT`, because that shape is not the sourceless one this
// exemption exists for.
export const SOURCELESS_NO_PATH_CODES: ReadonlySet<string> = new Set([
  "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
]);

/**
 * The `lte` stay bounds the active pack (seq-28, `rulepack-prod-028.signed.json`)
 * checks on `intent.stay_days` for the four routes whose support reason
 * quotes one: `el.b1.tourism` 60, `el.c1.tourism-family` /
 * `el.c2.business` / `el.c6.social` 180. Copied once and pinned by
 * engine-adapter.test.ts the same way the Second Home thresholds are, so the
 * sentence cannot drift from the rule that decided.
 */
export const B1_MAX_STAY_DAYS = 60;
export const C1_MAX_STAY_DAYS = 180;
export const C2_MAX_STAY_DAYS = 180;
export const C6_MAX_STAY_DAYS = 180;

/**
 * E33-family (and, since I-M01, four E28 Golden Visa) reason-copy keys that NO signed pack at or after seq-28 emits
 * (PR-15 of the 2026-10-11 E33 audit, re-derived from the signed packs
 * themselves at seq-29, never typed from the audit's seq-28 reading).
 * engine-adapter.test.ts fails if a signed pack at seq >= 28 emits one of
 * them (it silently came back), and if a code the highest signed pack emits
 * loses its copy.
 *
 * Two kinds, because only one has a reason to keep its copy:
 * - REPLAYABLE: signed packs 6 and 7 still replay the code, so its copy stays
 *   in `SUPPORT_REASON_COPY` and the test fails if it is dropped.
 * - NEVER EMITTED: no signed pack has ever emitted the code, so it has no
 *   copy at all (a tombstone), and the test fails if a copy reappears. The
 *   E33F under-55 sentence said "discretionary" where the live rule
 *   `hf.e33f.age-below-55` EXCLUDES, so it was removed rather than kept.
 */
export const RETIRED_REPLAYABLE_SUPPORT_REASON_KEYS: readonly string[] = [
  "E33E_DEPOSIT_INCOME_BASIS_ADVISOR_CHECK",
  "E33G_INCOME_60K_ADVISOR_CHECK",
  // E28A own-shareholding re-key (seq-31): signed seq-28..30 still emit these
  // (`hf.e28a.total-investment-below-min`; `el.e28a.investment`'s SUPPORT code);
  // seq-31 emits E28A_OWN_SHAREHOLDING_BELOW_MIN / E28A_OWN_SHAREHOLDING_ELIGIBLE
  // instead, renamed because the sentences change meaning. See RETIRED_FROM_SEQUENCE.
  "E28A_TOTAL_INVESTMENT_BELOW_MIN",
  "E28A_INVESTMENT_ELIGIBLE",
];
/**
 * The first signed sequence that no longer emits a retired key. Keys absent from
 * this table were retired before seq-28 (the floor the "came back" check reads
 * from); a key retired later names its own sequence so the check does not call
 * the signed packs that legitimately still emit it a regression.
 */
export const RETIRED_FROM_SEQUENCE: Readonly<Record<string, number>> = {
  E28A_TOTAL_INVESTMENT_BELOW_MIN: 31,
  E28A_INVESTMENT_ELIGIBLE: 31,
};
export const RETIRED_NEVER_EMITTED_SUPPORT_REASON_KEYS: readonly string[] = [
  "E33B_EXPERTISE_QUALIFICATION_ADVISOR_CHECK",
  "E33F_AGE_UNDER_55_ADVISOR_CHECK",
  // E28 Golden Visa advisor checks (I-M01, 2026-10-15): added at seq-6 for four
  // USD bands the engine had no fact for, but no signed pack has ever emitted
  // them (older packs used *_MANUAL_CHECK, then the E28B/C/D/F *_ELIGIBLE
  // codes below). The E28D one also claimed a turnover check no rule makes.
  "E28B_USD_THRESHOLD_ADVISOR_CHECK",
  "E28C_USD_THRESHOLD_ADVISOR_CHECK",
  "E28D_USD_THRESHOLD_TURNOVER_ADVISOR_CHECK",
  "E28F_IKN_THRESHOLD_ADVISOR_CHECK",
];
export const RETIRED_SUPPORT_REASON_KEYS: readonly string[] = [
  ...RETIRED_REPLAYABLE_SUPPORT_REASON_KEYS,
  ...RETIRED_NEVER_EMITTED_SUPPORT_REASON_KEYS,
];

// The C12 product page lists a guarantor. PP 40/2023 art. 90 distinguishes
// filing from evidence of a guarantee. Never infer the filer or an exemption.
const c12Requirement = text(
  "Immigration’s C12 page lists a sponsor as a requirement.",
  "Halaman C12 Imigrasi mencantumkan penjamin sebagai persyaratan.",
);
const c12Check = text(
  "Ask Immigration who can apply and what proof you need.",
  "Tanyakan kepada Imigrasi siapa yang dapat mengajukan permohonan dan bukti apa yang diperlukan.",
);
const c12Support = {
  yes: text(
    "You said a company or guarantor confirmed support, but selected no sponsor for your stay. Check both answers and correct any mistakes.",
    "Anda menyatakan bahwa perusahaan atau penjamin sudah mengonfirmasi dukungan, tetapi memilih tanpa sponsor untuk masa tinggal Anda. Periksa kedua jawaban dan perbaiki jika ada yang keliru.",
  ),
  no: text(
    "You said support from a company or guarantor was unconfirmed and selected no sponsor for your stay.",
    "Anda menyatakan bahwa perusahaan atau penjamin belum mengonfirmasi dukungan dan memilih tanpa sponsor untuk masa tinggal Anda.",
  ),
  unsure: text(
    "You were unsure whether a company or guarantor had confirmed support and selected no sponsor for your stay.",
    "Anda belum yakin apakah perusahaan atau penjamin sudah mengonfirmasi dukungan dan memilih tanpa sponsor untuk masa tinggal Anda.",
  ),
};

function c12SupportReason(facts?: OracleFacts): LocalizedText | undefined {
  // Support for the process and sponsorship of the stay are separate answers.
  if (
    !facts ||
    !isPreinvestmentBusinessVisit(facts) ||
    facts.sponsor_category !== "NONE"
  )
    return undefined;
  const answer = facts.business_sponsor_confirmed;
  if (answer !== "yes" && answer !== "no" && answer !== "unsure")
    return undefined;
  const support = c12Support[answer];
  return text(
    `${c12Requirement.en} ${support.en} ${c12Check.en}`,
    `${c12Requirement.id} ${support.id} ${c12Check.id}`,
  );
}

export const SUPPORT_REASON_COPY: Record<string, LocalizedText> = {
  A1_BVK_ELIGIBLE: text(
    "Your nationality is on the visa-free (BVK) list for tourism or transit, and your stay is 30 days or less.",
    "Kewarganegaraan Anda ada dalam daftar bebas visa (BVK) untuk wisata atau transit, dan masa tinggal Anda 30 hari atau kurang.",
  ),
  B1_VOA_ELIGIBLE: text(
    `Your nationality is on the Visa on Arrival list for tourism, and your stay is ${B1_MAX_STAY_DAYS} days or less in total: the initial stay is 30 days, and it can be extended once, up to ${B1_MAX_STAY_DAYS} days.`,
    `Kewarganegaraan Anda ada dalam daftar Visa on Arrival untuk wisata, dan total masa tinggal Anda ${B1_MAX_STAY_DAYS} hari atau kurang: masa tinggal awal 30 hari, dan dapat diperpanjang satu kali hingga ${B1_MAX_STAY_DAYS} hari.`,
  ),
  C1_VISIT_ELIGIBLE: text(
    `A tourism or family visit with a planned total stay of ${C1_MAX_STAY_DAYS} days or less.`,
    `Kunjungan wisata atau keluarga dengan rencana total masa tinggal ${C1_MAX_STAY_DAYS} hari atau kurang.`,
  ),
  C2_BUSINESS_ELIGIBLE: text(
    `C2 covers business meetings and negotiations. The initial stay is 60 days. Staying longer requires an approved extension, up to ${C2_MAX_STAY_DAYS} days in total.`,
    `C2 mencakup rapat bisnis dan negosiasi. Masa tinggal awal 60 hari. Untuk tinggal lebih lama, perpanjangan harus disetujui, hingga total ${C2_MAX_STAY_DAYS} hari.`,
  ),
  C6_SOCIAL_ELIGIBLE: text(
    `A social or other stated purpose, with a confirmed sponsor and a planned total stay of ${C6_MAX_STAY_DAYS} days or less.`,
    `Tujuan sosial atau lainnya, dengan penjamin terkonfirmasi dan rencana total masa tinggal ${C6_MAX_STAY_DAYS} hari atau kurang.`,
  ),
  // RETIRED (replayable): last emitted by signed seq-30; seq-31 renames the SUPPORT code because the IDR 10bn test moves from company capital to the applicant's own shareholding (E28A_OWN_SHAREHOLDING_ELIGIBLE). See RETIRED_SUPPORT_REASON_KEYS.
  E28A_INVESTMENT_ELIGIBLE: text(
    "You committed to a PT PMA with paid-up capital of IDR 2.5 billion or more and total investment capital of IDR 10 billion or more.",
    "Anda berkomitmen pada PT PMA dengan modal disetor minimal Rp 2,5 miliar dan total modal investasi minimal Rp 10 miliar.",
  ),
  E28A_OWN_SHAREHOLDING_ELIGIBLE: text(
    `You personally own shares worth at least ${idr(E28A_OWN_SHAREHOLDING_THRESHOLD_IDR, "en-US")} in the PT PMA, and the company's paid-up capital meets the ${idr(E28A_PAID_UP_CAPITAL_THRESHOLD_IDR, "en-US")} minimum.`,
    `Anda sendiri memiliki saham senilai minimal ${idr(E28A_OWN_SHAREHOLDING_THRESHOLD_IDR, "id-ID")} di PT PMA, dan modal disetor perusahaan memenuhi batas minimal ${idr(E28A_PAID_UP_CAPITAL_THRESHOLD_IDR, "id-ID")}.`,
  ),
  E33E_RETIREMENT_ELIGIBLE: text(
    `Retirement, age 55 or over, with a deposit of ${usd(E33E_DEPOSIT_THRESHOLD_USD, "en-US")} or more held in your own name at a state bank, plus income or allowance of ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "en-US")} or more a month.`,
    `Pensiun, usia 55 tahun ke atas, dengan deposito minimal ${usd(E33E_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama sendiri di bank BUMN, ditambah penghasilan atau tunjangan minimal ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "id-ID")} per bulan.`,
  ),
  // PR-M (owner ruling 2026-09-27): neutral on purpose — no sponsor clause.
  // Rule packs <= 23 gate E33F on `family.sponsor_confirmed`; from seq-24 a
  // missing penjamin no longer excludes the route (the applicant stays a
  // candidate and the verdict carries `E33F_PENJAMIN_NOTE`), so this sentence
  // must not promise a sponsor the pack may not require.
  E33F_RETIREMENT_ELIGIBLE: text(
    "Retirement with income or allowance of USD 3,000 per month or more.",
    "Pensiun dengan penghasilan atau tunjangan minimal USD 3.000 per bulan.",
  ),
  // `hf.e33f.sponsor-required` (EXCLUDE, `family.sponsor_confirmed == false`)
  // — reachable via `no_path_reasons` since D3-3's retirement-basis
  // dead-end fix made a definitively-denied sponsor a decisive
  // NO_SUPPORTED_PATH outcome instead of leaving it unresolved. Previously
  // unreachable from any corpus walk, so it fell through `reasonMessage`'s
  // raw-code fallback with no test to catch it. PR-M: penjamin wording — an
  // E33F is sponsored by a penjamin (a licensed visa agency or a person), not
  // a family member, and Bali Zero can act as one. The code stays: rule packs
  // <= 23 emit it (from seq-24 the same walk stays an E33F candidate), and
  // engine-adapter.test.ts pins that the copy exists.
  SPONSOR_REQUIRED: text(
    "The Second Home Retirement Visa (E33F) needs a penjamin — a licensed visa agency or a person in Indonesia — to sponsor the application, and you told us you do not have one confirmed yet. Appointing a penjamin is what would open this route. Bali Zero can act as your penjamin.",
    "Visa Rumah Kedua Pensiun (E33F) memerlukan penjamin — biro visa berlisensi atau seseorang di Indonesia — untuk mensponsori pengajuan, dan Anda menyatakan belum memiliki penjamin yang dikonfirmasi. Menunjuk penjamin adalah yang akan membuka jalur ini. Bali Zero dapat bertindak sebagai penjamin Anda.",
  ),
  // PR-M: frontend-synthesized verdict note (no backend code, no source
  // refs), attached in `buildValidatedOutcome` when the E33F candidate is
  // present and the retirement penjamin answer was "no" / "not sure". It is
  // inert on rule packs <= 23 (a denied penjamin excludes E33F there) and
  // active from seq-24, which keeps that retiree an E33F candidate.
  E33F_PENJAMIN_NOTE: text(
    "A penjamin (licensed visa agency or person) must sponsor your E33F. Bali Zero can act as your penjamin.",
    "Visa E33F Anda harus disponsori oleh penjamin (biro visa berlisensi atau perorangan). Bali Zero dapat bertindak sebagai penjamin Anda.",
  ),
  E31A_FAMILY_SPONSOR_NOT_CONFIRMED: text(
    "Your E31A application requires a visa request letter from your Indonesian spouse. Confirm that they will provide it.",
    "Permohonan E31A Anda memerlukan surat permohonan visa dari pasangan WNI Anda. Pastikan pasangan Anda bersedia memberikannya.",
  ),
  VISITOR_ENTRY_NOT_ONSHORE_INVESTOR_CONVERSION: text(
    "An entry visit visa does not complete the investor conversion you requested inside Indonesia.",
    "Visa kunjungan untuk masuk tidak menyelesaikan alih status investor yang Anda minta di Indonesia.",
  ),
  E31A_SPOUSE_APPLICATION_SUPPORT_DECLINED: text(
    "Your Indonesian spouse declined to provide the visa request letter required for E31A.",
    "Pasangan WNI Anda menyatakan tidak bersedia memberikan surat permohonan visa yang diperlukan untuk E31A.",
  ),
  E28A_SPONSORING_COMPANY_DECLINED: text(
    "The company in which you hold the qualifying shares declined to sponsor your E28A application.",
    "Perusahaan tempat Anda memiliki saham yang memenuhi syarat menyatakan tidak bersedia mensponsori permohonan E28A Anda.",
  ),
  E28A_SPONSORING_COMPANY_NOT_CONFIRMED: text(
    "The Indonesian company in which you hold the qualifying shares must agree to sponsor your E28A application. Confirm this with the company before applying.",
    "Perusahaan Indonesia tempat Anda memiliki saham yang memenuhi syarat harus bersedia menjadi penjamin permohonan E28A Anda. Konfirmasikan kesediaannya kepada perusahaan sebelum mengajukan permohonan.",
  ),
  E33F_E33E_DEPOSIT_NOTE: text(
    `The 5-year E33E also needs a deposit of at least ${usd(E33E_DEPOSIT_THRESHOLD_USD, "en-US")} in your own name at an Indonesian state-owned bank.`,
    `Visa E33E 5 tahun juga memerlukan deposito minimal ${usd(E33E_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama Anda sendiri di bank milik negara Indonesia.`,
  ),
  E33_DEPOSIT_BASIS_ELIGIBLE: text(
    `Second Home on the deposit basis: ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")} or more held in your own name at a state bank.`,
    `Rumah Kedua berbasis deposito: minimal ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama sendiri di bank BUMN.`,
  ),
  E33_PROPERTY_BASIS_ELIGIBLE: text(
    `Second Home on the property basis: qualifying property valued at ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")} or more.`,
    `Rumah Kedua berbasis properti: properti memenuhi syarat senilai minimal ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}.`,
  ),
  REMOTE_WORK_ELIGIBLE: text(
    `You work remotely for a non-Indonesian employer, serve no Indonesian clients, take no Indonesian-source compensation, and have a salary or income of ${usd(E33G_ANNUAL_INCOME_THRESHOLD_USD, "en-US")} or more a year.`,
    `Anda bekerja jarak jauh untuk pemberi kerja non-Indonesia, tidak melayani klien Indonesia, tidak menerima kompensasi dari sumber Indonesia, dan memiliki gaji atau penghasilan minimal ${usd(E33G_ANNUAL_INCOME_THRESHOLD_USD, "id-ID")} per tahun.`,
  ),
  BRIDGING_DESTINATION_STATED: text(
    "You named a destination status other than the bridging permit itself, so a bridging route can be assessed.",
    "Anda menyebut status tujuan selain izin peralihan itu sendiri, sehingga jalur peralihan dapat dinilai.",
  ),
  C2_PREINVESTMENT_SURVEY_SINGLE_ENTRY_ONLY: text(
    "The C2 allows one entry. Your plan calls for several entries on the same visa.",
    "C2 hanya berlaku untuk satu kali masuk. Rencana Anda memerlukan beberapa kali masuk dengan visa yang sama.",
  ),
  C2_PREINVESTMENT_SURVEY_SPECIAL_ROUTE: text(
    "For site surveys or feasibility studies, we assess pre-investment visas. C2 can be considered if your trip also includes business meetings or negotiations.",
    "Untuk survei lokasi atau studi kelayakan, kami menilai visa prainvestasi. C2 dapat dipertimbangkan jika perjalanan Anda juga mencakup rapat bisnis atau negosiasi.",
  ),
  C12_GUARANTOR_REQUIRED: text(
    `${c12Requirement.en} ${c12Check.en}`,
    `${c12Requirement.id} ${c12Check.id}`,
  ),
  C12_SINGLE_ENTRY_PREINVESTMENT: text(
    "C12 covers a single visit for site surveys or a feasibility study. Immigration’s C12 page explains how a sponsor can apply for you.",
    "C12 mencakup satu kali kunjungan untuk survei lapangan atau studi kelayakan. Halaman C12 Imigrasi menjelaskan cara penjamin mengajukan permohonan untuk Anda.",
  ),
  PURPOSE_PRODUCT_MATCH: text(
    "Your stated purpose and the circumstances you confirmed match what this visa covers.",
    "Tujuan yang Anda nyatakan dan keadaan yang Anda konfirmasi sesuai dengan cakupan visa ini.",
  ),

  // --- Requirements ------------------------------------------------------
  // Until rule pack seq-6 these were HUMAN_REVIEW rules, so an applicant who
  // matched one was shown nothing at all. They never detected a defect: most
  // test only the purpose (`hr.d2-funds-usd-2000` is literally
  // `intent.purposes intersects [BUSINESS_MEETINGS]` and reads no funds
  // fact). They are conditions attached to an offer, and the sentence must
  // read as one -- it may still claim NOTHING the rule did not test, so none
  // of these says the applicant HAS met the requirement.
  CV_REQUIRED: text(
    "You will need to provide a CV with your application.",
    "Anda perlu melampirkan CV pada permohonan Anda.",
  ),
  ITINERARY_REQUIRED: text(
    "You will need to provide a travel itinerary with your application.",
    "Anda perlu melampirkan rencana perjalanan pada permohonan Anda.",
  ),
  // One key serves D1, D2 and D12. The official pages (D1 `ca5a2ce8-*.txt:91-92`,
  // D2 `d3ad622e-*.txt:99-100`, D12 `5e64ec6b-*.txt:92`): an institution's
  // letter, invitation or correspondence; D1/D2 ALSO accept a letter from an
  // Indonesian-citizen spouse or parent (with a family card). D12 does not.
  SUPPORT_LETTER_REQUIRED: text(
    "You will need a letter, invitation or correspondence from a government agency or private institution explaining its link to you. For the D1 and D2 visit visas, a letter from an Indonesian-citizen spouse or parent also qualifies.",
    "Anda memerlukan surat keterangan, undangan, atau korespondensi dari instansi pemerintah atau lembaga swasta yang menjelaskan hubungannya dengan Anda. Untuk visa kunjungan D1 dan D2, surat dari suami/istri atau orang tua WNI juga dapat diterima.",
  ),
  // Shared with E30/E30A/E30B: the official wording is "valid at least 6
  // months before it expires" (D1 `ca5a2ce8-*.txt:85`), not a check at entry.
  PASSPORT_VALIDITY_6_MONTHS_REQUIRED: text(
    "Your passport must have at least 6 months of validity remaining.",
    "Paspor Anda harus masih berlaku paling singkat 6 bulan.",
  ),
  // V03 (2026-10-13): the official pages state a funds minimum for D1, D2 and
  // D12 (see D1_PROOF_OF_FUNDS_USD above); the figure is attributed to the
  // page, never presented as something the rule tested.
  PROOF_OF_FUNDS_D1: text(
    `The official page asks for bank statements for the last 3 months of at least ${usd(D1_PROOF_OF_FUNDS_USD, "en-US")} (or the equivalent in another currency).`,
    `Halaman resmi mensyaratkan rekening koran 3 bulan terakhir sebesar minimal ${usd(D1_PROOF_OF_FUNDS_USD, "id-ID")} (atau setara dalam mata uang lain).`,
  ),
  PROOF_OF_FUNDS_D2: text(
    `The official page asks for bank statements for the last 3 months of at least ${usd(D2_PROOF_OF_FUNDS_USD, "en-US")} (or the equivalent in another currency).`,
    `Halaman resmi mensyaratkan rekening koran 3 bulan terakhir sebesar minimal ${usd(D2_PROOF_OF_FUNDS_USD, "id-ID")} (atau setara dalam mata uang lain).`,
  ),
  PROOF_OF_FUNDS_D12: text(
    `The official page asks for bank statements for the last 3 months of at least ${usd(D12_PROOF_OF_FUNDS_USD, "en-US")} (or the equivalent in another currency).`,
    `Halaman resmi mensyaratkan rekening koran 3 bulan terakhir sebesar minimal ${usd(D12_PROOF_OF_FUNDS_USD, "id-ID")} (atau setara dalam mata uang lain).`,
  ),
  REQ_FUNDS_2000: text(
    "You will need to show proof of funds.",
    "Anda perlu menunjukkan bukti dana.",
  ),
  // D3c/C-D5: same reasoning — `el.e30-living-cost-2000.*`'s `when` trees
  // test only purpose/admission/sponsor facts, no living-cost fact exists.
  LIVING_COST_USD2000: text(
    "You will need to show living costs for your studies.",
    "Anda perlu menunjukkan biaya hidup untuk masa studi Anda.",
  ),
  REQ_SPONSOR_ITAS_ITAP: text(
    "Your sponsor must hold a valid ITAS or ITAP.",
    "Penjamin Anda harus memiliki ITAS atau ITAP yang berlaku.",
  ),
  REQ_SPONSOR_MIXED_MARRIAGE: text(
    "This route runs through a mixed-marriage sponsor, whose status a Bali Zero advisor can verify.",
    "Jalur ini melalui penjamin perkawinan campur, yang statusnya dapat diverifikasi oleh konsultan Bali Zero.",
  ),
  REQ_MIXED_MARRIAGE_PARENTS: text(
    "This route requires a mixed-marriage parent relationship, which a Bali Zero advisor can verify from your documents.",
    "Jalur ini memerlukan hubungan orang tua perkawinan campur, yang dapat diverifikasi konsultan Bali Zero dari dokumen Anda.",
  ),
  REQ_STEP_PARENT_RELATION: text(
    "This route requires a step-parent relationship, which a Bali Zero advisor can verify from your documents.",
    "Jalur ini memerlukan hubungan orang tua tiri, yang dapat diverifikasi konsultan Bali Zero dari dokumen Anda.",
  ),
  MINOR_CONSENT_GUARDIAN: text(
    "As the applicant is a minor, guardian consent is required.",
    "Karena pemohon masih di bawah umur, diperlukan persetujuan wali.",
  ),
  // Keep the old key safe for persisted seq-5 decisions while seq-6 emits
  // the Article 61-specific key below.
  SPOUSAL_WORK_KEMENAKER_CAVEAT: SPOUSAL_WORK_ARTICLE_61_COPY,
  SPOUSAL_WORK_ARTICLE_61_CONTEXT: SPOUSAL_WORK_ARTICLE_61_COPY,
  // The second sentence is the compliance caveat the adversarial review of
  // 2026-09-06 (finding 2) required alongside the removal of `work_role`.
  // That question's five options could not identify a restricted position
  // and no rule in the pack read the fact, so it was a blanket hold rather
  // than a check — position eligibility is decided at the employer's RPTKA
  // step, and the result copy now says so instead of implying the
  // interview settled it.
  REQUIRED_RPTKA_APPROVAL: text(
    "Your employer must obtain RPTKA approval before this permit can be issued. Some positions are closed to foreign nationals; your employer's RPTKA determines which roles qualify.",
    "Pemberi kerja Anda harus memperoleh persetujuan RPTKA sebelum izin ini dapat diterbitkan. Beberapa jabatan tertutup bagi warga negara asing; RPTKA pemberi kerja Anda menentukan jabatan yang memenuhi syarat.",
  ),
  REQUIRED_DIPLOMAT_SPONSOR: text(
    "This permit requires a diplomatic mission as sponsor.",
    "Izin ini memerlukan perwakilan diplomatik sebagai penjamin.",
  ),
  REQUIRED_KDEI_SPONSOR: text(
    "This permit requires KDEI as sponsor.",
    "Izin ini memerlukan KDEI sebagai penjamin.",
  ),
  JABATAN_MUST_MATCH_KBLI: text(
    "Your job title must match the company's KBLI business activity.",
    "Jabatan Anda harus sesuai dengan bidang usaha KBLI perusahaan.",
  ),
  PROHIBITED_HR_ROLES_KEPMENAKER_349_2019: text(
    "Some human-resources roles are closed to foreign nationals under Kepmenaker 349/2019 — a Bali Zero advisor can check your specific job title against that list.",
    "Sebagian jabatan sumber daya manusia tertutup bagi warga negara asing menurut Kepmenaker 349/2019 — konsultan Bali Zero dapat memeriksa jabatan Anda terhadap daftar tersebut.",
  ),
  E23_REQUIRED_FOR_OPERATIONAL_WORK_EVEN_IF_DIRECTOR: text(
    "Operational work needs this work permit even when you are a shareholder-director or shareholder-commissioner.",
    "Pekerjaan operasional memerlukan izin kerja ini meskipun Anda pemegang saham dan direktur atau pemegang saham dan komisaris.",
  ),
  RESTRICTED_TO_DOMESTIC_HELPER: text(
    "This permit covers domestic-helper roles only.",
    "Izin ini hanya mencakup pekerjaan asisten rumah tangga.",
  ),
  KEK_INSTITUTION_ONLY: text(
    "This permit covers study at a KEK-based institution only.",
    "Izin ini hanya mencakup studi di lembaga berbasis KEK.",
  ),
  EXCHANGE_PROGRAM_ONLY: text(
    "This permit covers exchange programmes only.",
    "Izin ini hanya mencakup program pertukaran.",
  ),
  STUDY_PERMIT_KEMDIKBUD: text(
    "You will need a Kemdikbud study permit (izin belajar).",
    "Anda memerlukan izin belajar dari Kemdikbud.",
  ),
  C2_CORPORATE_SPONSOR_TYPE_VERIFICATION: text(
    "A Bali Zero advisor can verify that your sponsor is the right type of company for this visa.",
    "Konsultan Bali Zero dapat memverifikasi bahwa penjamin Anda adalah jenis perusahaan yang tepat untuk visa ini.",
  ),
  GOVT_INVITATION_REQUIRED: text(
    "This route requires an invitation from a central government body.",
    "Jalur ini memerlukan undangan dari instansi pemerintah pusat.",
  ),
  E33G_FOREIGN_EMPLOYMENT_AGREEMENT_REQUIRED: text(
    "The Remote Worker visa (E33G) requires an employment agreement with a company established outside Indonesia.",
    "Visa Pekerja Jarak Jauh (E33G) memerlukan perjanjian kerja dengan perusahaan yang didirikan di luar Indonesia.",
  ),
  FAMILY_REUNIFICATION_SPONSOR_EXCLUDED: text(
    "This family stay permit requires a sponsor who holds their own qualifying stay permit. Your sponsor holds a family reunification permit.",
    "Izin tinggal keluarga ini memerlukan sponsor dengan izin tinggal yang memenuhi syarat atas dasar lain. Sponsor Anda memegang izin tinggal penyatuan keluarga.",
  ),
  FAMILY_SPONSOR_SUPPORT_REQUIRED: text(
    "Your family sponsor needs to confirm their support for this application.",
    "Anggota keluarga yang menjadi sponsor perlu mengonfirmasi dukungannya untuk permohonan ini.",
  ),
  ORDINARY_FAMILY_GOLDEN_SPONSOR_EXCLUDED: text(
    "This ordinary family route is not available when the sponsor holds a Golden Visa.",
    "Jalur keluarga biasa ini tidak tersedia apabila sponsor memegang Golden Visa.",
  ),
  GUARANTEE_VALUE_MUST_BE_MAINTAINED: text(
    "The deposit or property value behind this permit must be maintained for as long as you hold it.",
    "Nilai deposito atau properti yang mendasari izin ini harus dipertahankan selama izin berlaku.",
  ),
  // The alias prevents historical seq-5 decisions from rendering the old,
  // incorrect "two years on this status" statement.
  KITAP_CONVERSION_TWO_YEAR_DOOR: KITAP_TWO_YEAR_MARRIAGE_AND_INTEGRATION_COPY,
  KITAP_TWO_YEAR_MARRIAGE_AND_INTEGRATION_NOT_VERIFIED:
    KITAP_TWO_YEAR_MARRIAGE_AND_INTEGRATION_COPY,
  BRIDGING_SOURCE_STATUS_VERIFY: text(
    "A Bali Zero advisor can verify your current immigration status before a bridging route is filed.",
    "Konsultan Bali Zero dapat memverifikasi status keimigrasian Anda saat ini sebelum jalur peralihan diajukan.",
  ),
  BRIDGING_OVERSTAY_SHIELD_PAYMENT_CHECK: text(
    "A Bali Zero advisor can check whether an overstay payment is due before the bridging permit shields your stay.",
    "Konsultan Bali Zero dapat memeriksa apakah ada pembayaran overstay yang terutang sebelum izin peralihan melindungi masa tinggal Anda.",
  ),

  // --- Advisor checks ----------------------------------------------------
  // Each names a threshold the engine has NO fact to test -- there is no
  // income field anywhere in `work.*`, and none for the Golden Visa USD
  // bands. Before seq-6 these rules walled the applicant instead of saying
  // so. Zero's ruling (2026-08-09): offer the route and name the check.
  // Where the figure is not in the rule itself it is deliberately NOT stated
  // here rather than guessed.
  // D3c/C-D5 (historical, written under seq-8..27): no rule in those signed
  // packs carried this reason code (no `E33G_INCOME_60K_ADVISOR_CHECK`
  // reason_code anywhere, and no fact held an ANNUAL income threshold).
  // E33G_INCOME_BELOW_THRESHOLD came in with seq-28 and carries into seq-29,
  // so the key below is RETIRED and kept only to replay old packs. Narrowed (PR-D3d,
  // 2026-09-13, fresh grader review): the pack's only income fact —
  // `secondhome.passive_monthly_income_usd`, gte 3000, on
  // `el.e33e.age-55-59-disputed-band` / `el.e33e.retirement` /
  // `el.e33f.retirement` — is a MONTHLY figure backing E33E/E33F retirement,
  // a different quantity from E33G's USD 60,000 PER YEAR; it does not back
  // this reason code, and its existence is what made the prior wording ("no
  // income fact exists") false — the true statement is the narrower one
  // above: no fact holds an ANNUAL income threshold. The conclusion is
  // unchanged: this figure is dropped — same "confirm the current figure"
  // template already used by the three sibling advisor checks below, for
  // the same reason.
  // RETIRED (replayable): last emitted by signed seq-7; seq-29 states the figure itself via E33G_INCOME_BELOW_THRESHOLD. See RETIRED_SUPPORT_REASON_KEYS.
  E33G_INCOME_60K_ADVISOR_CHECK: text(
    "This route has a minimum annual income threshold. We confirm the current figure and your evidence with one of our advisors.",
    "Jalur ini memiliki ambang penghasilan tahunan minimum. Kami memastikan angka terkini dan bukti Anda bersama konsultan kami.",
  ),
  // RETIRED (replayable): last emitted by signed seq-7. See RETIRED_SUPPORT_REASON_KEYS.
  E33E_DEPOSIT_INCOME_BASIS_ADVISOR_CHECK: text(
    "This route can be met on a deposit basis or an income or allowance basis. We work out which one fits you with one of our advisors.",
    "Jalur ini dapat dipenuhi berbasis deposito atau berbasis penghasilan atau tunjangan. Kami menentukan mana yang sesuai untuk Anda bersama konsultan kami.",
  ),
  E33E_AGE_55_59_ADVISOR_CHECK: text(
    "Between 55 and 59 the age requirement for this route is read differently by different offices. We check how it currently applies to you.",
    "Antara usia 55 dan 59, persyaratan usia jalur ini ditafsirkan berbeda oleh kantor yang berbeda. Kami memeriksa penerapannya untuk Anda saat ini.",
  ),
  E33_PROPERTY_QUALIFICATION_ADVISOR_CHECK: text(
    "Whether your property qualifies for this route depends on how it is held and valued. We check it with one of our advisors.",
    "Apakah properti Anda memenuhi syarat untuk jalur ini bergantung pada bentuk kepemilikan dan penilaiannya. Kami memeriksanya bersama konsultan kami.",
  ),
  E31F_ADULT_AGE_ADVISOR_CHECK: text(
    "For an adult dependant, eligibility depends on age and relationship together. A Bali Zero advisor can check how it applies to you.",
    "Untuk tanggungan dewasa, kelayakan bergantung pada usia dan hubungan keluarga bersama-sama. Konsultan Bali Zero dapat memeriksa penerapannya untuk Anda.",
  ),
  E31J_DEPENDENCY_AGE_ADVISOR_CHECK: text(
    "Dependency at this age is assessed case by case. A Bali Zero advisor can check how it applies to you.",
    "Status ketergantungan pada usia ini dinilai per kasus. Konsultan Bali Zero dapat memeriksa penerapannya untuk Anda.",
  ),
  // EXCLUDE code (hf.e31c-marriage-not-registered, seq-10). Exclusion
  // reasons flow through the same reasonMessage fallback as candidate
  // reasons, so without this entry the raw code would render at a real
  // reader (Codex refuter finding 3 / Kimi finding 7, 2026-08-19).
  REQ_PARENTS_MARRIAGE_REGISTERED: text(
    "This route requires official proof of the parents' legally registered marriage. Without a registered marriage, this visa is not available.",
    "Jalur ini memerlukan bukti resmi perkawinan orang tua yang tercatat secara sah. Tanpa perkawinan tercatat, visa ini tidak tersedia.",
  ),
  // EXCLUDE code (hf.d2.indonesia-source-compensation, seq-20). The seq-20
  // fold compiles CL-D2-01's local-compensation prohibition for the first
  // time, so this code reaches the NO_SUPPORTED_PATH sheet through the same
  // `reasonMessage` fallback as every other reason — without this entry the
  // raw code would render at a real reader.
  BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED: text(
    "A business visit visa does not allow payment from an Indonesian source. Paid activity in Indonesia needs a work route.",
    "Visa kunjungan bisnis tidak mengizinkan pembayaran dari sumber di Indonesia. Aktivitas berbayar di Indonesia memerlukan jalur kerja.",
  ),
  // EXCLUDE codes reachable on a real dead end and UNCOPIED until 2026-09-13,
  // when a browser walk of the 15 no-path interviews read
  // `Verified reason: AGE_BELOW_55` back at a visitor. Each sentence states
  // the rule's OWN `when` clause (rulepack-prod-020.source.json) and nothing
  // more: `hf.e33e.age-below-55` / `hf.e33f.age-below-55` test
  // `derived.age_years < 55`; `hf.e33g.indonesian-employer` and
  // `hf.e33g.indonesian-source-compensation` test the two remote-work facts
  // by name; `hf.a1.not-bvk-nationality` tests membership of the visa-free
  // nationality list. The numbers and the lists belong to the signed pack —
  // none is restated here beyond the bound the code itself names.
  // Measured 2026-09-13 while probing the door rules: a declared Indonesian
  // nationality makes the pack answer this on every purpose. No corpus walk
  // carries it (every walk is IT), so it reached the reader as a raw code.
  APPLICANT_IS_INDONESIAN_CITIZEN: text(
    "You told us one of your nationalities is Indonesian. An Indonesian citizen does not apply for a visa to enter Indonesia.",
    "Anda menyampaikan bahwa salah satu kewarganegaraan Anda adalah Indonesia. Warga negara Indonesia tidak mengajukan visa untuk masuk ke Indonesia.",
  ),
  AGE_BELOW_55: text(
    "The retirement routes in our catalogue start at age 55, and the date of birth you gave is below that.",
    "Jalur pensiun dalam katalog kami dimulai pada usia 55 tahun, dan tanggal lahir yang Anda berikan berada di bawah usia tersebut.",
  ),
  INDONESIAN_EMPLOYER_NOT_ALLOWED: text(
    "You told us your employer is an Indonesian entity. The remote-work route covers work done for an employer outside Indonesia.",
    "Anda menyampaikan bahwa pemberi kerja Anda adalah badan usaha Indonesia. Jalur kerja jarak jauh mencakup pekerjaan untuk pemberi kerja di luar Indonesia.",
  ),
  INDONESIAN_SOURCE_COMPENSATION_BANNED: text(
    "You told us the pay for this activity comes from an Indonesian source. The remote-work route does not allow compensation paid from Indonesia.",
    "Anda menyampaikan bahwa bayaran untuk aktivitas ini berasal dari sumber di Indonesia. Jalur kerja jarak jauh tidak mengizinkan kompensasi yang dibayarkan dari Indonesia.",
  ),
  // The list stands in two acts, linked on the state's own database of laws:
  // the annex of Perpres 95/2024 and the additions of Permen Imipas 10/2026
  // (its title says «Penambahan»); together they are the passports of the
  // pack's rule hf.a1.not-bvk-nationality. The old address on imigrasi.go.id
  // now opens a page with no list. The list is named, not counted: the number
  // and members belong to the signed pack. Part B of the first annex names
  // holders of certain Singapore residence permits, which the engine does not ask.
  BVK_NATIONALITY_ONLY: text(
    "Visa-free entry (Bebas Visa Kunjungan) is open to the passports listed in Presidential Regulation 95/2024 (https://peraturan.bpk.go.id/Details/297164/perpres-no-95-tahun-2024) and to those added by Immigration Minister Regulation 10/2026 (https://peraturan.bpk.go.id/Details/352503/permen-imipas-no-10-tahun-2026). The passport you gave is on neither list. The first list also names holders of certain Singapore residence permits: if you hold one, an advisor can check it with you.",
    "Bebas Visa Kunjungan terbuka untuk paspor yang tercantum dalam Peraturan Presiden Nomor 95 Tahun 2024 (https://peraturan.bpk.go.id/Details/297164/perpres-no-95-tahun-2024) dan yang ditambahkan oleh Peraturan Menteri Imigrasi dan Pemasyarakatan Nomor 10 Tahun 2026 (https://peraturan.bpk.go.id/Details/352503/permen-imipas-no-10-tahun-2026). Paspor yang Anda berikan tidak tercantum dalam keduanya. Daftar pertama juga menyebut pemegang izin tinggal tertentu dari Singapura: jika Anda memilikinya, konsultan dapat memeriksanya bersama Anda.",
  ),
  D12_CUMULATIVE_STAY_ADVISOR_CHECK: text(
    "A D12 starts with up to 180 days and needs approval for its one extension of up to 180 more days. One continuous D12 stay cannot exceed 360 days; an advisor can check the applicable limit with you.",
    "D12 dimulai hingga 180 hari dan memerlukan persetujuan untuk satu perpanjangan hingga 180 hari lagi. Satu masa tinggal D12 berkelanjutan tidak dapat melebihi 360 hari; konsultan dapat memeriksa batas yang berlaku bersama Anda.",
  ),
  BRIDGING_T3_WINDOW_ADVISOR_CHECK: text(
    "The filing window for this bridging route is tight. A Bali Zero advisor can check your dates with you.",
    "Jendela pengajuan jalur peralihan ini sempit. Konsultan Bali Zero dapat memeriksa tanggal Anda bersama Anda.",
  ),
  // The engine's own OPERATIONAL fallback, emitted when NO_SUPPORTED_PATH is
  // reached with no named exclusion reason that belongs to this applicant
  // (evaluator.py `_fallback_no_path_reason`). It used to be unreachable in
  // practice — before the 2026-09-06 decisiveness reorder no interview walk
  // ended in NO_SUPPORTED_PATH at all — and would have rendered as the raw
  // `Verified reason: OPERATIONAL_...` code dump. It is now reachable, so it
  // gets a sentence. Deliberately NOT phrased as a legal conclusion: it says
  // no product COVERS the declared purposes, which is what the engine
  // actually established.
  OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES: text(
    "No visa in our catalogue covers the purpose you described. Bali Zero can review your case and suggest what to do next.",
    "Tidak ada visa dalam katalog kami yang mencakup tujuan yang Anda sebutkan. Bali Zero dapat meninjau kasus Anda dan menyarankan langkah selanjutnya.",
  ),

  // --- seq-21 (W-VO-S21, 2026-09-13): the nine products that had NO
  // eligibility rule at all until this pack, plus the two hard filters that
  // replace the OPERATIONAL sentence above on the three walks that used to
  // fall back to it. Every sentence states the rule's OWN `when` clause
  // (rulepack-prod-021.source.json) and nothing more, and each product name
  // is copied verbatim from that pack's `products[].names.en` / `.id` —
  // never shortened or re-described. No amount is restated for the four E28
  // routes: no source record in the pack states the Golden Visa USD
  // minimums, so the rule turns on a DECLARED "meets the published minimum"
  // and the copy says exactly that.
  // Each sentence restates the answers the rule checks (el.e23u.diplomatic-household:
  // sponsor.type = INDIVIDUAL AND sponsor.diplomatic_household = true;
  // el.e23v.trade-office: sponsor.type = GOVERNMENT AND sponsor.trade_office
  // = true, both rulepack-prod-028) as what the visitor told us, never as a
  // sponsor identity stated as law.
  E23U_DIPLOMATIC_HOUSEHOLD_ELIGIBLE: text(
    "You told us your sponsor is an individual and the role is in a foreign diplomat's household — the Working Visa — Foreign Diplomat House Assistant (E23U).",
    "Anda menyatakan penjamin Anda perorangan dan posisi ini berada di rumah tangga diplomat asing — Visa Kerja Asisten Rumah Tangga Diplomat Asing (E23U).",
  ),
  E23V_TRADE_OFFICE_ELIGIBLE: text(
    "You told us your sponsor is a government body and a foreign trade or economic representative office in Indonesia — the Working Visa — Trade and Economic Office (E23V).",
    "Anda menyatakan penjamin Anda instansi pemerintah dan kantor perwakilan dagang atau ekonomi asing di Indonesia — Visa Kerja Kantor Dagang dan Ekonomi (E23V).",
  ),
  E33A_GOVERNMENT_INVITATION_ELIGIBLE: text(
    "You told us you hold a written invitation from an Indonesian central-government body for your special expertise — the Second Home Visa — Special-Expertise Government Invitation (E33A). This government-invitation route is handled with a Bali Zero advisor.",
    "Anda menyampaikan bahwa Anda memiliki undangan tertulis dari instansi pemerintah pusat Indonesia atas keahlian khusus Anda — Visa Rumah Kedua Tenaga Ahli Undangan Pemerintah (E33A). Jalur undangan pemerintah ini ditangani bersama konsultan Bali Zero.",
  ),
  E33B_GOVERNMENT_COLLABORATION_ELIGIBLE: text(
    "You told us you have a confirmed collaboration commitment with an Indonesian government body or institution based on your special expertise — the Second Home Golden Visa — Special-Expertise Collaboration (E33B). This collaboration route is handled with a Bali Zero advisor.",
    "Anda menyampaikan bahwa Anda memiliki komitmen kolaborasi yang terkonfirmasi dengan instansi atau lembaga pemerintah Indonesia berdasarkan keahlian khusus Anda — Visa Rumah Kedua Kolaborasi Keahlian Khusus (E33B). Jalur kolaborasi ini ditangani bersama konsultan Bali Zero.",
  ),
  E33C_WORLD_FIGURE_INVITATION_ELIGIBLE: text(
    "You told us you have an invitation letter from an Indonesian central-government agency inviting you as a world figure — the Second Home Golden Visa — World-Figure Government Invitation (E33C). This government-invitation route is handled with a Bali Zero advisor.",
    "Anda menyampaikan bahwa Anda memiliki surat undangan dari instansi pemerintah pusat Indonesia yang mengundang Anda sebagai tokoh dunia — Visa Rumah Kedua Tokoh Dunia Undangan Pemerintah (E33C). Jalur undangan pemerintah ini ditangani bersama konsultan Bali Zero.",
  ),
  // E28B-F (I-M03, 2026-10-15): each sentence says only what the visitor
  // declared (the single "can you commit the page's minimum" answer) and what
  // the official page for that code asks. No US$ figure is named here (the
  // pack holds none), no turnover claim on E28D (its page has none; turnover
  // is E28B's audited-financials requirement), and the advisor is offered
  // ("can"), never promised a check.
  E28B_COMPANY_ESTABLISHMENT_ELIGIBLE: text(
    "You are establishing a company in Indonesia and told us you can commit the minimum the official page sets for it — the Investor Golden Visa — Company Establishment (E28B). The minimum for each length of stay is on https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28B, which also asks for audited proof of shareholding in a company outside Indonesia and of that company's turnover. A Bali Zero advisor can go through the amount and these documents with you.",
    "Anda mendirikan perusahaan di Indonesia dan menyatakan dapat berkomitmen pada batas minimum yang ditetapkan halaman resmi untuk jalur tersebut — Visa Investor Pendirian Perusahaan (E28B). Batas minimum untuk setiap lama tinggal ada di https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28B, yang juga meminta bukti kepemilikan saham pada perusahaan di luar Indonesia dan bukti omzet/penjualan perusahaan tersebut, yang tercantum dalam laporan keuangan yang telah diaudit. Konsultan Bali Zero dapat membahas jumlah dan dokumen ini bersama Anda.",
  ),
  E28C_CAPITAL_MARKET_ELIGIBLE: text(
    "You are investing only in capital-market instruments, without establishing a company, and told us your investment meets the minimum the official page sets for it — the Investor Golden Visa — Capital Market (E28C). The official page asks for proof that you own Indonesian government bonds, shares of companies listed in Indonesia, or mutual funds (or, for the longer stay, an apartment); the minimum for each length of stay is on https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28C. A Bali Zero advisor can go through the amount with you.",
    "Anda berinvestasi hanya pada instrumen pasar modal, tanpa mendirikan perusahaan, dan menyatakan bahwa investasi Anda memenuhi batas minimum yang ditetapkan halaman resmi untuk jalur tersebut — Visa Investor Pasar Modal (E28C). Halaman resmi meminta bukti kepemilikan obligasi pemerintah Indonesia, saham perusahaan terbuka di Indonesia, atau reksa dana (atau, untuk masa tinggal yang lebih panjang, rumah susun atau apartemen); batas minimum untuk setiap lama tinggal ada di https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28C. Konsultan Bali Zero dapat membahas jumlahnya bersama Anda.",
  ),
  E28D_BRANCH_OR_SUBSIDIARY_ELIGIBLE: text(
    "You are establishing a branch or subsidiary of a company outside Indonesia and told us you can commit the minimum the official page sets for it — the Investor Golden Visa — Branch or Subsidiary (E28D). The official page asks for the foreign company's investment commitment, to be met within 90 days of your entry; the minimum for each length of stay is on https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28D. A Bali Zero advisor can go through the amount with you.",
    "Anda mendirikan kantor cabang atau anak perusahaan dari perusahaan di luar Indonesia dan menyatakan dapat berkomitmen pada batas minimum yang ditetapkan halaman resmi untuk jalur tersebut — Visa Investor Pendirian Cabang atau Anak Perusahaan (E28D). Halaman resmi meminta pernyataan komitmen investasi dari perusahaan asing, yang harus dipenuhi dalam 90 hari sejak tanggal masuk Anda; batas minimum untuk setiap lama tinggal ada di https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28D. Konsultan Bali Zero dapat membahas jumlahnya bersama Anda.",
  ),
  E28F_IKN_SUBSIDIARY_ELIGIBLE: text(
    "You are establishing a branch or subsidiary of a company outside Indonesia in the new capital, Ibu Kota Nusantara (IKN), and told us you can commit the minimum the official page sets for it — the Investor Golden Visa — Branch or Subsidiary in the New Capital (IKN) (E28F). The official page requires the company to be a branch or subsidiary of a company outside Indonesia, with that company's investment commitment met within 90 days of your entry; the minimum for each length of stay is on https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28F. A Bali Zero advisor can go through the amount with you.",
    "Anda mendirikan kantor cabang atau anak perusahaan dari perusahaan di luar Indonesia di Ibu Kota Nusantara (IKN) dan menyatakan dapat berkomitmen pada batas minimum yang ditetapkan halaman resmi untuk jalur tersebut — Visa Investor Pendirian Cabang atau Anak Perusahaan di Ibu Kota Nusantara (E28F). Halaman resmi mensyaratkan perusahaan tersebut berupa cabang atau anak perusahaan dari perusahaan di luar Indonesia, dengan komitmen investasi yang harus dipenuhi dalam 90 hari sejak tanggal masuk Anda; batas minimum untuk setiap lama tinggal ada di https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E28F. Konsultan Bali Zero dapat membahas jumlahnya bersama Anda.",
  ),
  // The two EXCLUDE codes that replace the OPERATIONAL sentence on the three
  // dead-end walks that used to render it. Each one names the door that IS
  // open by product code, which is the whole point of naming the cause: a
  // visitor who reads only "no" learns nothing they can act on. The two
  // Second Home amounts are interpolated from the constants above (which the
  // pack owns) rather than typed a third time.
  SECOND_HOME_GUARANTEE_BELOW_THRESHOLD: text(
    `The Second Home route is granted against a guarantee: a bank deposit of at least ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")} held in your own name at a state bank, or qualifying property worth at least ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")}. What you declared is below both. If you are 55 or over, the Retirement KITAS (E33E) is assessed on a smaller deposit plus monthly income or allowance; for a visit rather than a stay, the open door is the Tourism Visit Visa (C1).`,
    `Jalur Rumah Kedua diberikan atas dasar jaminan: deposito bank minimal ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama Anda sendiri di bank milik negara, atau properti yang memenuhi syarat senilai minimal ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}. Yang Anda nyatakan berada di bawah keduanya. Jika usia Anda 55 tahun atau lebih, KITAS Pensiun (E33E) dinilai atas deposito yang lebih kecil ditambah penghasilan atau tunjangan bulanan; untuk kunjungan dan bukan tinggal, pintu yang terbuka adalah Visa Kunjungan Wisata (C1).`,
  ),
  // A seq-20 exclusion that no census walk surfaced until seq-21: once E33A
  // has an eligibility rule covering EMPLOYMENT it is purpose-feasible for a
  // paid-work walk, so its existing `hf.e33a.sponsor-not-government` reason is
  // reported beside PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR instead of the
  // generic sentence (offshore/other/paid/employer_no). Product name verbatim
  // from the pack's `names.en` / `names.id`.
  E33A_SPONSOR_NOT_GOVERNMENT: text(
    "The Second Home Visa — Special-Expertise Government Invitation (E33A) is sponsored only by an Indonesian central-government body, and you did not name one as your sponsor.",
    "Visa Rumah Kedua Tenaga Ahli Undangan Pemerintah (E33A) hanya dijamin oleh instansi pemerintah pusat Indonesia, dan Anda tidak menyebutkan instansi pemerintah pusat sebagai penjamin Anda.",
  ),
  // `hf.d12-onshore-conversion-excluded` (source 5e64ec6b…). Reachable on a
  // corpus walk since W-VO-Q item 7: a business explorer who plans to switch
  // permits inside Indonesia and answers "no" to every investor route. The
  // only entry this window adds to the map; product names verbatim from the
  // pack's `names.en` / `names.id`.
  D12_NOT_CONVERTIBLE: text(
    "The Visit Visa Pre-Investment — Multiple Entry (D12) cannot be changed into another permit from inside Indonesia, and you told us you plan to switch permits after you arrive. If you travel on it without switching, answer that question no and it is assessed again.",
    "Visa Kunjungan Pra-Investasi (D12) tidak dapat dialihkan menjadi izin lain dari dalam Indonesia, sedangkan Anda menyampaikan akan beralih izin setelah tiba. Jika Anda bepergian dengan visa ini tanpa beralih izin, jawab pertanyaan tersebut dengan tidak dan penilaian akan diulang.",
  ),
  PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR: text(
    "You told us the activity is paid and that your employer is not an Indonesian entity. An Indonesian work permit is issued to a sponsoring entity in Indonesia, so the work routes are closed on that answer. If the work is done from Indonesia for that same employer abroad and none of the pay comes from an Indonesian source, the open door is the Second Home Visa — Remote Worker (E33G); if you are coming for meetings rather than to work, it is the Business Visit Visa (C2).",
    "Anda menyampaikan bahwa aktivitas tersebut dibayar dan pemberi kerja Anda bukan badan usaha Indonesia. Izin kerja Indonesia diterbitkan kepada badan penjamin di Indonesia, sehingga jalur kerja tertutup atas jawaban tersebut. Jika pekerjaan dilakukan dari Indonesia untuk pemberi kerja yang sama di luar negeri dan tidak ada bayaran yang berasal dari sumber di Indonesia, pintu yang terbuka adalah Visa Rumah Kedua Pekerja Jarak Jauh (E33G); jika Anda datang untuk pertemuan dan bukan untuk bekerja, pintunya adalah Visa Kunjungan Bisnis (C2).",
  ),
  // A3'-M (M2): the ONE sourceless dead end SOURCELESS_NO_PATH_CODES lists.
  // Copy byte-equal to kit/a3p-spec-strings-20260922.json, inserted by
  // script (never retyped) — the quoted CTA label is OracleShell.tsx's
  // own `SESSION_COPY.{en,id}.consultant` string, proved in
  // engine-adapter.test.ts by reading that file's source text.
  DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH: text(
    "One of your answers, listed below, is one our rules cannot assess, so this tool cannot name a visa path for it. A consultant can assess it with you: use “Talk to a consultant” to arrange a consultation.",
    "Salah satu jawaban Anda, yang tercantum di bawah, tidak dapat dinilai oleh aturan kami, sehingga alat ini tidak dapat menyebutkan jalur visa untuk jawaban tersebut. Konsultan kami dapat menilainya bersama Anda: gunakan tombol “Bicara dengan konsultan” untuk mengatur konsultasi.",
  ),
  // Slice A8-2 (2026-09-24): copy for the 10 EXCLUDE codes seq-23 adds beyond
  // signed seq-22, owed ahead of the A9 signing/activation so a real applicant
  // never meets the raw machine code.
  CALLING_VISA_NATIONALITY_NOT_ASSESSED: text(
    "One of your nationalities is on Indonesia’s Calling Visa list: a visa on that passport goes through the Calling Visa procedure, which the Oracle doesn’t assess. If you also hold another passport, the one you travel on can change the answer — a consultation is the route.",
    "Salah satu kewarganegaraan Anda termasuk dalam daftar negara Calling Visa: visa dengan paspor tersebut diproses melalui prosedur Calling Visa, yang tidak dinilai oleh Oracle. Jika Anda juga memiliki paspor lain, paspor yang Anda gunakan untuk bepergian dapat mengubah jawabannya — konsultasi adalah jalurnya.",
  ),
  VOA_DUAL_NATIONALITY_NOT_ASSESSED: text(
    "You hold passports on both sides of the Visa on Arrival list. Whether Visa on Arrival applies depends on the passport you travel on, which the Oracle doesn’t assess — a consultation is the route.",
    "Anda memegang paspor dari negara yang termasuk dan yang tidak termasuk dalam daftar Visa Saat Kedatangan. Berlaku tidaknya Visa Saat Kedatangan bergantung pada paspor yang Anda gunakan untuk bepergian, yang tidak dinilai oleh Oracle — konsultasi adalah jalurnya.",
  ),
  ACTIVE_OVERSTAY_SETTLE_FIRST: text(
    "You told us you are overstaying now. The Oracle can’t assess a new stay until the overstay is settled with Immigration — a consultation is the route.",
    "Anda menyatakan sedang overstay. Oracle tidak dapat menilai izin tinggal baru sebelum overstay diselesaikan dengan Imigrasi — konsultasi adalah jalurnya.",
  ),
  MINOR_SPONSOR_NOT_CONFIRMED: text(
    "You told us the family sponsor isn’t confirmed. For a minor, the Oracle can’t assess any route without a confirmed sponsor — a consultation is the route.",
    "Anda menyatakan bahwa sponsor keluarga belum dikonfirmasi. Untuk anak di bawah umur, Oracle tidak dapat menilai jalur apa pun tanpa sponsor yang sudah dikonfirmasi — konsultasi adalah jalurnya.",
  ),
  BRIDGING_ADVERSE_HISTORY_NOT_ASSESSED: text(
    "The Oracle doesn’t assess the Bridging Visa (Transitional Stay Permit) after a disclosed overstay, deportation, entry ban or immigration investigation — a consultation is the route.",
    "Oracle tidak menilai Izin Tinggal Peralihan setelah adanya overstay, deportasi, penangkalan, atau pemeriksaan keimigrasian yang Anda ungkapkan — konsultasi adalah jalurnya.",
  ),
  E33_EMPLOYMENT_NOT_COVERED: text(
    "The Second Home visa doesn’t by itself allow employment; working while holding it needs separate dual-activity reporting (rangkap kegiatan), which the Oracle doesn’t assess — a consultation is the route.",
    "Visa Rumah Kedua tidak dengan sendirinya mengizinkan bekerja; bekerja selama memegangnya memerlukan pelaporan rangkap kegiatan tersendiri, yang tidak dinilai oleh Oracle — konsultasi adalah jalurnya.",
  ),
  E33G_LOCAL_MARKET_NOT_ALLOWED: text(
    "The Remote Worker visa (E33G) covers work for a company based outside Indonesia, and its permit bars selling services in Indonesia; the Oracle can’t confirm it for work serving Indonesian clients — a consultation is the route.",
    "Visa Rumah Kedua Pekerja Jarak Jauh (E33G) mencakup pekerjaan untuk perusahaan yang berkedudukan di luar Indonesia, dan izinnya melarang penjualan jasa di Indonesia; Oracle tidak dapat mengonfirmasinya untuk pekerjaan yang melayani klien Indonesia — konsultasi adalah jalurnya.",
  ),
  E33G_LOCAL_COMPANY_NOT_ALLOWED: text(
    "The Remote Worker visa (E33G) doesn’t cover owning or running an Indonesian company; that is an investor route.",
    "Visa Rumah Kedua Pekerja Jarak Jauh (E33G) tidak mencakup kepemilikan atau pengelolaan perusahaan Indonesia; itu jalur investor.",
  ),
  E33G_INCOME_BELOW_THRESHOLD: text(
    `The Remote Worker visa (E33G) needs a salary or income of at least ${usd(E33G_ANNUAL_INCOME_THRESHOLD_USD, "en-US")} a year; the yearly figure you gave is below it.`,
    `Visa Rumah Kedua Pekerja Jarak Jauh (E33G) memerlukan gaji atau penghasilan minimal ${usd(E33G_ANNUAL_INCOME_THRESHOLD_USD, "id-ID")} per tahun; angka tahunan yang Anda berikan berada di bawah batas tersebut.`,
  ),
  STUDY_ADMISSION_OR_SPONSOR_NOT_CONFIRMED: text(
    "A study visa needs a confirmed admission and a confirmed sponsor; you haven’t confirmed both yet.",
    "Visa pelajar memerlukan penerimaan dan sponsor yang sudah dikonfirmasi; Anda belum mengonfirmasi keduanya.",
  ),
  RETIREMENT_INCOME_BELOW_THRESHOLD: text(
    `The retirement visas (E33E/E33F) need documented income or allowance of at least ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "en-US")} a month.`,
    `Visa pensiun (E33E/E33F) memerlukan penghasilan atau tunjangan terdokumentasi minimal ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "id-ID")} per bulan.`,
  ),

  // Slice A10 — 14 EXCLUDE codes reachable in signed seq-23 that predate
  // seq-23 (already in seq-22) and so were structurally invisible to the
  // Slice A8-2 delta test above, which only diffs against seq-22. Product
  // names are byte-equal to the mouth's own display of each code: the
  // E28A/E30A/E30B/E31C/E31E/E33B/E33C names match `i18n.ts`'s
  // `q.stay_permit_code.opt.*` catalog entries; Bridging and B1 have no
  // catalog entry, so their names reuse the wording of the HUMAN_REVIEW copy
  // these codes carried before Slice A9.6 retired it.
  BRIDGING_ONSHORE_ONLY: text(
    "The Bridging Visa — Transitional Stay Permit can only be issued to applicants already in Indonesia, and you are not currently in the country.",
    "Izin Tinggal Peralihan hanya dapat diterbitkan bagi pemohon yang sudah berada di Indonesia, sedangkan Anda saat ini tidak berada di dalam negeri.",
  ),
  BRIDGING_FROM_VISIT_ITK_PROHIBITED: text(
    "The Bridging Visa — Transitional Stay Permit cannot be issued when your current immigration status is a visit-based stay or visa status, and yours is one of those.",
    "Izin Tinggal Peralihan tidak dapat diterbitkan apabila status keimigrasian Anda saat ini berupa izin tinggal atau visa berbasis kunjungan, dan status Anda termasuk salah satunya.",
  ),
  BRIDGING_TO_BRIDGING_PROHIBITED: text(
    "You already hold an active Bridging Visa — Transitional Stay Permit, and this route cannot issue a second bridging permit on top of one already active.",
    "Anda sudah memiliki Izin Tinggal Peralihan yang masih aktif, dan jalur ini tidak dapat menerbitkan izin peralihan kedua selama izin tersebut masih berlaku.",
  ),
  VOA_NATIONALITY_ONLY: text(
    "Visa on Arrival — Tourism (B1) is issued only to nationals of listed VOA-eligible countries, and your nationality is not on that list.",
    "Visa Saat Kedatangan Wisata (B1) hanya diterbitkan untuk kewarganegaraan yang termasuk daftar negara subjek VOA, dan kewarganegaraan Anda tidak termasuk daftar tersebut.",
  ),
  E28A_PAID_CAPITAL_BELOW_MIN: text(
    "A PT PMA sponsoring an Investor Visa (E28A) must have paid-up capital of at least IDR 2,500,000,000 under the company rules, and the figure you gave is below it.",
    "PT PMA yang menjamin Visa Investor (E28A) wajib memiliki modal disetor minimal Rp 2.500.000.000 menurut ketentuan perusahaan, dan angka yang Anda berikan berada di bawahnya.",
  ),
  E28A_OWN_SHAREHOLDING_BELOW_MIN: text(
    `The Investor Visa (E28A) requires you to personally own shares worth at least ${idr(E28A_OWN_SHAREHOLDING_THRESHOLD_IDR, "en-US")} in the sponsoring company, and the figure you gave is below it.`,
    `Visa Investor (E28A) memerlukan kepemilikan saham Anda sendiri di perusahaan penjamin senilai minimal ${idr(E28A_OWN_SHAREHOLDING_THRESHOLD_IDR, "id-ID")}, dan angka yang Anda berikan berada di bawahnya.`,
  ),
  // RETIRED (replayable): last emitted by signed seq-30; seq-31 re-keys the IDR 10bn test to the applicant's own shareholding (E28A_OWN_SHAREHOLDING_BELOW_MIN). See RETIRED_SUPPORT_REASON_KEYS.
  E28A_TOTAL_INVESTMENT_BELOW_MIN: text(
    "The Investor Visa (E28A) requires total investment capital of at least IDR 10,000,000,000, and the figure you gave is below it.",
    "Visa Investor (E28A) memerlukan total modal investasi minimal Rp 10.000.000.000, dan angka yang Anda berikan berada di bawahnya.",
  ),
  E33B_SPONSOR_NOT_GOVERNMENT_OR_NONE: text(
    "The Second Home Golden Visa — Special-Expertise Collaboration (E33B) is applied for without a sponsor, and you named a sponsor for your stay.",
    "Visa Rumah Kedua Kolaborasi Keahlian Khusus (E33B) diajukan tanpa penjamin, sedangkan Anda menyebutkan penjamin untuk masa tinggal Anda.",
  ),
  E33C_SPONSOR_NOT_GOVERNMENT_OR_NONE: text(
    "The Second Home Golden Visa — World-Figure Government Invitation (E33C) is sponsored only by an Indonesian central-government body, and you did not name one as your sponsor.",
    "Visa Rumah Kedua Tokoh Dunia Undangan Pemerintah (E33C) hanya dijamin oleh instansi pemerintah pusat Indonesia, dan Anda tidak menyebutkan instansi pemerintah pusat sebagai penjamin Anda.",
  ),
  LEVEL_BAND_DASMEN: text(
    "The Primary/Secondary Education Visa (E30A) covers primary and secondary study levels only, and the level you declared is not one of them.",
    "Visa Pendidikan Dasar dan Menengah (E30A) hanya mencakup jenjang pendidikan dasar dan menengah, dan jenjang yang Anda nyatakan bukan salah satu dari keduanya.",
  ),
  LEVEL_BAND_DIKTI: text(
    "The Higher Education Visa (E30B) covers undergraduate and postgraduate study levels only, and the level you declared is not one of them.",
    "Visa Pendidikan Tinggi (E30B) hanya mencakup jenjang sarjana dan pascasarjana, sedangkan jenjang yang Anda nyatakan bukan salah satunya.",
  ),
  E30_GENERIC_YIELDS_TO_LEVEL_BAND: text(
    "Your study level has its own student visa code (E30A or E30B), so the generic student visa is not offered for it.",
    "Jenjang studi Anda memiliki kode visa pelajar tersendiri (E30A atau E30B), sehingga visa pelajar umum tidak ditawarkan untuk jenjang itu.",
  ),
  E30E_ROUTE_NOT_ASSESSED: text(
    "This student visa route is not assessed by the Oracle; ask Bali Zero.",
    "Jalur visa pelajar ini tidak dinilai oleh Oracle; silakan tanyakan kepada Bali Zero.",
  ),
  E30F_ROUTE_NOT_ASSESSED: text(
    "This student visa route is not assessed by the Oracle; ask Bali Zero.",
    "Jalur visa pelajar ini tidak dinilai oleh Oracle; silakan tanyakan kepada Bali Zero.",
  ),
  OVERSTAY_EXCEEDS_60_DAYS: text(
    "Your declared overstay is more than 60 days, and no route in this assessment is offered above that limit.",
    "Masa overstay yang Anda nyatakan lebih dari 60 hari, dan tidak ada jalur dalam penilaian ini yang ditawarkan di atas batas tersebut.",
  ),
  REQ_PARENT_SPONSOR_INDONESIAN: text(
    "The Family Visa — Child of Legal Mixed Marriage (E31C) requires the parent-sponsor to hold Indonesian nationality, and yours does not.",
    "Visa Keluarga Anak Hasil Perkawinan Sah WNA-WNI (E31C) mensyaratkan orang tua penjamin berkewarganegaraan Indonesia, dan penjamin Anda bukan WNI.",
  ),
  // Permenkumham 22/2023, art. 47(4)-(5), pp. 33–34. The interview
  // assesses the ordinary route. Do not solicit medical information.
  REQ_UNDER_18: text(
    "The ordinary family route for a child of an ITAS or ITAP holder (E31E) requires the applicant to be under 18. Your birth date indicates you are 18 or older. Ask Immigration about an individual exception on humanitarian and health grounds.",
    "Jalur biasa untuk anak pemegang ITAS atau ITAP (E31E) mensyaratkan usia di bawah 18 tahun. Tanggal lahir Anda menunjukkan usia 18 tahun atau lebih. Tanyakan kepada Imigrasi tentang pengecualian atas pertimbangan kemanusiaan dan kesehatan.",
  ),
  REQ_UNMARRIED: text(
    "The Family Visa — Child of ITAS/ITAP Holder (E31E) is only for applicants who have never married, and your declared marital status is not single.",
    "Visa Keluarga Anak Pemegang ITAS/ITAP (E31E) hanya berlaku untuk pemohon yang belum menikah, dan status perkawinan yang Anda nyatakan bukan lajang.",
  ),
  // seq-29. Product names verbatim from the pack's `names.en` / `names.id`; each sentence
  // states only what its rule checks (the Kepmen E31J row and the E31D page).
  A1_NOT_CONVERTIBLE: text(
    "The Visa-Free Tourism Visit (A1) cannot be changed into another permit from inside Indonesia, and you told us you plan to switch permits after you arrive. If you travel on it without switching, answer that question no and it is assessed again.",
    "Bebas Visa Kunjungan Wisata (A1) tidak dapat dialihkan menjadi izin lain dari dalam Indonesia, sedangkan Anda menyampaikan akan beralih izin setelah tiba. Jika Anda bepergian dengan visa ini tanpa beralih izin, jawab pertanyaan tersebut dengan tidak dan penilaian akan diulang.",
  ),
  E31D_REQ_SPONSOR_INDONESIAN: text(
    "The Family Visa — Stepchild of Foreigner in Legal Mixed Marriage (E31D) requires the sponsoring step-parent to hold Indonesian nationality, and yours does not.",
    "Visa Keluarga Anak Bawaan WNA Perkawinan Sah WNA-WNI (E31D) mensyaratkan orang tua tiri penjamin berkewarganegaraan Indonesia, dan penjamin Anda bukan WNI.",
  ),
  E31J_REQ_UNDER_18: text(
    "The Family Visa — Child Joining Sibling ITAS/ITAP Holder (E31J) is only for applicants under 18, and your declared age is 18 or older.",
    "Visa Keluarga Anak yang Bergabung dengan Saudara Kandung Pemegang ITAS/ITAP (E31J) hanya berlaku untuk pemohon di bawah usia 18 tahun, dan usia yang Anda nyatakan sudah 18 tahun atau lebih.",
  ),
  E31J_REQ_UNMARRIED: text(
    "The Family Visa — Child Joining Sibling ITAS/ITAP Holder (E31J) is only for applicants who have never married, and your declared marital status is not single.",
    "Visa Keluarga Anak yang Bergabung dengan Saudara Kandung Pemegang ITAS/ITAP (E31J) hanya berlaku untuk pemohon yang belum menikah, dan status perkawinan yang Anda nyatakan bukan lajang.",
  ),
};

/**
 * These two reasons share the engine's historical `family.sponsor_confirmed`
 * fact, but Other and Investment ask it as a general sponsorship question.
 * Keep the wording at the presentation edge conditional on the interview
 * context; the reason code, severity, sources and decision remain untouched.
 */
export const GENERAL_SPONSOR_CONTEXT_COPY = {
  MINOR_SPONSOR_NOT_CONFIRMED: text(
    "You told us you do not have a confirmed sponsor. For a minor, the Oracle can’t assess any route without a confirmed sponsor — a consultation is the route.",
    "Anda menyampaikan bahwa Anda belum memiliki sponsor yang terkonfirmasi. Untuk anak di bawah umur, Oracle tidak dapat menilai jalur apa pun tanpa sponsor yang sudah dikonfirmasi — konsultasi adalah jalurnya.",
  ),
  DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW: text(
    "This case is paused because the sponsorship information you gave is not conclusive here — confirming whether you have a sponsor is what resolves it.",
    "Kasus ini ditunda karena informasi sponsorship yang Anda berikan belum dapat dipastikan di sini — mengonfirmasi apakah Anda memiliki sponsor adalah yang akan menyelesaikannya.",
  ),
} as const;

/** What a client reads for a reason code with no written copy: never a raw code. */
export const UNMAPPED_REASON_COPY: LocalizedText = text(
  "Confirmed by the rules for this visa.",
  "Dipastikan oleh aturan untuk visa ini.",
);

/**
 * A server-supplied code selects copy only when it is an OWN key of the table:
 * a name such as `constructor` must not resolve to an inherited function.
 */
function ownCopy(
  table: Readonly<Record<string, LocalizedText>>,
  code: string,
): LocalizedText | undefined {
  return Object.prototype.hasOwnProperty.call(table, code)
    ? table[code]
    : undefined;
}

function reasonMessage(code: string): LocalizedText {
  return ownCopy(SUPPORT_REASON_COPY, code) ?? UNMAPPED_REASON_COPY;
}

function generalSponsorReason(
  code: string,
  facts?: OracleFacts,
): LocalizedText | undefined {
  if (!facts || !usesGeneralSponsorQuestion(facts)) return undefined;
  return ownCopy(GENERAL_SPONSOR_CONTEXT_COPY, code);
}

// D3-3 gate finding, owner escalation 2026-09-13: `el.e33.property-basis` /
// `el.e33.deposit-basis` are ELIGIBILITY/SUPPORT rules — when their own
// condition is false (a below-threshold value), the rule simply does not
// fire and emits NO reason_code of its own (verified against
// rulepack-prod-020.source.json: only a HARD_FILTER EXCLUDE carries a
// reason_code, and no such filter exists for this threshold). The engine's
// only fallback is the generic `OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_
// PURPOSES`, which cannot name a number the pack itself never labeled. The
// interview's OWN facts already carry the declared basis and its exact
// value, so this names the threshold in the applicant's own terms instead
// of leaving the generic catalogue sentence to stand in for it — the same
// D2-bis move as the STEPCHILD copy above, applied to a NO_SUPPORTED_PATH
// reason instead of a HUMAN_REVIEW one. Returns `undefined` (falls back to
// the generic sentence) whenever the facts do not actually show a
// below-threshold Second Home basis, so a future cause of this same code
// is never mis-attributed to a threshold it did not fail.
function secondHomeBelowThresholdReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  const basis =
    facts.category === "invest"
      ? facts.investment_vehicle
      : facts.category === "second_home"
        ? facts.secondhome_basis
        : undefined;
  if (basis === "property") {
    if (
      facts.secondhome_property_title ===
        "non_qualifying_leasehold_villa_offplan" ||
      facts.secondhome_property_title === "unsure"
    ) {
      return undefined;
    }
    const value = Number(facts.secondhome_property_value_usd);
    if (
      !Number.isFinite(value) ||
      value >= SECOND_HOME_PROPERTY_THRESHOLD_USD
    ) {
      return undefined;
    }
    return text(
      `You declared a qualifying property worth ${usd(value, "en-US")}. The Second Home Visa (E33) requires at least ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")}.`,
      `Anda menyatakan properti yang memenuhi syarat senilai ${usd(value, "id-ID")}. Visa Rumah Kedua (E33) mensyaratkan setidaknya ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}.`,
    );
  }
  if (basis === "bank_deposit") {
    const value = Number(facts.secondhome_deposit_usd);
    if (!Number.isFinite(value) || value >= SECOND_HOME_DEPOSIT_THRESHOLD_USD) {
      return undefined;
    }
    return text(
      `You declared a bank deposit of ${usd(value, "en-US")}. The Second Home Visa (E33) requires at least ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")}.`,
      `Anda menyatakan deposito bank senilai ${usd(value, "id-ID")}. Visa Rumah Kedua (E33) mensyaratkan setidaknya ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")}.`,
    );
  }
  return undefined;
}

// `RETIREMENT_INCOME_BELOW_THRESHOLD` (`hf.e33e/e33f.retirement-income-below-
// minimum`, `lt` the monthly threshold) carries no number of its own. The
// interview's facts do: a declared figure is named back to the applicant, and
// a "not sure" — which the wire seam counts as 0 (`tree.ts` conservative
// "0") — says so instead of reading as a figure the applicant gave. Raw
// facts still carry "unsure" here. `undefined` for any other shape, so the
// static sentence stands.
function retirementIncomeBelowThresholdReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  const raw = facts.secondhome_passive_income_usd;
  if (raw === "unsure") {
    return text(
      `You were not sure of your monthly income or allowance, so it counted as zero. The retirement visas need documented income or allowance of at least ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "en-US")} a month: come back with the figure, or ask a Bali Zero advisor.`,
      `Anda belum yakin dengan penghasilan atau tunjangan bulanan Anda, sehingga dihitung nol. Visa pensiun memerlukan penghasilan atau tunjangan terdokumentasi minimal ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "id-ID")} per bulan: kembalilah dengan angkanya, atau tanyakan kepada konsultan Bali Zero.`,
    );
  }
  if (raw === undefined || !/^(0|[1-9]\d*)$/.test(raw)) return undefined;
  const value = Number(raw);
  if (
    !Number.isSafeInteger(value) ||
    value >= RETIREMENT_INCOME_THRESHOLD_USD
  ) {
    return undefined;
  }
  return text(
    `You declared ${usd(value, "en-US")} a month; the retirement visas (E33E/E33F) need documented income or allowance of at least ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "en-US")} a month.`,
    `Anda menyatakan ${usd(value, "id-ID")} per bulan; visa pensiun (E33E/E33F) memerlukan penghasilan atau tunjangan terdokumentasi minimal ${usd(RETIREMENT_INCOME_THRESHOLD_USD, "id-ID")} per bulan.`,
  );
}

/**
 * The deposit-route dead end (audit finding `e33-ownname-dead-end-reason`,
 * 2026-10-11). A visitor who chose the Second Home deposit route with a
 * declared deposit AT OR ABOVE the pack's threshold, but whose deposit is not
 * at a state bank or not in their own name, ends in NO_SUPPORTED_PATH through
 * `el.e33.deposit-basis` never firing — and the only sentence the engine
 * returns is unrelated to that cause (`AGE_BELOW_55` under 55, the generic
 * OPERATIONAL fallback from 55). This states the visitor's OWN two answers
 * plus the one figure the pack backs (`el.e33.deposit-basis`: the threshold
 * constant above, a state bank, the visitor's own name). A "not sure" answer
 * reads as `no` on the wire (`resolveConservativeAnswers`), so it is named as
 * what it is. Retirement-category walks are never touched: their dead end is
 * the age one. `undefined` whenever the facts do not show exactly this case.
 */
const DEPOSIT_ROUTE_DEAD_END_CODES: ReadonlySet<string> = new Set([
  "AGE_BELOW_55",
  "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES",
]);

function secondHomeDepositHolderReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  const basis =
    facts.category === "invest"
      ? facts.investment_vehicle
      : facts.category === "second_home"
        ? facts.secondhome_basis
        : undefined;
  if (basis !== "bank_deposit") return undefined;
  const value = Number(facts.secondhome_deposit_usd);
  if (!Number.isFinite(value) || value < SECOND_HOME_DEPOSIT_THRESHOLD_USD) {
    return undefined;
  }
  const bank = facts.secondhome_state_bank;
  const name = facts.secondhome_own_name;
  // Only an answer the visitor actually gave counts as a negative: "no" or
  // "unsure". A skipped answer (undefined) or any value outside the wire
  // vocabulary is not something the visitor told us.
  const bankBad = bank === "no" || bank === "unsure";
  const nameBad = name === "no" || name === "unsure";
  if (!bankBad && !nameBad) return undefined;
  if ((bank !== "yes" && !bankBad) || (name !== "yes" && !nameBad)) {
    return undefined;
  }
  const bankSure = bank !== "unsure";
  const nameSure = name !== "unsure";
  const en = (n: number) => usd(n, "en-US");
  const id = (n: number) => usd(n, "id-ID");
  const enParts: string[] = [];
  const idParts: string[] = [];
  let subjectEn = `your deposit of ${en(value)}`;
  let subjectId = `deposito Anda sebesar ${id(value)}`;
  if (bankBad) {
    enParts.push(
      bankSure
        ? `You told us ${subjectEn} is not deposited at an Indonesian state-owned bank.`
        : `You were not sure whether ${subjectEn} is deposited at an Indonesian state-owned bank.`,
    );
    idParts.push(
      bankSure
        ? `Anda menyampaikan bahwa ${subjectId} tidak disimpan di bank milik negara Indonesia.`
        : `Anda belum yakin apakah ${subjectId} disimpan di bank milik negara Indonesia.`,
    );
    subjectEn = "it";
    subjectId = "deposito tersebut";
  }
  if (nameBad) {
    enParts.push(
      nameSure
        ? `You told us ${subjectEn} is not held in your own name.`
        : `You were not sure whether ${subjectEn} is held in your own name.`,
    );
    idParts.push(
      nameSure
        ? `Anda menyampaikan bahwa ${subjectId} tidak atas nama Anda sendiri.`
        : `Anda belum yakin apakah ${subjectId} atas nama Anda sendiri.`,
    );
  }
  return text(
    `${enParts.join(" ")} The Second Home Visa (E33) deposit route needs at least ${en(SECOND_HOME_DEPOSIT_THRESHOLD_USD)} held in your own name at an Indonesian state-owned bank.`,
    `${idParts.join(" ")} Jalur deposito Visa Rumah Kedua (E33) membutuhkan minimal ${id(SECOND_HOME_DEPOSIT_THRESHOLD_USD)} atas nama Anda sendiri di bank milik negara Indonesia.`,
  );
}

export const E33F_E33E_DEPOSIT_NOTE_CODE = "E33F_E33E_DEPOSIT_NOTE";

export function e33fE33eDepositNote(
  facts: OracleFacts,
): LocalizedText | undefined {
  if (facts.category !== "retirement") return undefined;
  const resolved = resolveConservativeAnswers(facts);
  if (depositBasisDecisivelyNotChosen(resolved)) {
    const chosenBasis =
      resolved.retirement_basis === "undecided"
        ? resolved.retirement_undecided_basis
        : resolved.retirement_basis;
    if (
      chosenBasis !== "property" &&
      chosenBasis !== "passive_income" &&
      chosenBasis !== "family_sponsor"
    ) {
      return undefined;
    }
    const basisKey = `q.retirement_basis.opt.${chosenBasis}` as I18nKey;
    const bankDepositEn = translate(
      "en",
      "q.retirement_basis.opt.bank_deposit",
    );
    const bankDepositId = translate(
      "id",
      "q.retirement_basis.opt.bank_deposit",
    );
    const chosenEn = translate("en", basisKey);
    const chosenId = translate("id", basisKey);
    return text(
      `${SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE.en} You chose "${chosenEn}", so we did not ask about a deposit; if you hold one, change your answer to "${bankDepositEn}".`,
      `${SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE.id} Anda memilih "${chosenId}", sehingga kami tidak menanyakan soal deposito; jika Anda memilikinya, ubah jawaban Anda menjadi "${bankDepositId}".`,
    );
  }

  const isDepositBasis =
    resolved.retirement_basis === "bank_deposit" ||
    (resolved.retirement_basis === "undecided" &&
      resolved.retirement_undecided_basis === "deposit_or_income");
  if (!isDepositBasis) return undefined;

  const en = (n: number) => usd(n, "en-US");
  const id = (n: number) => usd(n, "id-ID");
  const enParts: string[] = [];
  const idParts: string[] = [];

  const rawDeposit = facts.secondhome_deposit_usd;
  if (rawDeposit === "unsure") {
    enParts.push(
      "You were not sure of your bank deposit amount, so it counted as zero.",
    );
    idParts.push(
      "Anda belum yakin dengan jumlah deposito bank Anda, sehingga dihitung nol.",
    );
  } else if (rawDeposit !== undefined && /^(0|[1-9]\d*)$/.test(rawDeposit)) {
    const amount = Number(rawDeposit);
    if (Number.isSafeInteger(amount) && amount < E33E_DEPOSIT_THRESHOLD_USD) {
      enParts.push(
        `You declared a bank deposit of ${en(amount)}, which is below ${en(E33E_DEPOSIT_THRESHOLD_USD)}.`,
      );
      idParts.push(
        `Anda menyatakan deposito bank sebesar ${id(amount)}, di bawah ${id(E33E_DEPOSIT_THRESHOLD_USD)}.`,
      );
    }
  }

  const rawBank = facts.secondhome_state_bank;
  if (rawBank === "unsure") {
    enParts.push(
      "You were not sure whether the deposit is at an Indonesian state-owned bank, so it counted as no.",
    );
    idParts.push(
      'Anda belum yakin apakah deposito tersebut disimpan di bank milik negara Indonesia, sehingga dianggap "tidak".',
    );
  } else if (rawBank === "no") {
    enParts.push(
      "You told us the deposit is not at an Indonesian state-owned bank.",
    );
    idParts.push(
      "Anda menyampaikan bahwa deposito tersebut tidak disimpan di bank milik negara Indonesia.",
    );
  }

  const rawOwnName = facts.secondhome_own_name;
  if (rawOwnName === "unsure") {
    enParts.push(
      "You were not sure whether the deposit is in your own name, so it counted as no.",
    );
    idParts.push(
      'Anda belum yakin apakah deposito tersebut atas nama Anda sendiri, sehingga dianggap "tidak".',
    );
  } else if (rawOwnName === "no") {
    enParts.push("You told us the deposit is not in your own name.");
    idParts.push(
      "Anda menyampaikan bahwa deposito tersebut tidak atas nama Anda sendiri.",
    );
  }

  if (enParts.length === 0) return undefined;

  return text(
    `${enParts.join(" ")} ${SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE.en}`,
    `${idParts.join(" ")} ${SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE.id}`,
  );
}

/**
 * A visit-stay dead end that names its real cause. Past 180 declared days the
 * pack ends tourism / business / other at NO_SUPPORTED_PATH (`el.c1.tourism-family`,
 * `el.c2.business`, `el.c6.social` all read `intent.stay_days` lte 180, source
 * record 6f5135f2, the Kepmen visa catalogue) but the sentences it returns name
 * something else (the visa-free list, the operational fallback, bridging) and
 * never the stay. Describe the declared total and the scope of this check.
 * Other visit products have different initial stays. The pre-investment
 * check is separate. This code identifies an adapter explanation only.
 */
export const VISIT_STAY_EXCEEDS_LIMIT_CODE = "VISIT_STAY_EXCEEDS_180_DAYS";
const VISIT_STAY_MAX_DAYS_BY_CATEGORY: Readonly<Record<string, number>> = {
  tourism: C1_MAX_STAY_DAYS,
  business: C2_MAX_STAY_DAYS,
  other: C6_MAX_STAY_DAYS,
};

function visitStayLimitReason(facts: OracleFacts): OutcomeReason | undefined {
  const category = facts.category;
  if (category === undefined) return undefined;
  const max = VISIT_STAY_MAX_DAYS_BY_CATEGORY[category];
  if (max === undefined) return undefined;
  if (isPreinvestmentBusinessVisit(facts)) {
    return undefined;
  }
  // The same reading the engine was sent: a stay the visitor did not declare
  // as a plain whole number ("181.5", " 181 ", "2e2") reaches the pack as
  // unknown, so it must not be quoted back as something they told us.
  const stay = mapStayDays(facts);
  if (stay.status !== "KNOWN" || stay.value <= max) return undefined;
  const days = stay.value;
  return {
    code: VISIT_STAY_EXCEEDS_LIMIT_CODE,
    message: text(
      `You entered ${days} days. This check covers visit visa stays of up to ${max} days. Only change the length of stay if you entered it incorrectly.`,
      `Anda memasukkan ${days} hari. Pemeriksaan ini mencakup masa tinggal dengan visa kunjungan hingga ${max} hari. Ubah lama tinggal hanya jika angkanya keliru.`,
    ),
    sourceIds: [],
  };
}

/**
 * The pack's own names for the products a dead end may point at, copied
 * verbatim from `rulepack-prod-020.source.json` `products[].names` (the same
 * source the candidate sheet renders from when the engine returns one). A
 * door may never name a product that is not in this map.
 */
const DOOR_PRODUCT_NAMES: Record<string, LocalizedText> = {
  C1: text("Tourist Visit Visa (C1)", "Visa Kunjungan Wisata (C1)"),
  E33: text("Second Home Visa (E33)", "Visa Rumah Kedua (E33)"),
};

/**
 * The declared stay C1 still covers, measured against
 * rulepack-prod-020.signed.json on 2026-09-13: 180 days returns C1, 181
 * returns no path at all. Pinned here for the same reason the Second Home
 * thresholds above are — a bound the pack owns, copied once, tested against
 * the replay fixture rather than remembered.
 */
export const TOURIST_VISIT_MAX_STAY_DAYS = C1_MAX_STAY_DAYS;

/** A declared Second Home basis the pack's own conditions accept: the right
 * amount AND, on the deposit basis, the two answers the rule also reads (the
 * bank and whose name holds it). Codex council round 1 caught the first draft
 * testing the amount alone — with the deposit outside a state bank the pack
 * returns NEEDS_INPUT and names no product (counterexample
 * `deposit-not-at-state-bank` in the replay fixture). */
function secondHomeBasisClearsThreshold(facts: OracleFacts): boolean {
  const basis =
    facts.category === "invest"
      ? facts.investment_vehicle
      : facts.category === "retirement"
        ? facts.retirement_basis
        : facts.category === "second_home"
          ? facts.secondhome_basis
          : undefined;
  if (basis === "property") {
    if (facts.secondhome_property_title !== "completed_strata") {
      return false;
    }
    const value = Number(facts.secondhome_property_value_usd);
    return (
      Number.isFinite(value) && value >= SECOND_HOME_PROPERTY_THRESHOLD_USD
    );
  }
  if (basis === "bank_deposit") {
    const value = Number(facts.secondhome_deposit_usd);
    return (
      Number.isFinite(value) &&
      value >= SECOND_HOME_DEPOSIT_THRESHOLD_USD &&
      facts.secondhome_state_bank === "yes" &&
      facts.secondhome_own_name === "yes"
    );
  }
  return false;
}

/** Indonesian citizenship shuts every door under every purpose — the pack
 * answers `APPLICANT_IS_INDONESIAN_CITIZEN` and names no product at all
 * (counterexample `indonesian-nationality`). The interview stores the answer
 * as a comma-separated list of ISO codes. */
function declaresIndonesianNationality(facts: OracleFacts): boolean {
  return (facts.nationalities ?? "")
    .split(",")
    .map((code) => code.trim().toUpperCase())
    .includes("ID");
}

/** Global filters that shut every purpose: the calling-visa nationality that
 * is not assessed, and an active overstay (settle it first, or beyond the 60
 * days). The full replay of the corpus against the signed pack (38 walks)
 * returns NO product under any purpose for these walks, so naming the tourist
 * door there would be an over-match (red team B, finding 3). */
const GLOBALLY_SHUT_NO_PATH_CODES: ReadonlySet<string> = new Set([
  "APPLICANT_IS_INDONESIAN_CITIZEN",
  "CALLING_VISA_NATIONALITY_NOT_ASSESSED",
  "ACTIVE_OVERSTAY_SETTLE_FIRST",
  "OVERSTAY_EXCEEDS_60_DAYS",
]);

// Offer a shortcut to correct a possible typo on tourism and business visits.
// The duration alone never guarantees a match. Keep the general review for
// other activities, additional blockers and unfamiliar reasons.
export function shouldOfferStayCorrection(
  outcome: OutcomeViewModel,
  facts: OracleFacts,
): boolean {
  if (
    (facts.category !== "tourism" && facts.category !== "business") ||
    outcome.provenance !== "ENGINE" ||
    outcome.state !== "NO_SUPPORTED_PATH" ||
    outcome.noPathReasons.length !== 2
  )
    return false;
  const [limit, reason] = outcome.noPathReasons;
  return (
    limit.code === VISIT_STAY_EXCEEDS_LIMIT_CODE &&
    limit.sourceIds.length === 0 &&
    (reason.code === "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES" ||
      reason.code === "BVK_NATIONALITY_ONLY") &&
    !declaresIndonesianNationality(facts) &&
    !isLocallyPaidBusinessVisit(facts) &&
    facts.other_paid_activity !== "yes"
  );
}

export function shouldOfferWorkAssessment(
  outcome: OutcomeViewModel,
  facts: OracleFacts,
): boolean {
  if (
    !isLocallyPaidBusinessVisit(facts) ||
    declaresIndonesianNationality(facts)
  )
    return false;
  if (outcome.state === "NEEDS_INPUT") {
    // At the sponsor step the work interview supplies the next question.
    // Other missing answers still need their own correction first.
    const id = outcome.nextInput?.questionId;
    return !id || id === "sponsor_category";
  }
  return (
    outcome.state === "NO_SUPPORTED_PATH" &&
    !outcome.noPathReasons.some(
      ({ code }) =>
        GLOBALLY_SHUT_NO_PATH_CODES.has(code) ||
        SOURCELESS_NO_PATH_CODES.has(code),
    )
  );
}

/**
 * A dead end names the door that IS open.
 *
 * Each rule below is PROVEN, not argued: `_lib/fixtures/no-path-doors.replay
 * .json` replays every non-supported walk of the interview corpus against the
 * signed pack with exactly ONE declared field changed, and
 * `no-path-doors.test.ts` fails if any rule here names a product that replay
 * does not return for that walk's own facts. Three rules survive that test
 * today; a fourth that merely reads well does not belong here until a replay
 * carries it.
 *
 * The rules deliberately UNDER-claim where the evidence is uneven (the
 * `undecided` Second Home basis opens E33 in the replay but is not named,
 * because the applicant declared no basis to point at). Naming one honest
 * door beats naming three that need a caveat.
 */
export function buildNoPathDoors(
  noPathReasonCodes: readonly string[],
  facts: OracleFacts,
): NoSupportedPathAlternative[] {
  const doors: NoSupportedPathAlternative[] = [];
  // A3'-M (M3): a sourceless dead end names no door. The pack never decided
  // this answer at all, so there is no replay-proven alternative to name —
  // the CTA on this dead end is a consultation, never a category switch.
  if (noPathReasonCodes.some((code) => SOURCELESS_NO_PATH_CODES.has(code))) {
    return doors;
  }
  if (noPathReasonCodes.some((code) => GLOBALLY_SHUT_NO_PATH_CODES.has(code))) {
    return doors;
  }
  const category = facts.category;
  if (category === undefined || category === "unsure") return doors;
  // Shuts every door under every purpose — measured, not assumed.
  if (declaresIndonesianNationality(facts)) return doors;

  // 1. TOURISM — the purpose the applicant did NOT declare, and the one the
  //    pack supports on all 17 non-supported corpus walks. The sentence
  //    promises only what SELECT_CATEGORY actually does: `flow.ts`'s
  //    reducer truncates the interview back to the category question and
  //    prunes the abandoned branch's facts, so the spine answers survive
  //    and the branch's do not (council round 3). Abstains beyond
  //    the declared stay C1 covers (counterexample
  //    `stay-beyond-tourist-bound`), and when no stay was declared at all.
  const stayDays = Number(facts.stay_days);
  if (
    category !== "tourism" &&
    Number.isFinite(stayDays) &&
    stayDays <= TOURIST_VISIT_MAX_STAY_DAYS
  ) {
    doors.push({
      category: "tourism",
      productCode: "C1",
      productName: DOOR_PRODUCT_NAMES.C1,
      message: text(
        "You were assessed only for the purpose you declared. A tourist visit — no paid activity in Indonesia — is a separate assessment on the C1 route: switching keeps everything you told us before your purpose and asks the few questions that route needs.",
        "Anda hanya dinilai untuk tujuan yang Anda nyatakan. Kunjungan wisata — tanpa aktivitas berbayar di Indonesia — adalah penilaian terpisah pada jalur C1: beralih ke sana tetap menyimpan semua jawaban sebelum tujuan Anda dan hanya menanyakan beberapa pertanyaan yang dibutuhkan jalur itu.",
      ),
      actionable: true,
    });
  }

  // 2. SECOND HOME — only where the applicant DECLARED a basis whose amount
  //    and conditions the pack's own rule accepts. No figure is restated
  //    here: the amount belongs to the pack, and the sheet already states it
  //    where the declared value falls short.
  if (category !== "second_home" && secondHomeBasisClearsThreshold(facts)) {
    doors.push({
      category: "second_home",
      productCode: "E33",
      productName: DOOR_PRODUCT_NAMES.E33,
      message: text(
        "The deposit or property you declared already meets what the rules ask for the Second Home route, and that route carries no age condition: switching keeps everything you told us before your purpose and asks the few questions that route needs.",
        "Deposito atau properti yang Anda nyatakan sudah memenuhi syarat aturan untuk jalur Rumah Kedua, dan jalur tersebut tidak memiliki syarat usia: beralih ke sana tetap menyimpan semua jawaban sebelum tujuan Anda dan hanya menanyakan beberapa pertanyaan yang dibutuhkan jalur itu.",
      ),
      actionable: true,
    });
  }

  // 3. AGE — WITHDRAWN, not forgotten. The first draft named the over-55
  //    retirement route on an AGE_BELOW_55 dead end, and two council rounds
  //    killed it: at 55 the pack supports that route only above a passive
  //    income bound the interview never states, so any predicate this file
  //    can write is either a copy of a pack rule or an over-claim. A door
  //    that needs the engine's own answer belongs to an engine round trip
  //    (one more `evaluate` call with the alternative purpose), which is
  //    outside this window's perimeter. Recorded as a leftover; the replay
  //    fixture keeps its AGE_55 column so the next window starts from
  //    evidence, not from this comment.
  return doors;
}

/**
 * The second cause the generic `OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_
 * PURPOSES` stands in for (walk `offshore/other/paid/employer_no`, measured
 * 2026-09-13): the applicant declared paid activity in Indonesia AND that the
 * payer is not an Indonesian entity. Like the threshold copy above, this
 * names the applicant's OWN two answers instead of letting the catalogue
 * sentence stand in for them; it does NOT claim a rule the pack never
 * emitted, because the pack emits no reason code of its own here. Returns
 * `undefined` unless both answers are actually present, so a future cause of
 * the same generic code is never mis-attributed to this one.
 */
function paidActivityWithoutIndonesianPayerReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  if (facts.other_paid_activity !== "yes" || facts.work_payer !== "no") {
    return undefined;
  }
  return text(
    "You told us you will be paid for activity in Indonesia, and that the payer is not an Indonesian entity. No visa in our catalogue covers that combination.",
    "Anda menyampaikan bahwa Anda akan dibayar untuk aktivitas di Indonesia, dan bahwa pihak yang membayar bukan badan usaha Indonesia. Tidak ada visa dalam katalog kami yang mencakup kombinasi tersebut.",
  );
}

function e33bCollaborationNotCommittedReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  if (
    facts.sponsor_category !== "NONE" ||
    facts.sponsor_government_collaboration !== "no"
  ) {
    return undefined;
  }
  return text(
    "You told us you do not have a confirmed collaboration commitment with an Indonesian government body or institution based on your special expertise; the Second Home Golden Visa — Special-Expertise Collaboration (E33B) needs that commitment.",
    "Anda menyampaikan bahwa Anda belum memiliki komitmen kolaborasi yang terkonfirmasi dengan instansi atau lembaga pemerintah Indonesia berdasarkan keahlian khusus Anda; Visa Rumah Kedua Kolaborasi Keahlian Khusus (E33B) memerlukan komitmen tersebut.",
  );
}

/**
 * The no-path reason codes whose sentence is reconstructed from the
 * interview's OWN facts when those facts allow it. seq-20 reaches these three
 * walks through the engine's generic OPERATIONAL fallback; seq-21 reaches
 * them through two named EXCLUDE rules instead. Both spellings are listed so
 * the behaviour is identical before and after that pack is activated.
 */
const FACT_DERIVED_NO_PATH_CODES: ReadonlySet<string> = new Set([
  "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES",
  "SECOND_HOME_GUARANTEE_BELOW_THRESHOLD",
  "PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR",
  "RETIREMENT_INCOME_BELOW_THRESHOLD",
]);

/**
 * `hf.active-overstay` (any overstay) and `hf.overstay-exceeds-60-days` both
 * fire for an overstay past 60 days (seq-29, `immigration.overstay_days` gt 0
 * and gt 60). The 60-day sentence already says everything the any-overstay one
 * does, so showing both stacks two overstay reasons on one dead end: keep the
 * one that names the limit.
 */
function deStackOverstayReasons<T extends { readonly code: string }>(
  items: readonly T[],
): T[] {
  const namesLimit = items.some(
    (item) => item.code === "OVERSTAY_EXCEEDS_60_DAYS",
  );
  return items.filter(
    (item) => !(namesLimit && item.code === "ACTIVE_OVERSTAY_SETTLE_FIRST"),
  );
}

function reason(
  code: string,
  sourceIds: readonly string[],
  trustedIds: ReadonlySet<string>,
  facts?: OracleFacts,
  visitFallback?: LocalizedText,
): OutcomeReason {
  // seq-21 (W-VO-S21) gives the same three dead ends a NAMED code, so the
  // fact-derived sentences below have to follow the rename or they would
  // silently stop firing the day that pack is activated — the applicant's own
  // declared amount is strictly more useful than the static copy, which is
  // why it was written in the first place (#6441). The static entry in
  // SUPPORT_REASON_COPY remains the fallback for every walk whose facts do
  // not reconstruct the number.
  const message =
    generalSponsorReason(code, facts) ??
    (code === "RETIREMENT_INCOME_BELOW_THRESHOLD"
      ? // Its own builder only: the retirement dead end must never be
        // answered by a Second Home or paid-activity sentence drawn from
        // unrelated (stale or mixed) facts.
        (retirementIncomeBelowThresholdReason(facts ?? {}) ??
        reasonMessage(code))
      : FACT_DERIVED_NO_PATH_CODES.has(code)
        ? (secondHomeBelowThresholdReason(facts ?? {}) ??
          paidActivityWithoutIndonesianPayerReason(facts ?? {}) ??
          (code === "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES"
            ? secondHomeDepositHolderReason(facts ?? {})
            : undefined) ??
          visitFallback ??
          reasonMessage(code))
        : DEPOSIT_ROUTE_DEAD_END_CODES.has(code)
          ? (secondHomeDepositHolderReason(facts ?? {}) ?? reasonMessage(code))
          : reasonMessage(code));
  return {
    code,
    message,
    sourceIds: sourceIds.filter((id) => trustedIds.has(id)),
  };
}

// Curated, human-readable copy for HUMAN_REVIEW reason codes: the rule
// pack's own `effect.reason_code` on REQUIRE_REVIEW rules (source:
// services/visa_engine/contracts/packs/rulepack-prod-*.json), plus a
// pack-independent set the backend emits itself (disclosed-review flags +
// the minor-guardian privacy hold — see evaluate_path.py
// `_DISCLOSED_REVIEW_REASON_CODES` and `_apply_minor_privacy_hold`). A code
// missing from this map falls back to an honest generic sentence — never a
// raw code dump — so a new rule can ship without breaking this UI, and this
// map can grow independently of a rule pack release.
//
// engine-adapter.test.ts's exhaustiveness test enforces two things: every
// key here must name a code that still exists (no stale renames — see
// KNOWN_UNMAPPED_REVIEW_REASON_CODES there for the ones this map doesn't
// cover yet), and every code the current pack can emit is accounted for,
// either here or in that known-gap list.
const familySponsorPermitConflict = text(
  "The sponsor’s permit code and the stated reason it was issued do not agree. A Bali Zero advisor can check the sponsor’s permit and the document giving the basis for its issue to see whether it can support an ordinary family stay.",
  "Kode izin tinggal sponsor dan dasar penerbitan yang Anda sebutkan berbeda. Konsultan Bali Zero dapat memeriksa izin tinggal sponsor beserta dokumen yang menyebutkan dasar penerbitannya untuk menilai apakah izin tersebut dapat digunakan untuk penyatuan keluarga biasa.",
);

const unavailableEligibilityCheck = text(
  "The service could not verify the requirements for one of your routes. A Bali Zero advisor can check the employment contract or sponsor permit relevant to your application.",
  "Layanan ini belum dapat memverifikasi persyaratan salah satu jalur Anda. Konsultan Bali Zero dapat memeriksa kontrak kerja atau izin tinggal sponsor yang terkait dengan permohonan Anda.",
);

export const REVIEW_REASON_COPY: Record<string, LocalizedText> = {
  ELIGIBILITY_CHECKS_UNAVAILABLE: unavailableEligibilityCheck,
  FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT: familySponsorPermitConflict,
  STATUS_BRIDGING_REVIEW: text(
    "The bridging route you requested from your current stay needs an immigration adviser to review the available status change.",
    "Jalur bridging yang Anda minta dari izin tinggal saat ini memerlukan peninjauan penasihat keimigrasian atas perubahan status yang tersedia.",
  ),

  // D2-bis (owner ruling, 2026-09-12 20:50 WITA): every HUMAN_REVIEW string
  // must (1) name the specific fact/answer, in the applicant's own terms,
  // that the signed rules cannot decide, (2) state authoritatively that the
  // case is held deliberately for that named reason, and (3) name what
  // resolves it.
  //
  // Slice A9.6 (2026-09-25): signed seq-23 is ACTIVE in production (switched
  // from signed seq-22 on 2026-09-24) and turns every review hold seq-22
  // emitted into a named dead end or NEEDS_INPUT, so no live verdict can
  // emit any of the twelve retired codes. The six below this comment went
  // here — CALLING_VISA_REVIEW, ACTIVE_OVERSTAY,
  // CITIZENSHIP_LIST_DIVERGENCE, MINOR_WITHOUT_CONFIRMED_GUARDIAN,
  // BRIDGING_ADVERSE_HISTORY, LOCAL_MARKET_ACTIVITY_REVIEW (the E23U/E23V
  // pair that used to sit above them went with the seq-22 activation
  // itself, #6683). E33G_EXCLUDES_LOCAL_COMPANY_OWNERSHIP,
  // E33_WORK_RANGKAP_KEGIATAN_GATED and the four HARD_FILTER codes
  // (BRIDGING_ONSHORE_ONLY, BRIDGING_FROM_VISIT_ITK_PROHIBITED,
  // BRIDGING_TO_BRIDGING_PROHIBITED, VOA_NATIONALITY_ONLY) retire with
  // seq-23 too — their copy is gone from the blocks below. The
  // engine-adapter.test.ts seq-keyed list emptied in the same change.

  // fact-mapper.ts::hasUndecidableActivityAnswer raises this ONE code from 7
  // distinct question ids (business_activity, investment_vehicle,
  // retirement_basis, diaspora_connection, diaspora_documents,
  // other_purpose, other_paid_activity) whenever any of them holds an
  // answer value the signed pack cannot decide — the OutcomeReason carries
  // no field to say which. Old copy ("sits close to a legal boundary") was
  // ruled no longer acceptable (D2-bis) for being generic; named the
  // question DIMENSIONS below as the most specific honest statement
  // available, and flagged as a split candidate in the PR-O2 report.
  DISCLOSED_ACTIVITY_BOUNDARY_REVIEW: text(
    "One of your answers about your planned activity, investment vehicle, retirement basis or diaspora connection is one these rules cannot decide on their own, so no path can be confirmed yet. A Bali Zero advisor can go over it with you.",
    "Salah satu jawaban Anda mengenai aktivitas yang direncanakan, sarana investasi, dasar pensiun, atau hubungan diaspora tidak dapat diputuskan sendiri oleh aturan ini, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),

  // --- QW-4b (PR-O2, D1): the 29 codes that previously fell back to
  // GENERIC_REVIEW_REASON. Product names are copied verbatim from each
  // rule's `product_version_ids` entry in rulepack-prod-020.source.json
  // (`names.en` / `names.id`) — never shortened or re-described. Every
  // string below is written to D2-bis's three rules too: name the specific
  // fact, state the hold authoritatively, name what resolves it.

  // This block held 8 codes from rulepack-prod-020, stage HUMAN_REVIEW. All
  // eight are retired now: six (E28B, E28C, E28D, E28F, E33B,
  // GOVT_INVITATION_REQUIRED) when seq-22 activated in production on
  // 2026-09-16 (#6683), the last two (E33G_EXCLUDES_LOCAL_COMPANY_OWNERSHIP,
  // E33_WORK_RANGKAP_KEGIATAN_GATED) when signed seq-23 activated on
  // 2026-09-24 (Slice A9.6, 2026-09-25) — no live verdict can emit any of
  // them, so their copy went with this change.

  // 4 codes from rulepack-prod-020, stage HARD_FILTER with
  // `on_unknown: "HUMAN_REVIEW"` (hf.bridging.offshore / .from-visit-itk /
  // .to-bridging / hf.b1.not-voa-nationality) used to sit here. seq-23
  // retires all four — an UNKNOWN fact now resolves as a named dead end or
  // NEEDS_INPUT instead of one of these holds — so their copy went with
  // Slice A9.6 (2026-09-25). The constraint their copy was written under
  // stands for any future HARD_FILTER review code: when the underlying fact
  // is KNOWN these rules EXCLUDE the product outright; when it is UNKNOWN,
  // `evaluator.py::_partition_unknowns_by_policy` + `_reason_from_rule`
  // escalate to REVIEW and reuse the SAME reason_code (see
  // evaluator.py:355-410, 741-751) — so that copy must never read as an
  // exclusion, only as a fact still to be established; naming that missing
  // fact doubles as naming what resolves it (confirming the fact).
  // `review.e33.below-threshold-studio` (seq-22 unsigned source,
  // `fold_pack_seq22.py`'s DEFECT 3, owner decision D23 "OPTION B-STUDIO"
  // 2026-09-16): the SAME two thresholds seq-21's deleted HARD_FILTER read,
  // reinstated as a REQUIRE_REVIEW. D23 is explicit that this ONE code must
  // NEVER say a consultant or person reviews anything — it names the
  // guarantee figure the visitor DECLARED (never a figure they did not
  // declare — the twin basis's synthesised zero is not "your deposit") and
  // points to the Second Home Studio, which is where OutcomeSheet renders
  // the actual link (`/visa/second-home/studio`) for this code specifically.
  SECOND_HOME_BELOW_THRESHOLD_STUDIO: text(
    `The Second Home Visa (E33) is granted against a guarantee: qualifying property worth at least ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")}, or a bank deposit of at least ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")} held in your own name at a state bank. The figure you declared for the route you chose does not reach its threshold, so this route is not confirmed on your answers yet. The Second Home Studio shows the property and deposit routes and the numbers for your case.`,
    `Visa Rumah Kedua (E33) diberikan atas dasar jaminan: properti yang memenuhi syarat senilai minimal ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}, atau deposito bank minimal ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama Anda sendiri di bank milik negara. Angka yang Anda nyatakan untuk jalur yang Anda pilih belum mencapai ambang batasnya, sehingga jalur ini belum dapat dikonfirmasi berdasarkan jawaban Anda. Second Home Studio menampilkan jalur properti dan deposito beserta angka untuk kasus Anda.`,
  ),

  // seq-29 `review.e31j-marital-status-other`: the Kepmen M.IP-08/2025 row for E31J reads "belum
  // berusia 18 tahun dan belum kawin"; "Another status" does not attest that the applicant has
  // never married, so the route is held rather than offered or refused. Product name verbatim.
  E31J_MARITAL_STATUS_OTHER_REVIEW: text(
    "The Family Visa — Child Joining Sibling ITAS/ITAP Holder (E31J) is only for applicants under 18 who have never married, and your marital status was recorded as another status, so this route is not confirmed on your answers yet. A Bali Zero advisor can go over your marital status with you.",
    "Visa Keluarga Anak yang Bergabung dengan Saudara Kandung Pemegang ITAS/ITAP (E31J) hanya berlaku untuk pemohon di bawah usia 18 tahun yang belum menikah, dan status perkawinan Anda tercatat sebagai status lain, sehingga jalur ini belum dapat dikonfirmasi berdasarkan jawaban Anda. Konsultan Bali Zero dapat membahas status perkawinan Anda bersama Anda.",
  ),

  // 17 pack-independent codes emitted by evaluate_path.py directly.
  //
  // CONFLICTING_IMMIGRATION_STATUS_REVIEW is a DisclosedReviewFlag
  // (api_models.py) with no current trigger in fact-mapper.ts — unlike
  // CITIZENSHIP_LIST_DIVERGENCE's precise nationality-list logic, there is
  // no `when` clause to read for which two status answers conflict. Named
  // as specifically as the code allows; flagged in the PR-O2 report as
  // meaning not fully pinned to a specific fact pair (not a split
  // candidate — there is no enumerable second cause to split out).
  CONFLICTING_IMMIGRATION_STATUS_REVIEW: text(
    "Your answers about your current immigration status conflict with each other, so no path can be confirmed yet. A Bali Zero advisor can go over which status is correct with you.",
    "Jawaban Anda tentang status keimigrasian Anda saat ini saling bertentangan, sehingga belum ada jalur yang dapat dipastikan. Konsultan Bali Zero dapat membahas status mana yang benar bersama Anda.",
  ),
  // `_apply_decisive_source_authority_hold` (evaluate_path.py:1097-1198):
  // abstains an otherwise-conclusive result when a citation the decision
  // itself relies on isn't authoritative/applicable, or its freshness is
  // unknown/stale. About the SOURCE behind the result, not an applicant
  // answer — D2-bis rule 1's "applicant's own terms" framing does not fit
  // this category, since nothing the applicant said caused this; named the
  // source mechanism as specifically as the code allows instead.
  DECISIVE_PRIMARY_SOURCE_NOT_APPLICABLE: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
  DECISIVE_SOURCE_FRESHNESS_UNKNOWN: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
  DECISIVE_SOURCE_STALE: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
  // `_DISCLOSED_REVIEW_REASON_CODES` (evaluate_path.py:1014-1027) +
  // `_apply_disclosed_review_flags` (1304-1354): applicant self-disclosures,
  // never a legal eligibility claim — carry no source_refs by design.
  //
  // Owner-directed wording, revised twice (both rounds deliberately against
  // an example offered — do NOT assert the sponsor's nationality as the
  // cause; a parallel PR, D2, is narrowing this code's trigger from "any
  // sponsor-status answer" to "answered unsure about the sponsor, or the
  // product itself is sponsor-dependent", so anything naming nationality
  // would go FALSE the day that merges). Round 2 (owner's ruling on a
  // refuter objection to round 1, ACCEPTED — not dissent, adopted): round
  // 1's "the sponsor's own stay permit could not be established from the
  // answers given" implied a permit is needed at all, which is false when
  // the sponsor is an Indonesian citizen who holds no stay permit and needs
  // none. "Whether your sponsor holds a stay permit of their own has not
  // been established HERE" (owner's exact approved phrase) stays true under
  // the current trigger, the narrowed D2 trigger, AND the Indonesian-sponsor
  // case — it says the question wasn't settled by this tool, never that a
  // permit exists or is required.
  DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW: text(
    "This case is paused because whether your sponsor holds a stay permit of their own has not been established here — confirming the sponsor's own stay permit is what resolves it.",
    "Kasus ini ditunda karena belum dapat dipastikan di sini apakah sponsor Anda memiliki izin tinggal sendiri — konfirmasi izin tinggal sponsor tersebut adalah yang akan menyelesaikannya.",
  ),
  DISCLOSED_BLACKLIST_ENTRY_REVIEW: text(
    "You flagged a blacklist entry in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can go over your situation with you.",
    "Pengungkapan Anda menandai adanya pencantuman dalam daftar hitam, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat membahas situasi tersebut bersama Anda.",
  ),
  DISCLOSED_CRIMINAL_RECORD_REVIEW: text(
    "You flagged a criminal record concern in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai adanya masalah catatan kriminal dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  DISCLOSED_DIPLOMATIC_PASSPORT_REVIEW: text(
    "You flagged holding a diplomatic passport in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai kepemilikan paspor diplomatik dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  DISCLOSED_HEALTH_CONCERN_REVIEW: text(
    "You flagged a health concern in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai adanya masalah kesehatan dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  DISCLOSED_IMMIGRATION_INVESTIGATION_REVIEW: text(
    "You flagged an open immigration investigation in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review its status with you.",
    "Anda menandai adanya pemeriksaan keimigrasian yang sedang berjalan dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau statusnya bersama Anda.",
  ),
  // fact-mapper.ts: raised when trip_scope === "multiple".
  DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW: text(
    "You said your trip serves more than one purpose, so no path can be confirmed yet. A Bali Zero advisor can go over with you how those purposes fit together.",
    "Anda menyatakan bahwa perjalanan Anda memiliki lebih dari satu tujuan, sehingga belum ada jalur yang dapat dipastikan. Konsultan Bali Zero dapat meninjau bagaimana tujuan-tujuan tersebut digabungkan bersama Anda.",
  ),
  DISCLOSED_PEP_OR_SANCTIONS_REVIEW: text(
    "You flagged a politically-exposed-person or sanctions-list concern in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai adanya masalah terkait status politically exposed person atau daftar sanksi dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  DISCLOSED_PRIOR_VISA_REFUSAL_REVIEW: text(
    "You flagged a prior visa refusal in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai adanya penolakan visa sebelumnya dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  DISCLOSED_SOURCE_OF_FUNDS_REVIEW: text(
    "You flagged an unclear source of funds in your disclosures, so no path can be confirmed yet. A Bali Zero advisor can review the details with you.",
    "Anda menandai sumber dana yang tidak jelas dalam pengungkapan Anda, sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat meninjau detailnya bersama Anda.",
  ),
  // fact-mapper.ts: raised when ANY answer across the interview equals
  // "unsure" — the OutcomeReason carries no field for which question. One
  // code, as many potential causes as there are questions; flagged as a
  // split candidate in the PR-O2 report.
  DISCLOSED_UNCERTAINTY_REVIEW: text(
    'One of your answers was marked "unsure," so no path can be confirmed yet. A Bali Zero advisor can go over that answer with you.',
    'Salah satu jawaban Anda ditandai "tidak yakin," sehingga belum ada jalur yang dapat dikonfirmasi. Konsultan Bali Zero dapat membahas jawaban tersebut bersama Anda.',
  ),
  // `_apply_minor_privacy_hold` (evaluate_path.py:1033-1094): a categorical
  // privacy-policy hold on ANY known minor, distinct from the pack's own
  // MINOR_WITHOUT_CONFIRMED_GUARDIAN rule (`family.sponsor_confirmed ==
  // false`) — this one fires because the public evaluation contract has no
  // guardian-identity/consent fact at all, so no automated supported
  // outcome can ever be safe for a minor here, regardless of what the pack
  // itself concluded. Resolution is necessarily off-platform (a person
  // reviewing guardian identity/consent directly) since this adapter "may
  // only abstain" by its own docstring.
  MINOR_GUARDIAN_PRIVACY_REVIEW: text(
    "You told us no parent or legal guardian is filling this in with the applicant, who is under 18. A Bali Zero consultant can pick this up with you once an adult is present.",
    "Anda menyampaikan bahwa tidak ada orang tua atau wali sah yang mengisi ini bersama pemohon yang berusia di bawah 18 tahun. Konsultan Bali Zero dapat melanjutkan bersama Anda setelah ada orang dewasa yang mendampingi.",
  ),
  // `_apply_safety_critical_source_hold` (evaluate_path.py:1201-1301): same
  // source-integrity pattern as the DECISIVE_* trio above, but global to
  // every currently active `safety_critical: true` rule rather than only
  // the specific citations a given result relied on. Same D2-bis rule 1
  // caveat as the DECISIVE_* trio: not an applicant-fact code.
  SAFETY_CRITICAL_PRIMARY_SOURCE_NOT_APPLICABLE: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
  SAFETY_CRITICAL_SOURCE_FRESHNESS_UNKNOWN: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
  SAFETY_CRITICAL_SOURCE_STALE: text(
    "One of the official sources behind this result needs a fresh check before the result can stand. A Bali Zero advisor can go over it with you.",
    "Salah satu sumber resmi di balik hasil ini perlu diperiksa ulang sebelum hasilnya dapat dipakai. Konsultan Bali Zero dapat membahasnya bersama Anda.",
  ),
};

export interface ReviewReasonElements {
  rule: LocalizedText;
  checked: LocalizedText;
  prepare: LocalizedText;
  handling: LocalizedText;
}

export const REVIEW_REASON_ELEMENTS: Partial<
  Record<string, ReviewReasonElements>
> = {
  MINOR_GUARDIAN_PRIVACY_REVIEW: {
    rule: text(
      "Indonesian personal-data law (UU PDP) does not let someone under 18 consent to this assessment on their own.",
      "Undang-undang pelindungan data pribadi Indonesia (UU PDP) tidak mengizinkan orang berusia di bawah 18 tahun memberikan persetujuan atas penilaian ini sendiri.",
    ),
    checked: text(
      "That an adult with parental responsibility or legal guardianship is acting for the applicant.",
      "Bahwa orang dewasa dengan tanggung jawab orang tua atau perwalian sah bertindak untuk pemohon.",
    ),
    prepare: text(
      "A parent or legal guardian who can complete the request together with the applicant.",
      "Orang tua atau wali sah yang dapat melengkapi permohonan bersama pemohon.",
    ),
    handling: text(
      "A Bali Zero consultant can confirm the guardian before any application step.",
      "Konsultan Bali Zero dapat memastikan wali sebelum langkah permohonan apa pun.",
    ),
  },
  DISCLOSED_CRIMINAL_RECORD_REVIEW: {
    rule: text(
      "This result is paused because you disclosed a criminal record or an ongoing case. A Bali Zero advisor can review it with you before any path is confirmed.",
      "Hasil ini ditunda karena Anda mengungkapkan catatan kriminal atau perkara yang masih berjalan. Konsultan Bali Zero dapat meninjaunya bersama Anda sebelum jalur mana pun dikonfirmasi.",
    ),
    checked: text(
      "A Bali Zero advisor can read what you disclosed against the immigration record requirements for the route you asked about, and assess whether it can be submitted as it stands.",
      "Konsultan Bali Zero dapat membaca apa yang Anda ungkapkan terhadap persyaratan catatan keimigrasian untuk jalur yang Anda tanyakan, lalu menilai apakah berkas tersebut dapat diajukan apa adanya.",
    ),
    prepare: text(
      "Have the dates and the issuing authority of any court or police record ready, together with any document showing the case is closed. Send nothing here — a Bali Zero advisor can tell you where each document goes.",
      "Siapkan tanggal dan instansi penerbit dari setiap catatan pengadilan atau kepolisian, beserta dokumen apa pun yang menunjukkan perkara telah ditutup. Jangan kirimkan apa pun di sini — konsultan Bali Zero dapat memberi tahu ke mana setiap dokumen harus dikirim.",
    ),
    handling: text(
      "A Bali Zero advisor can review this before a path is confirmed, and can tell you the timing for your case.",
      "Konsultan Bali Zero dapat meninjau hal ini sebelum jalur dikonfirmasi, dan dapat memberi tahu Anda perkiraan waktu untuk kasus Anda.",
    ),
  },
};

export const GENERIC_REVIEW_REASON: LocalizedText = text(
  "Some of your answers need a review before a path can be confirmed. A Bali Zero advisor can go over them with you.",
  "Beberapa jawaban Anda perlu ditinjau sebelum jalur dapat dikonfirmasi. Konsultan Bali Zero dapat membahasnya bersama Anda.",
);

// D3-4 (PR-D3, owner ruling SHWEB-20260911) had added a STEPCHILD-only
// variant here: `reviewReason` special-cased a
// `family_stepchild_sponsor_permit_confirmed` answer threaded through
// `BuildEngineOutcomeOptions.facts`, on the theory that E31D might
// implicitly need the sponsor's own stay permit. REMOVED (owner ruling
// SHWEB-20260911, 2026-09-13, fresh grader review; PR-D3d): no such
// requirement exists for E31D (tree.ts no longer asks the question; see the
// comment left in its place), so the fact can never be populated and the
// branch below was dead. `DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW`'s own copy in
// `REVIEW_REASON_COPY` is correct for every caller now, STEPCHILD included —
// pinned by the "gives a STEPCHILD walk the same ambiguous-sponsor copy..."
// test in engine-adapter.test.ts.
export const SECOND_HOME_PROPERTY_TITLE_STUDIO_COPY: {
  readonly non_qualifying: LocalizedText;
  readonly unsure: LocalizedText;
} = {
  non_qualifying: text(
    `The Second Home Visa (E33) is granted against a guarantee: a completed apartment or flat under strata title (hak pakai atas satuan rumah susun) in your own name worth at least ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")}, or a bank deposit of at least ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")} held in your own name at a state bank. Under Permenkumham 22/2023, villas, leasehold or freehold land, HGB titles, and off-plan units do not count toward the property route, so this route is not confirmed on your answers yet. The Second Home Studio shows the property and deposit routes and the numbers for your case.`,
    `Visa Rumah Kedua (E33) diberikan atas dasar jaminan: apartemen atau rumah susun selesai dibangun dengan hak pakai atas satuan rumah susun atas nama Anda sendiri senilai minimal ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}, atau deposito bank minimal ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama Anda sendiri di bank milik negara. Berdasarkan Permenkumham 22/2023, vila, tanah sewa (leasehold) atau hak milik, HGB, dan unit inden (off-plan) tidak termasuk dalam jalur properti yang memenuhi syarat, sehingga jalur ini belum dapat dikonfirmasi berdasarkan jawaban Anda. Second Home Studio menampilkan jalur properti dan deposito beserta angka untuk kasus Anda.`,
  ),
  unsure: text(
    `The Second Home Visa (E33) is granted against a guarantee: a completed apartment or flat under strata title (hak pakai atas satuan rumah susun) in your own name worth at least ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "en-US")}, or a bank deposit of at least ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "en-US")} held in your own name at a state bank. Because you were unsure whether the property has a completed strata title in your own name, this route is not confirmed on your answers yet. The Second Home Studio shows the property and deposit routes and the numbers for your case.`,
    `Visa Rumah Kedua (E33) diberikan atas dasar jaminan: apartemen atau rumah susun selesai dibangun dengan hak pakai atas satuan rumah susun atas nama Anda sendiri senilai minimal ${usd(SECOND_HOME_PROPERTY_THRESHOLD_USD, "id-ID")}, atau deposito bank minimal ${usd(SECOND_HOME_DEPOSIT_THRESHOLD_USD, "id-ID")} atas nama Anda sendiri di bank milik negara. Karena Anda belum yakin apakah properti tersebut memiliki hak pakai atas satuan rumah susun yang telah selesai atas nama Anda sendiri, jalur ini belum dapat dikonfirmasi berdasarkan jawaban Anda. Second Home Studio menampilkan jalur properti dan deposito beserta angka untuk kasus Anda.`,
  ),
};

function secondHomeStudioReviewReason(
  facts: OracleFacts,
): LocalizedText | undefined {
  const basis =
    facts.category === "invest"
      ? facts.investment_vehicle
      : facts.category === "retirement"
        ? facts.retirement_basis
        : facts.category === "second_home"
          ? facts.secondhome_basis
          : undefined;
  if (basis !== undefined && basis !== "property") {
    return undefined;
  }
  if (
    facts.secondhome_property_title === "non_qualifying_leasehold_villa_offplan"
  ) {
    return SECOND_HOME_PROPERTY_TITLE_STUDIO_COPY.non_qualifying;
  }
  if (facts.secondhome_property_title === "unsure") {
    return SECOND_HOME_PROPERTY_TITLE_STUDIO_COPY.unsure;
  }
  return undefined;
}

function reviewReason(
  code: string,
  sourceIds: readonly string[],
  trustedIds: ReadonlySet<string>,
  facts?: OracleFacts,
): OutcomeReason {
  const factDerived =
    code === SECOND_HOME_STUDIO_REVIEW_REASON_CODE && facts
      ? secondHomeStudioReviewReason(facts)
      : undefined;
  const message =
    factDerived ??
    generalSponsorReason(code, facts) ??
    ownCopy(REVIEW_REASON_COPY, code);
  if (message === undefined) {
    if (process.env.NODE_ENV !== "production") {
      throw new VisaOracleResponseError("RESPONSE_INVARIANT");
    }
    if (!emittedUnmappedReviewReasonCodes.has(code)) {
      emittedUnmappedReviewReasonCodes.add(code);
      emitVisaOracleTelemetry({
        event: "visa_oracle_v2_review_reason_unmapped_code",
        code,
      });
    }
  }
  return {
    code,
    message: message ?? GENERIC_REVIEW_REASON,
    sourceIds: sourceIds.filter((id) => trustedIds.has(id)),
  };
}

// Curated, human-readable copy for `notices[]` (PLAN VISA-ORACLE-DW-20260919
// §1.6, slice A2, R-SEQ) — the channel every disclosure the ruling wants
// KEPT ON A CANDIDATE lands on instead of a hold. Unlike REVIEW_REASON_COPY
// a notice never changes state or candidates: it names a fact to check
// before submission on whatever verdict the pack already reached. D2-bis's
// legal-exposure rule for review copy binds identically here — never
// "cleared"/"approved"/"no issue"/"guaranteed" (`engine-adapter.test.ts`'s
// banned-word test enforces this on this table specifically), and the
// PEP/sanctions and source-of-funds entries say the compliance check runs
// AT SUBMISSION rather than implying it already happened.
//
// `OBSOLETE_PRODUCT_CODE` is the one code the engine already emits today
// (`evaluator.py::_build_notices`, origin/main). The other ten are what A1'
// (`evaluate_path.py::_DISCLOSED_CONDITION_REASON_CODES`, closed branch
// `6c6941e15b`) will emit once R-SEQ clears it to merge — this table ships
// first so the channel is never dark on the day that PR opens.
export const NOTICE_CONDITION_COPY: Record<string, LocalizedText> = {
  ELIGIBILITY_CHECKS_UNAVAILABLE: unavailableEligibilityCheck,
  FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT: familySponsorPermitConflict,
  FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED: text(
    "The visit option shown here does not settle your eligibility for a family stay permit. Check whether your sponsor holds a Golden Visa to assess the family permit.",
    "Pilihan kunjungan ini belum menentukan kelayakan Anda untuk izin tinggal keluarga. Periksa apakah sponsor Anda memegang Golden Visa agar izin tinggal keluarga dapat dinilai.",
  ),
  OBSOLETE_PRODUCT_CODE: text(
    "The visa code you referenced has been retired and reclassified. Your result reflects the current, equivalent product in our catalogue.",
    "Kode visa yang Anda referensikan sudah tidak berlaku dan telah diklasifikasikan ulang. Hasil Anda mencerminkan produk setara yang berlaku saat ini dalam katalog kami.",
  ),
  DISCLOSED_HEALTH_CONCERN_CONDITION: text(
    "You flagged a health concern in your disclosures. A Bali Zero advisor can review the details with you before submission and let you know what supporting documentation, if any, to prepare.",
    "Anda menandai adanya masalah kesehatan dalam pengungkapan Anda. Konsultan Bali Zero dapat meninjau detailnya bersama Anda sebelum pengajuan dan memberi tahu dokumen pendukung, jika ada, yang perlu disiapkan.",
  ),
  DISCLOSED_PRIOR_VISA_REFUSAL_CONDITION: text(
    "You flagged a prior visa refusal in your disclosures. A Bali Zero advisor can review the refusal details with you before submission and tell you what documentation to prepare.",
    "Anda menandai adanya penolakan visa sebelumnya dalam pengungkapan Anda. Konsultan Bali Zero dapat meninjau detail penolakan tersebut bersama Anda sebelum pengajuan dan memberi tahu dokumen yang perlu disiapkan.",
  ),
  DISCLOSED_UNCERTAINTY_CONDITION: text(
    'One of your answers was marked "unsure." A Bali Zero advisor can confirm that answer with you before submission and tell you what to prepare once it is settled.',
    'Salah satu jawaban Anda ditandai "tidak yakin." Konsultan Bali Zero dapat memastikan jawaban tersebut bersama Anda sebelum pengajuan dan memberi tahu apa yang perlu disiapkan setelah dipastikan.',
  ),
  DISCLOSED_PEP_OR_SANCTIONS_CONDITION: text(
    "You flagged a politically-exposed-person or sanctions-list concern in your disclosures. A compliance check against PEP and sanctions records runs at submission, and a Bali Zero advisor can tell you what documentation to prepare for it.",
    "Anda menandai adanya masalah terkait status politically exposed person atau daftar sanksi dalam pengungkapan Anda. Pemeriksaan kepatuhan terhadap data PEP dan daftar sanksi dilakukan pada saat pengajuan, dan konsultan Bali Zero dapat memberi tahu dokumen yang perlu disiapkan untuk itu.",
  ),
  DISCLOSED_SOURCE_OF_FUNDS_CONDITION: text(
    "You flagged an unclear source of funds in your disclosures. A source-of-funds compliance check runs at submission, and a Bali Zero advisor can tell you what supporting documentation to prepare for it.",
    "Anda menandai sumber dana yang tidak jelas dalam pengungkapan Anda. Pemeriksaan kepatuhan atas sumber dana dilakukan pada saat pengajuan, dan konsultan Bali Zero dapat memberi tahu dokumen pendukung yang perlu disiapkan untuk itu.",
  ),
  DISCLOSED_DIPLOMATIC_PASSPORT_CONDITION: text(
    "You flagged holding a diplomatic passport in your disclosures. A Bali Zero advisor can review the diplomatic-passport details with you before submission and tell you what documentation to prepare.",
    "Anda menandai kepemilikan paspor diplomatik dalam pengungkapan Anda. Konsultan Bali Zero dapat meninjau detail paspor diplomatik tersebut bersama Anda sebelum pengajuan dan memberi tahu dokumen yang perlu disiapkan.",
  ),
  DISCLOSED_AMBIGUOUS_SPONSOR_CONDITION: text(
    "Whether your sponsor holds a stay permit of their own has not been established here. A Bali Zero advisor can confirm the sponsor's own stay permit with you before submission and tell you what to prepare.",
    "Belum dapat dipastikan di sini apakah sponsor Anda memiliki izin tinggal sendiri. Konsultan Bali Zero dapat memastikan izin tinggal sponsor tersebut bersama Anda sebelum pengajuan dan memberi tahu apa yang perlu disiapkan.",
  ),
  DISCLOSED_MULTI_PURPOSE_TRIP_CONDITION: text(
    "You said your trip serves more than one purpose. A Bali Zero advisor can go over with you how those purposes fit together before submission and tell you what to prepare.",
    "Anda menyatakan bahwa perjalanan Anda memiliki lebih dari satu tujuan. Konsultan Bali Zero dapat meninjau bagaimana tujuan-tujuan tersebut digabungkan bersama Anda sebelum pengajuan dan memberi tahu apa yang perlu disiapkan.",
  ),
  CONFLICTING_IMMIGRATION_STATUS_CONDITION: text(
    "Your answers about your current immigration status conflict with each other. A Bali Zero advisor can confirm which status is correct with you before submission and tell you what to prepare.",
    "Jawaban Anda tentang status keimigrasian Anda saat ini saling bertentangan. Konsultan Bali Zero dapat memastikan status mana yang benar bersama Anda sebelum pengajuan dan memberi tahu apa yang perlu disiapkan.",
  ),
  // Slice A3-M (DRAFT-SPEC-A3-1.v2-M §4.1, M4): backed by
  // `_DISCLOSED_CONDITION_REASON_CODES` (evaluate_path.py). BLACKLIST_ENTRY
  // and IMMIGRATION_INVESTIGATION moved to `HOLDING_DISCLOSED_FLAGS` +
  // `REVIEW_REASON_COPY` (NC-03), leaving PAST_OVERSTAY as the condition row.
  DISCLOSED_PAST_OVERSTAY_CONDITION: text(
    "You flagged a past overstay in your disclosures. A Bali Zero advisor can review the dates and any penalty record with you before submission and tell you what to prepare.",
    "Anda menandai riwayat overstay dalam pengungkapan Anda. Konsultan Bali Zero dapat meninjau tanggal dan catatan sanksi terkait bersama Anda sebelum pengajuan dan memberi tahu apa yang perlu disiapkan.",
  ),
};

export const GENERAL_SPONSOR_CONDITION = text(
  "Your sponsorship details are still unclear. A Bali Zero advisor can help you confirm them.",
  "Rincian sponsor Anda masih belum jelas. Konsultan Bali Zero dapat membantu Anda mengonfirmasinya.",
);

export const GENERIC_NOTICE_CONDITION: LocalizedText = text(
  "An additional condition applies to this result — a Bali Zero advisor can go over it with you before submission.",
  "Kondisi tambahan berlaku untuk hasil ini — konsultan Bali Zero dapat membahasnya bersama Anda sebelum pengajuan.",
);

/**
 * Per-identifier copy for `display.candidates[].prohibited_activities` (PR-20).
 * Every identifier in the newest signed pack must have an entry here; an
 * unknown identifier from a future pack is silently dropped by
 * `prohibitedActivitiesFor` so a raw identifier code never reaches the DOM.
 */
export const UNRENDERED_PROHIBITED_ACTIVITIES: ReadonlySet<string> = new Set([
  // The signed pack lists business_meetings on A1/B1/C1/C6, but the official
  // pages and Bali Zero's own catalogue say those visas allow business
  // meetings, negotiations and signing (tests/scripts/test_c1_c6_price_descriptions.py).
  // No copy means nothing renders; the divergence is a pack-side item.
  "business_meetings",
]);

export const PROHIBITED_ACTIVITY_COPY: Readonly<Record<string, LocalizedText>> =
  {
    continuous_supervision_production_sales: text(
      "Continuously supervising production or sales activities in Indonesia",
      "Mengawasi kegiatan produksi atau penjualan secara terus-menerus di Indonesia",
    ),
    corporate_establishment: text(
      "Establishing or incorporating a company in Indonesia",
      "Mendirikan perusahaan di Indonesia",
    ),
    deposit_value_below_commitment: text(
      "Letting the immigration guarantee deposit fall below the amount in your commitment letter while the permit is valid",
      "Membiarkan nilai deposito Jaminan Keimigrasian turun di bawah nilai dalam surat pernyataan komitmen selama izin tinggal berlaku",
    ),
    employment_relationship: text(
      "Working under an employment relationship in Indonesia",
      "Bekerja dalam hubungan kerja di Indonesia",
    ),
    exit_terminates_permit: text(
      "Leaving Indonesia ends this permit",
      "Izin ini berakhir apabila Anda keluar dari wilayah Indonesia",
    ),
    guarantee_value_below_commitment: text(
      "Letting the immigration guarantee fall below the amount in your commitment letter while the permit is valid",
      "Membiarkan nilai Jaminan Keimigrasian turun di bawah nilai dalam surat pernyataan komitmen selama izin tinggal berlaku",
    ),
    hr_personnel_positions: text(
      "Holding a human resources or personnel management position",
      "Menduduki jabatan yang mengurusi personalia atau sumber daya manusia",
    ),
    indonesian_company_ownership: text(
      "Owning or holding shares in a company in Indonesia",
      "Memiliki perusahaan atau saham perusahaan di Indonesia",
    ),
    indonesian_source_compensation_including_in_kind: text(
      "Receiving compensation, wages, or in-kind benefits from an Indonesian source",
      "Menerima imbalan atau upah, termasuk dalam bentuk barang, dari sumber di Indonesia",
    ),
    indonesian_source_remuneration: text(
      "Receiving wages, fees, or similar remuneration from a person or company in Indonesia",
      "Menerima upah, imbalan, atau sejenisnya dari perorangan atau perusahaan di Indonesia",
    ),
    journalism: text(
      "Conducting journalism or news-reporting activities",
      "Melakukan kegiatan jurnalistik atau peliputan berita",
    ),
    operational_work: text(
      "Performing day-to-day operational work in the company",
      "Melakukan pekerjaan operasional sehari-hari di perusahaan",
    ),
    operational_work_beyond_management_and_ownership: text(
      "Performing day-to-day technical or hands-on work beyond company management and ownership",
      "Melakukan pekerjaan teknis sehari-hari di luar pengelolaan dan kepemilikan perusahaan",
    ),
    operational_work_outside_managing_subsidiary: text(
      "Performing day-to-day work outside establishing and managing the Indonesian subsidiary or branch",
      "Melakukan pekerjaan sehari-hari di luar pendirian dan pengelolaan cabang atau anak perusahaan di Indonesia",
    ),
    overstay: text(
      "Staying in Indonesia beyond the validity period of your stay permit",
      "Tinggal di wilayah Indonesia melebihi jangka waktu izin tinggal",
    ),
    paid_employment: text(
      "Engaging in paid employment in Indonesia",
      "Melakukan pekerjaan berbayar di Indonesia",
    ),
    passive_investment_management: text(
      "Using this work permit solely to hold or manage passive investments",
      "Menggunakan visa kerja ini semata-mata untuk memegang atau mengelola investasi pasif",
    ),
    political_activity: text(
      "Participating in political activities in Indonesia",
      "Mengikuti kegiatan politik di Indonesia",
    ),
    sale_of_goods_or_services: text(
      "Selling goods or services, unless your work requires it",
      "Menjual barang atau jasa, kecuali diperlukan dalam pekerjaan Anda",
    ),
    sale_of_goods_or_services_beyond_remote_work: text(
      "Selling goods or services in Indonesia beyond your remote work for an employer outside Indonesia",
      "Menjual barang atau jasa di Indonesia di luar pekerjaan jarak jauh untuk pemberi kerja di luar Indonesia",
    ),
    selling_goods_services: text(
      "Selling goods or services",
      "Menjual barang atau jasa",
    ),
    study: text("Studying in Indonesia", "Menempuh pendidikan di Indonesia"),
    work_for_indonesian_entity: text(
      "Working for an employer or entity based in Indonesia",
      "Bekerja untuk pemberi kerja atau badan usaha yang berkedudukan di Indonesia",
    ),
    work_for_non_diplomat_employer: text(
      "Working for any employer other than the sponsoring foreign diplomat",
      "Bekerja untuk pemberi kerja selain diplomat asing yang menjadi penjamin",
    ),
    work_for_non_sponsor_entity: text(
      "Working for a company or entity other than the sponsoring company",
      "Bekerja untuk perusahaan atau badan usaha selain perusahaan penjamin",
    ),
    work_for_standard_corporate_employers: text(
      "Working for a standard commercial or corporate employer in Indonesia",
      "Bekerja untuk perusahaan komersial atau korporasi umum di Indonesia",
    ),
    work_inconsistent_with_permit: text(
      "Doing work that does not match your stay permit",
      "Melakukan pekerjaan yang tidak sesuai dengan izin tinggal",
    ),
  };

const E33_DUAL_ACTIVITY_REPORTING_COPY: LocalizedText = text(
  "Working or studying without reporting it to Immigration as a dual activity",
  "Bekerja atau menempuh pendidikan tanpa melaporkannya ke Imigrasi sebagai rangkap kegiatan",
);

/**
 * Product-scoped overrides for shared `prohibited_activities` identifiers.
 * Only E33 and E33E carry the official imigrasi.go.id sentence allowing work
 * or study through dual-activity reporting (pelaporan rangkap kegiatan) to
 * Immigration; E33A/B/C/F keep the base sentence.
 */
export const PROHIBITED_ACTIVITY_PRODUCT_COPY: Readonly<
  Record<string, Readonly<Record<string, LocalizedText>>>
> = {
  E33: {
    work_inconsistent_with_permit: E33_DUAL_ACTIVITY_REPORTING_COPY,
  },
  E33E: {
    work_inconsistent_with_permit: E33_DUAL_ACTIVITY_REPORTING_COPY,
  },
};

export function prohibitedActivitiesFor(
  productCode: string,
  identifiers: readonly string[] | undefined,
): LocalizedText[] {
  if (!identifiers || identifiers.length === 0) return [];
  const overrides = Object.prototype.hasOwnProperty.call(
    PROHIBITED_ACTIVITY_PRODUCT_COPY,
    productCode,
  )
    ? PROHIBITED_ACTIVITY_PRODUCT_COPY[productCode]
    : undefined;
  const seenIdentifiers = new Set<string>();
  const seenEn = new Set<string>();
  const resolved: LocalizedText[] = [];
  for (const identifier of identifiers) {
    if (seenIdentifiers.has(identifier)) continue;
    seenIdentifiers.add(identifier);
    const copy =
      overrides && Object.prototype.hasOwnProperty.call(overrides, identifier)
        ? overrides[identifier]
        : Object.prototype.hasOwnProperty.call(
              PROHIBITED_ACTIVITY_COPY,
              identifier,
            )
          ? PROHIBITED_ACTIVITY_COPY[identifier]
          : undefined;
    if (copy !== undefined && !seenEn.has(copy.en)) {
      seenEn.add(copy.en);
      resolved.push(copy);
    }
  }
  return resolved;
}

/** Codes already reported this session (N3): a monitored event fires once
 * per unmapped code, never once per render. Module-scoped by design — the
 * gap is in this table, not in one particular decision. */
const reportedUnmappedNoticeCodes = new Set<string>();
const emittedUnmappedReviewReasonCodes = new Set<string>();

/**
 * `notices[]` → a named condition (N1-N3). A code missing from
 * `NOTICE_CONDITION_COPY` is a defect in THIS table, never a value safe to
 * show verbatim: in development/test it throws immediately so the gap is
 * caught before ship; in production it falls back to a neutral sentence and
 * reports the gap once via `emitVisaOracleTelemetry` (the surface's existing
 * closed telemetry boundary, `_lib/telemetry.ts`) naming the code — itself a
 * fixed system identifier under the engine's `ReasonCode` pattern
 * (`models.py:95-96`), never applicant-supplied text.
 */
function condition(
  code: string,
  sourceIds: readonly string[],
  trustedIds: ReadonlySet<string>,
  facts?: OracleFacts,
): OutcomeReason {
  const message =
    code === "DISCLOSED_AMBIGUOUS_SPONSOR_CONDITION" &&
    usesGeneralSponsorQuestion(facts)
      ? GENERAL_SPONSOR_CONDITION
      : ownCopy(NOTICE_CONDITION_COPY, code);
  if (message === undefined) {
    if (process.env.NODE_ENV !== "production") {
      throw new VisaOracleResponseError("RESPONSE_INVARIANT");
    }
    if (!reportedUnmappedNoticeCodes.has(code)) {
      reportedUnmappedNoticeCodes.add(code);
      emitVisaOracleTelemetry({
        event: "visa_oracle_v2_notice_unmapped_code",
        code,
      });
    }
    return {
      code,
      message: GENERIC_NOTICE_CONDITION,
      sourceIds: sourceIds.filter((id) => trustedIds.has(id)),
    };
  }
  return {
    code,
    message,
    sourceIds: sourceIds.filter((id) => trustedIds.has(id)),
  };
}

/**
 * V08: the visit-visa codes whose own official page the "Legal references"
 * link may open. Scoped on purpose: E33 and every other code keep the source's
 * canonical URL untouched.
 */
const PER_CODE_REFERENCE_CODES: ReadonlySet<string> = new Set([
  "B1",
  "C1",
  "C2",
  "C6",
]);

const CATALOGUE_SOURCE_ID_PREFIX = "6f5135f2-";

/**
 * The Kepmen visa catalogue record (6f5135f2) is cited by canonical URL
 * `.../wna/daftar-visa-indonesia` and carries one PAGE locator per code
 * (`/wna/daftar-visa-indonesia/C1`). Every candidate citing this record
 * shares its URL. Check all their codes before applying the visit-page
 * allowlist, or C2 and E28B would both get the C2 page.
 */
function perCodeReferenceUrl(
  source: VisaOracleSourceRecord,
  url: string,
  candidateCodes: readonly string[],
): string {
  if (!source.source_record_id.startsWith(CATALOGUE_SOURCE_ID_PREFIX))
    return url;
  const codes = new Set(candidateCodes);
  if (codes.size !== 1) return url;
  const [code] = [...codes];
  if (!PER_CODE_REFERENCE_CODES.has(code)) return url;
  const parsed = new URL(url);
  const basePath = parsed.pathname.replace(/\/+$/, "");
  const wanted = `${basePath}/${code}`;
  if (!Array.isArray(source.locators)) return url;
  const hasLocator = source.locators.some(
    (locator) => locator?.kind === "PAGE" && locator.value === wanted,
  );
  if (!hasLocator) return url;
  parsed.pathname = wanted;
  return parsed.href;
}

function outcomeSource(
  source: VisaOracleSourceRecord,
  candidateCodes: readonly string[] = [],
): OutcomeSource | null {
  const trusted = trustedPrimarySourceUrl(source.canonical_url);
  if (!trusted) return null;
  const url = perCodeReferenceUrl(source, trusted, candidateCodes);
  return {
    id: source.source_record_id,
    title: source.title,
    publisher: source.publisher,
    url,
    ...(url !== trusted ? { cataloguePageCode: candidateCodes[0] } : {}),
    authority: source.authority_type,
    primary: source.is_primary_authority,
    // These two feed a line that reads "Effective X · observed Y" ABOUT THE
    // SOURCE, so they must carry the document's own dates.
    //
    // They used to read `source.applicability.*`, which is not a property of
    // the document at all: the backend writes the decision's evaluation clock
    // into every cited source's applicability block (`_build_sources_dto` in
    // evaluate_path.py sets effective_at/observed_at from `decision.*`, itself
    // `now`). The result on screen was every source claiming it took legal
    // effect at the instant the reader pressed the button — a date that reads
    // as a freshness guarantee while carrying no information about the source.
    //
    // `verified_at` rather than `retrieved_at` for "observed": the only
    // freshness policy the schema can express is MAX_AGE_SINCE_VERIFIED_AT,
    // so this is the date that explains the freshness badge rendered beside
    // it. Narrower than it sounds — `freshness_policy` is optional for packs
    // signed under the older schema, and a source without one is reported
    // UNKNOWN; there the badge has no rule to explain, and `verified_at` is
    // simply the better of two dates rather than the one the policy names.
    effectiveAtIso: source.legal_period_from,
    observedAtIso: source.verified_at,
    freshness: source.freshness.status,
  };
}

function decisiveSource(
  source: VisaOracleSourceRecord | undefined,
  decisionEffectiveAt: string,
  decisionObservedAt: string,
): boolean {
  if (!source) return false;
  const effectiveAt = Date.parse(decisionEffectiveAt);
  const observedAt = Date.parse(decisionObservedAt);
  const legalFrom = Date.parse(source.legal_period_from);
  const legalTo = source.legal_period_to
    ? Date.parse(source.legal_period_to)
    : null;
  const recordedFrom = Date.parse(source.recorded_period_from);
  const retrievedAt = Date.parse(source.retrieved_at);
  const verifiedAt = Date.parse(source.verified_at);
  const applicabilityEffectiveAt = Date.parse(
    source.applicability.effective_at,
  );
  const applicabilityObservedAt = Date.parse(source.applicability.observed_at);
  const freshnessEvaluatedAt = Date.parse(source.freshness.evaluated_at);
  const freshnessVerifiedAt = Date.parse(source.freshness.verified_at);
  return (
    source.is_primary_authority &&
    source.status === "VERIFIED" &&
    source.applicability.status === "APPLICABLE" &&
    source.freshness.status === "CURRENT" &&
    trustedPrimarySourceUrl(source.canonical_url) !== null &&
    legalFrom <= effectiveAt &&
    (legalTo === null || effectiveAt < legalTo) &&
    recordedFrom <= observedAt &&
    retrievedAt <= verifiedAt &&
    verifiedAt <= observedAt &&
    applicabilityObservedAt <= observedAt &&
    freshnessEvaluatedAt <= observedAt &&
    freshnessVerifiedAt <= observedAt &&
    applicabilityEffectiveAt === effectiveAt &&
    applicabilityObservedAt === observedAt &&
    freshnessEvaluatedAt === observedAt &&
    freshnessVerifiedAt === verifiedAt
  );
}

function reviewHoldSource(source: VisaOracleSourceRecord | undefined): boolean {
  return (
    source !== undefined &&
    source.is_primary_authority &&
    trustedPrimarySourceUrl(source.canonical_url) !== null
  );
}

function operationalStatus(
  status: "AVAILABLE" | "UNAVAILABLE" | "UNKNOWN",
): OperationalAvailabilityStatus {
  if (status === "AVAILABLE") return "AVAILABLE";
  if (status === "UNAVAILABLE") return "TEMPORARILY_UNAVAILABLE";
  return "UNKNOWN";
}

function serviceStatus(
  status: "AVAILABLE" | "UNAVAILABLE" | "UNKNOWN",
): ServiceAvailabilityStatus {
  if (status === "AVAILABLE") return "AVAILABLE";
  if (status === "UNAVAILABLE") return "NOT_OFFERED";
  return "UNKNOWN";
}

function timeline(candidate: VisaOracleCandidateDisplay): OutcomeTimeline {
  const value = candidate.processing_timeline;
  if (
    value.status === "AVAILABLE" &&
    value.anchor_date &&
    value.estimated_completion_from &&
    value.estimated_completion_to
  ) {
    return {
      status: "AVAILABLE",
      basisDateIso: value.anchor_date,
      earliestDateIso: value.estimated_completion_from,
      latestDateIso: value.estimated_completion_to,
      ...(typeof value.working_days_min === "number" &&
      typeof value.working_days_max === "number"
        ? {
            workingDaysMin: value.working_days_min,
            workingDaysMax: value.working_days_max,
          }
        : {}),
    };
  }
  return { status: "UNAVAILABLE" };
}

function documents(candidate: VisaOracleCandidateDisplay): OutcomeDocument[] {
  if (candidate.documentation.status !== "AVAILABLE") return [];
  const result: OutcomeDocument[] = [];
  const seen = new Set<string>();
  for (const [kind, items] of [
    ["requirement", candidate.documentation.requirements],
    ["checklist", candidate.documentation.checklist],
  ] as const) {
    for (const [index, label] of items.entries()) {
      const dedupe = `${label.en}\u0000${label.id}`;
      if (seen.has(dedupe)) continue;
      seen.add(dedupe);
      result.push({
        id: `${candidate.product_version_id}:${kind}:${index}`,
        label,
        status: "REQUIRED",
        sourceIds: [],
      });
    }
  }
  return result;
}

// 730 = E28A, sold as a 2-year permit only (owner ruling 2026-10-15). It gets no
// per-extension sentence (STAY_PERMIT_RENEWAL_COPY is keyed by 365:5 and 60:2 only), but
// a plan beyond 730 days gets the longer-stay renewal line, true because the
// E28A page states the permit is extendable.

export const STAY_PERMIT_RENEWAL_COPY: Readonly<Record<string, LocalizedText>> =
  {
    "365:5": text(
      translate("en", "outcome.stay_permit_renewal.365_5"),
      translate("id", "outcome.stay_permit_renewal.365_5"),
    ),
    // C1 (and the other 60-day visit visas): 60 days, extendable 2 x 60,
    // 180 in total (owner-confirmed 2026-10-18; pack extension_policy 2:60).
    "60:2": text(
      translate("en", "outcome.stay_permit_renewal.60_2"),
      translate("id", "outcome.stay_permit_renewal.60_2"),
    ),
  };

// D1/D2 (multiple entry): each entry is a 60-day stay, extendable 2 x 60
// (owner ruling 2026-10-19). Per-entry wording; never the single-entry
// "180 days in total" line.
export const STAY_PERMIT_PER_ENTRY_RENEWAL_COPY: LocalizedText = text(
  translate("en", "outcome.stay_permit_renewal.per_entry_60_2"),
  translate("id", "outcome.stay_permit_renewal.per_entry_60_2"),
);

export const STAY_PERMIT_LONGER_STAY_COPY = {
  verified: text(
    translate("en", "outcome.stay_permit_longer_stay.verified"),
    translate("id", "outcome.stay_permit_longer_stay.verified"),
  ),
  unknown: text(
    translate("en", "outcome.stay_permit_longer_stay.unknown"),
    translate("id", "outcome.stay_permit_longer_stay.unknown"),
  ),
} as const satisfies Readonly<Record<"verified" | "unknown", LocalizedText>>;

const SINGLE_ENTRY_60_2_PRODUCTS: ReadonlySet<string> = new Set([
  "C1",
  "C2",
  "C6",
]);

const MULTI_ENTRY_60_2_PRODUCTS: ReadonlySet<string> = new Set(["D1", "D2"]);

function renewalCopyFor(
  extension:
    | NonNullable<VisaOracleCandidateDisplay["stay_policy"]>["extension"]
    | undefined,
): LocalizedText | undefined {
  if (
    !extension ||
    extension.status !== "VERIFIED" ||
    extension.allowed !== true ||
    typeof extension.days_per_extension !== "number" ||
    typeof extension.maximum_extensions !== "number"
  ) {
    return undefined;
  }
  return STAY_PERMIT_RENEWAL_COPY[
    `${extension.days_per_extension}:${extension.maximum_extensions}`
  ];
}

/** The D12 entry and extension are legal conditions even when pricing is pending. */
function d12ExtensionNote(
  candidate: VisaOracleCandidateDisplay,
  sourceIds: readonly string[],
): { notes?: readonly OutcomeReason[] } {
  if (!documentedD12Terms(candidate)) return {};
  return {
    notes: [
      {
        code: "D12_VISIT_EXTENSION",
        message: text(
          translate("en", "outcome.stay_permit_renewal.d12"),
          translate("id", "outcome.stay_permit_renewal.d12"),
        ),
        sourceIds,
      },
    ],
  };
}

/**
 * Known engine `StayPolicyKind` values (`backend/services/visa_engine/enums.py`).
 */
const STAY_POLICY_KINDS: ReadonlySet<string> = new Set([
  "FIXED_DAYS",
  "NOT_APPLICABLE",
  "VARIABLE_BY_GRANT",
]);

function stayPolicyBreaksInvariant(
  stay:
    NonNullable<VisaOracleCandidateDisplay["stay_policy"]>["stay"] | undefined,
): boolean {
  if (!stay) return false;
  if (!STAY_POLICY_KINDS.has(stay.kind)) return true;
  if (stay.kind === "FIXED_DAYS" && stay.maximum_days === null) return true;
  if (
    stay.kind === "NOT_APPLICABLE" &&
    (stay.minimum_days != null || stay.maximum_days != null)
  ) {
    return true;
  }
  if (
    stay.minimum_days != null &&
    stay.maximum_days != null &&
    stay.minimum_days > stay.maximum_days
  ) {
    return true;
  }
  return false;
}

/**
 * Spread into the candidate: priced duration-option candidates use their
 * selected option; priced fixed-days candidates without duration_options use
 * `stay_policy` when it is FIXED_DAYS with minimum == maximum (any value:
 * 30/60-day visit visas render as well as the 365/730/1825-day permits).
 */
function duration(
  candidate: VisaOracleCandidateDisplay,
  response: VisaOracleEvaluateResponse,
  facts?: OracleFacts,
): { duration: OutcomeDuration } | Record<string, never> {
  if (stayPolicyBreaksInvariant(candidate.stay_policy?.stay)) return {};
  if (candidate.selected_duration_days != null) {
    // No matching quote, no label: a permit length is only shown beside its own price.
    if (price(candidate, response).status !== "AVAILABLE") return {};
    return {
      duration: {
        selectedDays: candidate.selected_duration_days,
        options: (candidate.duration_options ?? []).map((option) => ({
          days: option.days,
          amountIdr:
            optionPriced(option) &&
            option.amount_idr != null &&
            Number.isSafeInteger(option.amount_idr) &&
            option.amount_idr >= 0
              ? option.amount_idr
              : null,
          selected: option.selected,
        })),
        extensionRequired: candidate.extension_required === true,
      },
    };
  }
  if ((candidate.duration_options?.length ?? 0) > 0) return {};
  // No matching quote, no label: a permit length is only shown beside its own price.
  if (price(candidate, response).status !== "AVAILABLE") return {};
  const stay = candidate.stay_policy?.stay;
  if (
    !stay ||
    stay.kind !== "FIXED_DAYS" ||
    typeof stay.minimum_days !== "number" ||
    typeof stay.maximum_days !== "number" ||
    stay.minimum_days !== stay.maximum_days
  ) {
    return {};
  }

  const extension = candidate.stay_policy?.extension;
  // The "2 x 60 days, 180 in total" line is true only for the single-entry
  // visit visas. D1/D2 are multiple-entry: 60 days per entry, extendable
  // 2 x 60 per entry (owner ruling 2026-10-19), so they get the per-entry
  // wording instead. Any other product with a 60:2 policy gets no sentence.
  // The display payload carries no entry_policy, hence the explicit code sets.
  const isSixtyByTwo =
    extension?.days_per_extension === 60 && extension.maximum_extensions === 2;
  const renewal = !isSixtyByTwo
    ? renewalCopyFor(extension)
    : SINGLE_ENTRY_60_2_PRODUCTS.has(candidate.product_code)
      ? renewalCopyFor(extension)
      : MULTI_ENTRY_60_2_PRODUCTS.has(candidate.product_code) &&
          extension?.status === "VERIFIED" &&
          extension.allowed === true
        ? STAY_PERMIT_PER_ENTRY_RENEWAL_COPY
        : undefined;
  const mappedStay = facts ? mapStayDays(facts) : null;
  const requestedStayDays =
    mappedStay?.status === "KNOWN" ? mappedStay.value : null;
  let longerStay: LocalizedText | undefined;
  if (requestedStayDays !== null && requestedStayDays > stay.maximum_days) {
    if (
      extension?.status === "VERIFIED" &&
      extension.allowed === true &&
      typeof extension.maximum_extensions === "number" &&
      Number.isFinite(extension.maximum_extensions) &&
      typeof extension.days_per_extension === "number" &&
      Number.isFinite(extension.days_per_extension)
    ) {
      const coverage =
        stay.maximum_days +
        extension.maximum_extensions * extension.days_per_extension;
      if (requestedStayDays > coverage) {
        longerStay = STAY_PERMIT_LONGER_STAY_COPY.unknown;
      } else if (candidate.product_code !== "D12") {
        // D12's own note explains Immigration approval, even without a quote.
        longerStay = STAY_PERMIT_LONGER_STAY_COPY.verified;
      }
    } else if (extension?.status == null || extension.status === "UNKNOWN") {
      longerStay = STAY_PERMIT_LONGER_STAY_COPY.unknown;
    }
  }

  return {
    duration: {
      selectedDays: stay.maximum_days,
      options: [],
      extensionRequired: false,
      ...(renewal ? { renewal } : {}),
      ...(longerStay ? { longerStay } : {}),
    },
  };
}

type DurationOption = NonNullable<
  VisaOracleCandidateDisplay["duration_options"]
>[number];

function pricingKeyPresent(key: DurationOption["pricing_key"]) {
  return (
    typeof key?.category === "string" &&
    key.category.trim() !== "" &&
    typeof key.item_key === "string" &&
    key.item_key.trim() !== ""
  );
}

// Each option has its own PricingTool resolution. Only the selected option
// has a corresponding decision quote. A numeric field on its own is not
// evidence of an available price.
function optionPriced(option: DurationOption) {
  return (
    option.status === "AVAILABLE" &&
    option.reason_code === "PRICE_AVAILABLE" &&
    pricingKeyPresent(option.pricing_key)
  );
}

/**
 * The quote that prices this candidate. Without a duration block it is the
 * product's quote. With one, it must be the quote of the SELECTED option:
 * same pricing key and, when the option carries an amount, the same amount.
 * `null` when none matches, so the page never shows a duration beside the
 * price of another one.
 */
function quoteFor(
  candidate: VisaOracleCandidateDisplay,
  response: VisaOracleEvaluateResponse,
) {
  if (!validDurationBlock(candidate)) return null;
  const pricing = candidate.pricing;
  const quotes = response.decision.quotes.filter(
    (item) =>
      item.product_version_id === candidate.product_version_id &&
      item.product_code === candidate.product_code &&
      item.currency === "IDR" &&
      item.reason_code === "PRICE_AVAILABLE" &&
      item.reason_code === pricing.reason_code &&
      !!item.catalog_sha256 &&
      item.catalog_sha256 === pricing.catalog_sha256 &&
      !!item.row_sha256 &&
      item.row_sha256 === pricing.row_sha256 &&
      pricingKeyPresent(item.pricing_key) &&
      Number.isSafeInteger(item.amount) &&
      item.amount !== null &&
      item.amount >= 0,
  );
  if (
    candidate.product_code === "D12" &&
    (!documentedD12Terms(candidate) ||
      candidate.selected_duration_days != null ||
      candidate.duration_options?.length ||
      candidate.extension_required ||
      // Check duplicates before a different catalog row can hide them.
      response.decision.quotes.filter(
        (item) => item.product_version_id === candidate.product_version_id,
      ).length !== 1 ||
      quotes.length !== 1 ||
      !annualD12(quotes[0], response.decision.evaluated_at))
  )
    return null;
  const options = candidate.duration_options ?? [];
  if (candidate.selected_duration_days == null)
    return options.length || candidate.extension_required
      ? null
      : (quotes[0] ?? null);
  const chosen = options.filter((option) => option.selected);
  const selected = chosen[0];
  if (
    chosen.length !== 1 ||
    !optionPriced(selected) ||
    selected.days !== candidate.selected_duration_days
  )
    return null;
  return (
    quotes.find(
      (item) =>
        item.pricing_key.category === selected.pricing_key.category &&
        item.pricing_key.item_key === selected.pricing_key.item_key &&
        (selected.amount_idr == null || item.amount === selected.amount_idr),
    ) ?? null
  );
}

// CONTACT_REQUIRED covers three backend reason codes (pricing_adapter.py:
// PRICING_KEY_NOT_CONFIGURED, PRICING_ROW_MISSING, PRICING_ROW_NOT_EXACT_AMOUNT)
// and only the first means a product was left without a price on purpose, so
// the sentence says no more than "price on consultation". UNAVAILABLE is a
// price that could not be loaded. Neither invents a figure, and neither
// promises an advisor: the advisor is something the reader CAN ask.
const PRICE_ON_CONSULTATION = text(
  "Price on consultation. You can ask a Bali Zero advisor.",
  "Harga melalui konsultasi. Anda dapat bertanya kepada konsultan Bali Zero.",
);
const PRICE_COULD_NOT_BE_LOADED = text(
  "The price for this path could not be loaded. You can ask a Bali Zero advisor.",
  "Harga untuk jalur ini tidak dapat dimuat. Anda dapat bertanya kepada konsultan Bali Zero.",
);

function price(
  candidate: VisaOracleCandidateDisplay,
  response: VisaOracleEvaluateResponse,
): OutcomePrice {
  if (candidate.product_code === "D12" && !documentedD12Terms(candidate)) {
    return {
      status: "UNAVAILABLE",
      message: text(
        "We can’t verify the D12 stay or its extension. Check the terms with Immigration before asking for a quote.",
        "Kami belum dapat memastikan masa tinggal D12 atau perpanjangannya. Periksa ketentuannya dengan Imigrasi sebelum meminta penawaran.",
      ),
    };
  }
  const quote = quoteFor(candidate, response);
  if (
    candidate.pricing.status === "AVAILABLE" &&
    quote?.status === "AVAILABLE" &&
    quote.amount !== null
  ) {
    return {
      status: "AVAILABLE",
      currency: "IDR",
      amount: quote.amount,
      allInclusive: true,
      quotedAtIso: quote.quoted_at,
      ...(quote.valid_until ? { validUntilIso: quote.valid_until } : {}),
    };
  }
  if (
    candidate.product_code === "D12" &&
    candidate.pricing.status === "AVAILABLE"
  ) {
    return {
      status: "UNAVAILABLE",
      message: text(
        "Ask for a quote for the visa application. Check extension fees separately.",
        "Minta penawaran untuk pengajuan visa. Periksa biaya perpanjangan secara terpisah.",
      ),
    };
  }
  if (candidate.pricing.status === "CONTACT_REQUIRED") {
    return { status: "CONTACT_REQUIRED", message: PRICE_ON_CONSULTATION };
  }
  return { status: "UNAVAILABLE", message: PRICE_COULD_NOT_BE_LOADED };
}

/**
 * The one question that collects `path`, plus whether this interview has
 * already asked it.
 *
 * Two-layer lookup, strictly additive (2026-09-06). Layer 1 is the
 * pre-existing rule verbatim: exactly one question IN THIS INTERVIEW'S
 * HISTORY collects the fact → reopen it (`followUp: false`); more than one
 * → ambiguous, fall back to the human handoff. Layer 2 only runs when
 * history holds NONE of them: if the whole registry has exactly one
 * question for the fact, OR more than one but this interview's OWN
 * answers satisfy exactly one of their branch prerequisites, the interview
 * can simply ASK the unambiguous one (`followUp: true`) instead of
 * rendering a row the user cannot act on. `family.sponsor_confirmed`
 * (`family_sponsor_confirmed` / `business_sponsor_confirmed`, D12-explorer
 * sibling, plus `retirement_penjamin_confirmed`, the E33F-only penjamin
 * sibling — PR-M, owner ruling 2026-09-27 — tree.ts) is the one fact path
 * this disambiguates today: the three questions' branch conditions
 * (`category` + `business_activity` for D12, `category === "retirement"`
 * for E33F) are mutually exclusive by construction, so
 * `followUpPrerequisitesMet` — the
 * same structural replay Layer 2 already trusts for the single-question
 * case — settles it without guessing. `immigration.current_status_code`,
 * `work.indonesia_source_compensation` and `investment.pt_pma_committed`
 * remain collected by two questions each and, absent `facts` proving one
 * branch over the other, still resolve to none: guessing which branch's
 * question to splice in would be exactly the kind of inference this
 * adapter is forbidden to make. Zero or more-than-one candidate meeting
 * prerequisites is the same "genuinely ambiguous" case as before —
 * fall back to the handoff row.
 *
 * The prerequisite conjunct is the narrowing the adversarial review of
 * 2026-09-06 (finding 1) imposed: a question whose branch condition the
 * applicant's own answers contradict is never appended, because asking it
 * would bypass the tree's ordering. Such a fact keeps the handoff row.
 * `facts` absent is treated as prerequisites unmet — fail-closed, so a
 * caller that forgets to pass the interview state gets the pre-existing
 * behaviour rather than an unguarded push.
 */
function questionForFact(
  path: string,
  editableQuestionIds: readonly string[] = [],
  facts?: OracleFacts,
): { questionId: string; followUp: boolean } | undefined {
  // This route deliberately sends NOT_ASKED, even after a sponsor answer.
  if (path === "family.sponsor_confirmed" && facts && isTransitionalStay(facts))
    return undefined;
  const collecting = Object.values(QUESTIONS).filter(
    (question) =>
      question.decisionMapping.kind !== "HUMAN_CONTEXT" &&
      question.decisionMapping.factPaths.includes(path),
  );
  const asked = collecting.filter((question) =>
    editableQuestionIds.includes(question.id),
  );
  if (asked.length === 1) {
    return { questionId: asked[0].id, followUp: false };
  }
  if (asked.length > 1) return undefined;
  if (collecting.length === 0) return undefined;
  if (!facts) return undefined;
  // THIS interview's own walk first. `followUpPrerequisitesMet` is
  // deliberately generous — it replays the walk once per category, so a
  // question is "eligible" if ANY category could reach it. That is the
  // right test for a fact no branch of the current walk collects, but it
  // makes D12's two sponsor questions BOTH eligible for the business
  // explorer (measured 2026-09-17: family=true, business=true), and two
  // candidates fall back to the handoff row — the applicant is sent to a
  // consultant instead of being asked the question their own branch
  // already asks. When the applicant's own answers reach exactly one of
  // the candidates, there is nothing to guess: that walk IS the tree's
  // ordering, not an inference about which branch they belong to.
  const onThisWalk = walkQuestionIds(facts);
  const reached = collecting.filter((question) =>
    onThisWalk.includes(question.id),
  );
  if (reached.length === 1) {
    return { questionId: reached[0].id, followUp: true };
  }
  if (reached.length > 1) return undefined;
  const eligible = collecting.filter((question) =>
    followUpPrerequisitesMet(question.id, facts),
  );
  return eligible.length === 1
    ? { questionId: eligible[0].id, followUp: true }
    : undefined;
}

// Answering these with “unsure” leads to a document check. Both the
// projection and the view must agree that it is not an edit operation.
export function evidenceHint(
  questionId: string | undefined | null,
  facts: OracleFacts,
): I18nKey | undefined {
  if (!questionId || facts[questionId] !== "unsure") return;
  if (questionId === "remote_foreign_employment_agreement_confirmed")
    return "outcome.check_foreign_agreement";
  if (questionId === "family_sponsor_golden_visa_confirmed")
    return "outcome.check_golden_permit";
}

// Reopen a known, unanswered prerequisite only if the visitor actually
// passed it. Never append a guessed branch or invent an engine fact.
function nextClarification(
  inputs: readonly [OutcomeMissingInput, ...OutcomeMissingInput[]],
  { facts = {}, editableQuestionIds: asked = [] }: BuildEngineOutcomeOptions,
) {
  const missing = (code: string) => inputs.find((input) => input.code === code);
  const reopen = (
    id: string,
    input?: OutcomeMissingInput,
    value = "unsure",
  ) => {
    if (!input || !asked.includes(id) || facts[id] !== value) return;
    const key = questionPromptI18nKey(QUESTIONS[id], facts) as I18nKey;
    return {
      code: input.code,
      sourceIds: input.sourceIds,
      questionId: id,
      message: text(translate("en", key), translate("id", key)),
    };
  };
  const income = missing("secondhome.passive_monthly_income_usd");
  const basis =
    facts.category === "second_home"
      ? reopen(
          "secondhome_basis",
          inputs.find((i) =>
            [
              "secondhome.bank_deposit_at_state_bank",
              "secondhome.bank_deposit_in_own_name",
              "secondhome.bank_deposit_usd",
              "secondhome.qualifying_property_value_usd",
            ].includes(i.code),
          ),
        )
      : facts.category === "retirement"
        ? facts.retirement_basis === "undecided"
          ? reopen("retirement_undecided_basis", income, "still_unsure")
          : reopen("retirement_basis", income)
        : undefined;
  const preferred: OutcomeMissingInput =
    reopen("in_indonesia", missing("immigration.overstay_days")) ??
    reopen("birth_date", missing("person.birth_date")) ??
    basis ??
    inputs.find((i) => i.questionId && !i.followUp) ??
    inputs.find((i) => i.followUp) ??
    inputs[0];
  const id = preferred.questionId;
  if (!id) return preferred;
  // Editing rewinds the walk. When several requested answers are still
  // unknown, return to the first one the visitor can actually edit.
  // Never move a sponsor question ahead of the birth date it depends on.
  let next: OutcomeMissingInput = preferred;
  const position = asked.indexOf(id);
  const editableUnknown = (questionId: string) =>
    (facts[questionId] === "unsure" ||
      (questionId === "retirement_undecided_basis" &&
        facts[questionId] === "still_unsure")) &&
    !evidenceHint(questionId, facts);
  if (!preferred.followUp && editableUnknown(id) && position > 0) {
    for (const earlier of asked.slice(0, position)) {
      if (!editableUnknown(earlier)) continue;
      const match = inputs.find(
        (i) =>
          i.questionId === earlier &&
          !i.followUp &&
          !(id === "birth_date" && i.code === "family.sponsor_confirmed"),
      );
      if (match) {
        next = match;
        break;
      }
    }
  }
  if (!next.questionId) return next;
  const why = QUESTIONS[next.questionId].whyWeAsk?.i18nKey as
    I18nKey | undefined;
  if (!why) return next;
  return { ...next, why: text(translate("en", why), translate("id", why)) };
}

function nonEmpty<T>(values: T[]): [T, ...T[]] {
  if (values.length === 0) {
    throw new VisaOracleResponseError("RESPONSE_INVARIANT");
  }
  return values as unknown as [T, ...T[]];
}

// Filing requirements shown alongside a candidate on packs that still return it.
// Only these public conditions belong in a shared summary. Other notices may
// contain private disclosures (for example, health or immigration history).
const sponsorConditions = new Map<
  string,
  {
    code: string;
    pending: (facts?: OracleFacts) => boolean;
  }
>([
  [
    "E33F",
    {
      code: "E33F_PENJAMIN_NOTE",
      pending: (facts) =>
        facts?.retirement_penjamin_confirmed === "no" ||
        facts?.retirement_penjamin_confirmed === "unsure",
    },
  ],
  [
    "E31A",
    {
      code: "E31A_FAMILY_SPONSOR_NOT_CONFIRMED",
      pending: (facts) =>
        facts?.family_spouse_application_support_confirmed !== "yes",
    },
  ],
  [
    "E28A",
    {
      code: "E28A_SPONSORING_COMPANY_NOT_CONFIRMED",
      pending: (facts) =>
        facts?.investment_sponsoring_company_confirmed !== "yes" ||
        facts?.sponsor_category === "NONE",
    },
  ],
]);

export const SHAREABLE_SPONSOR_CODES: ReadonlySet<string> = new Set([
  ...[...sponsorConditions.values()].map((condition) => condition.code),
  "E31A_SPOUSE_APPLICATION_SUPPORT_DECLINED",
  "E28A_SPONSORING_COMPANY_DECLINED",
]);

export interface BuildEngineOutcomeOptions {
  assumptions?: readonly InterviewAssumption[];
  facts?: OracleFacts;
  interviewBranchesRemaining?: number;
  /** Question nodes in the current, pruning-aware interview history. */
  editableQuestionIds?: readonly string[];
}

/**
 * Translate one already-validated authoritative response. Candidate order and
 * membership are copied verbatim; this adapter contains no ranking or rules.
 */
function buildValidatedOutcome(
  response: VisaOracleEvaluateResponse,
  options: BuildEngineOutcomeOptions = {},
): OutcomeViewModel {
  const sourcesById = new Map(
    response.sources.map((source) => [source.source_record_id, source]),
  );
  const sources = response.sources
    .map((source) =>
      outcomeSource(
        source,
        response.decision.candidates
          .filter((c) => c.source_refs.includes(source.source_record_id))
          .map((c) => c.product_code),
      ),
    )
    .filter((source): source is OutcomeSource => source !== null);
  const trustedIds = new Set(sources.map((source) => source.id));

  const requireDecisiveRefs = (sourceIds: readonly string[]) => {
    if (
      sourceIds.length === 0 ||
      sourceIds.some(
        (id) =>
          !decisiveSource(
            sourcesById.get(id),
            response.decision.effective_at,
            response.decision.observed_at,
          ),
      )
    ) {
      throw new VisaOracleResponseError("RESPONSE_INVARIANT");
    }
  };
  const requireReviewHoldRefs = (sourceIds: readonly string[]) => {
    if (sourceIds.some((id) => !reviewHoldSource(sourcesById.get(id)))) {
      throw new VisaOracleResponseError("RESPONSE_INVARIANT");
    }
  };

  const assessment = {
    ...(response.decision.public_id &&
    PUBLIC_ID.test(response.decision.public_id)
      ? { publicId: response.decision.public_id }
      : {}),
    effectiveAtIso: response.decision.effective_at,
    observedAtIso: response.decision.observed_at,
    evaluatedAtIso: response.decision.evaluated_at,
    ...(response.decision.state === "SUPPORTED_CANDIDATES"
      ? { displayUntilMs: evaluationDeadline(response) }
      : {}),
    ...(response.decision.rule_pack
      ? {
          ruleset: {
            id: response.decision.rule_pack.rule_pack_id,
            version: response.decision.rule_pack.version,
            sequence: response.decision.rule_pack.sequence,
            digest: response.decision.rule_pack.payload_sha256,
          },
        }
      : {}),
  };
  // `notices[]` has no state constraint on the backend (PLAN
  // VISA-ORACLE-DW-20260919 §1.6) — it can be non-empty on any of the four
  // identity-required states, so it is built once here and shared via
  // `...base` rather than duplicated per discriminated branch below.
  //
  // S5 (GATE-A2-REPORT-6849 LOW-2): `ReasonList` keys each item on
  // `reason.code` (`OutcomeSheet.tsx`), so two conditions sharing a code
  // would collide as React keys. No producer emits a repeated code today
  // (`_build_notices` returns at most one; the ten `_CONDITION` codes are
  // flag→code one-to-one), but the adapter — not the renderer — is the
  // right layer to make that a guarantee rather than an assumption:
  // de-duplicate by code, first occurrence wins.
  const seenConditionCodes = new Set<string>();
  const conditions = response.decision.notices
    .filter((item) => {
      if (seenConditionCodes.has(item.code)) return false;
      seenConditionCodes.add(item.code);
      return true;
    })
    .map((item) => {
      requireReviewHoldRefs(item.source_refs);
      return condition(item.code, item.source_refs, trustedIds, options.facts);
    });

  const hasE33E = response.display.candidates.some(
    (candidate) => candidate.product_code === "E33E",
  );
  if (response.decision.state === "SUPPORTED_CANDIDATES") {
    for (const candidate of response.display.candidates) {
      const note = sponsorConditions.get(candidate.product_code);
      if (note?.pending(options.facts) && !seenConditionCodes.has(note.code)) {
        seenConditionCodes.add(note.code);
        conditions.push({
          code: note.code,
          message: SUPPORT_REASON_COPY[note.code],
          sourceIds: [],
        });
      }
    }
  }

  const base = {
    provenance: "ENGINE" as const,
    assessment,
    assumptions: options.assumptions ?? [],
    sources,
    conditions,
  };

  switch (response.decision.state) {
    case "SUPPORTED_CANDIDATES": {
      const depositNote =
        !hasE33E && options.facts
          ? e33fE33eDepositNote(options.facts)
          : undefined;
      const requested = mapStayDays(options.facts ?? {});
      const candidates = response.display.candidates.map((projected, index) => {
        const decisionCandidate = response.decision.candidates[index];
        requireDecisiveRefs(decisionCandidate.source_refs);
        const operational = projected.availability.operational_availability;
        const service = projected.availability.bali_zero_service_availability;
        if (operational.status !== "UNKNOWN") {
          requireDecisiveRefs(operational.source_refs);
        }
        if (service.status !== "UNKNOWN") {
          requireDecisiveRefs(service.source_refs);
        }
        const decisionReasons = decisionCandidate.reason_codes.map((code) =>
          reason(code, decisionCandidate.source_refs, trustedIds),
        );
        return {
          id: projected.product_version_id,
          code: projected.product_code,
          rank: projected.rank,
          name: projected.name,
          ...investmentVisit(
            projected,
            requested.status === "KNOWN" &&
              options.facts?.trip_scope === "single" &&
              options.facts.entry_pattern === "SINGLE"
              ? requested.value
              : null,
            projected.product_code === "D12" &&
              projected.pricing.status === "AVAILABLE"
              ? quoteFor(projected, response)
              : null,
          ),
          legal: {
            status: "SUPPORTED" as const,
            reasons: decisionReasons,
          },
          operational: {
            status: operationalStatus(operational.status),
            reasons: [
              reason(
                operational.reason_code,
                operational.source_refs,
                trustedIds,
              ),
            ],
          },
          service: {
            status: serviceStatus(service.status),
            reasons: [
              reason(service.reason_code, service.source_refs, trustedIds),
            ],
          },
          decisionReasons,
          ...(projected.product_code === "E33F" && depositNote
            ? {
                notes: [
                  {
                    code: E33F_E33E_DEPOSIT_NOTE_CODE,
                    message: depositNote,
                    sourceIds: [],
                  },
                ],
              }
            : {}),
          timeline: timeline(projected),
          price: price(projected, response),
          ...familyPermitNote(projected.product_code),
          ...d12ExtensionNote(projected, decisionCandidate.source_refs),
          ...duration(projected, response, options.facts),
          ...initialStay(
            projected,
            requested.status === "KNOWN" ? requested.value : null,
          ),
          documents: documents(projected),
          prohibitedActivities: prohibitedActivitiesFor(
            projected.product_code,
            projected.prohibited_activities,
          ),
        } satisfies OutcomeCandidate;
      });
      if (candidates.length === 0) {
        throw new VisaOracleResponseError("RESPONSE_INVARIANT");
      }
      const familyCheck =
        options.facts && separateVisit(response, options.facts)
          ? familyAgeCheck(response, options.facts)
          : null;
      return {
        ...base,
        state: "SUPPORTED_CANDIDATES",
        ...(familyCheck ? { familyCheck } : {}),
        nextSteps: nextStepsFor("SUPPORTED_CANDIDATES", {
          productCodes: candidates.map((candidate) => candidate.code),
        }),
        pathsRemaining: candidates.length,
        candidates: nonEmpty(candidates),
      };
    }
    case "NEEDS_INPUT": {
      const missingInputs = nonEmpty<OutcomeMissingInput>(
        response.decision.missing_facts.map((path) => {
          const match = questionForFact(
            path,
            options.editableQuestionIds,
            options.facts,
          );
          const question = match ? QUESTIONS[match.questionId] : undefined;
          const promptKey = question
            ? (questionPromptI18nKey(question, options.facts ?? {}) as I18nKey)
            : undefined;
          return {
            code: path,
            message: promptKey
              ? text(translate("en", promptKey), translate("id", promptKey))
              : text(
                  "Bali Zero can help clarify an additional detail needed for this assessment.",
                  "Bali Zero dapat membantu memperjelas detail tambahan yang diperlukan untuk penilaian ini.",
                ),
            sourceIds: [],
            ...(match ? { questionId: match.questionId } : {}),
            ...(match?.followUp ? { followUp: true as const } : {}),
          };
        }),
      );
      return {
        ...base,
        state: "NEEDS_INPUT",
        nextSteps: nextStepsFor("NEEDS_INPUT"),
        candidates: [],
        pathsRemaining: Math.max(1, options.interviewBranchesRemaining ?? 1),
        missingInputs,
        nextInput: nextClarification(missingInputs, options),
      };
    }
    case "HUMAN_REVIEW_REQUIRED":
      return {
        ...base,
        state: "HUMAN_REVIEW_REQUIRED",
        nextSteps: nextStepsFor("HUMAN_REVIEW_REQUIRED", {
          studioOnly:
            response.decision.review_reasons.length > 0 &&
            response.decision.review_reasons.every(
              (item) => item.code === SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
            ),
        }),
        candidates: [],
        pathsRemaining: Math.max(1, options.interviewBranchesRemaining ?? 1),
        reviewReasons: response.decision.review_reasons.map((item) => {
          requireReviewHoldRefs(item.source_refs);
          return reviewReason(
            item.code,
            item.source_refs,
            trustedIds,
            options.facts,
          );
        }) as [OutcomeReason, ...OutcomeReason[]],
      };
    case "NO_SUPPORTED_PATH": {
      const alternatives = buildNoPathDoors(
        response.decision.no_path_reasons.map((item) => item.code),
        options.facts ?? {},
      );
      const stayReason = visitStayLimitReason(options.facts ?? {});
      const stayLead = stayReason ? [stayReason] : [];
      return {
        ...base,
        state: "NO_SUPPORTED_PATH",
        nextSteps: nextStepsFor("NO_SUPPORTED_PATH", {
          noDoors: alternatives.length === 0,
        }),
        candidates: [],
        pathsRemaining: 0,
        noPathReasons: [
          ...stayLead,
          ...deStackOverstayReasons(response.decision.no_path_reasons).map(
            (item) => {
              // A3'-M (M1): the narrow exemption. A listed code with a
              // non-empty ref still goes through the normal decisive-ref gate —
              // only the actually-sourceless shape skips it.
              const isSourcelessDeadEnd =
                SOURCELESS_NO_PATH_CODES.has(item.code) &&
                item.source_refs.length === 0;
              if (!isSourcelessDeadEnd) {
                requireDecisiveRefs(item.source_refs);
              }
              // The operational fallback names no excluding rule. A duration
              // outside this check cannot establish a purpose mismatch.
              const mapped = reason(
                item.code,
                item.source_refs,
                trustedIds,
                options.facts,
                stayReason &&
                  item.code ===
                    "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES"
                  ? text(
                      "We found no match for this combination of answers. You can ask Bali Zero to review your plans.",
                      "Kami tidak menemukan visa yang sesuai dengan kombinasi jawaban ini. Anda dapat meminta Bali Zero meninjau rencana Anda.",
                    )
                  : undefined,
              );
              if (item.code === "C12_GUARANTOR_REQUIRED") {
                const message = c12SupportReason(options.facts);
                if (message) return { ...mapped, message };
              }
              const collaborationMessage =
                item.code === "E33A_SPONSOR_NOT_GOVERNMENT"
                  ? e33bCollaborationNotCommittedReason(options.facts ?? {})
                  : undefined;
              return collaborationMessage
                ? { ...mapped, message: collaborationMessage }
                : mapped;
            },
          ),
        ] as [OutcomeReason, ...OutcomeReason[]],
        alternatives,
      };
    }
    case "TEMPORARILY_UNAVAILABLE":
      return {
        ...base,
        state: "TEMPORARILY_UNAVAILABLE",
        nextSteps: nextStepsFor("TEMPORARILY_UNAVAILABLE"),
        candidates: [],
        pathsRemaining: 0,
        outage: {
          code: response.decision.outage?.code ?? "ENGINE_UNAVAILABLE",
          message: text(
            "The decision service is temporarily unavailable. No visa path is shown.",
            "Layanan keputusan sementara tidak tersedia. Tidak ada jalur visa yang ditampilkan.",
          ),
          retryable: response.decision.outage?.retryable ?? false,
        },
      };
  }
}

/** Public rendering boundary: CURATED can never become visible authority. */
export function buildEngineOutcome(
  input: VisaOracleEvaluateResponse,
  options: BuildEngineOutcomeOptions = {},
): OutcomeViewModel {
  return buildValidatedOutcome(requireEngineResponse(input), options);
}

/**
 * Shadow-only semantic adapter. The evaluation client has already applied
 * the runtime response guard; this entrypoint accepts either response mode
 * solely for parity comparison and must never feed a render path.
 */
export function buildShadowComparisonOutcome(
  input: VisaOracleEvaluateResponse,
  options: BuildEngineOutcomeOptions = {},
): OutcomeViewModel {
  if (input.mode !== "ENGINE" && input.mode !== "CURATED") {
    throw new VisaOracleResponseError("MALFORMED_RESPONSE");
  }
  return buildValidatedOutcome(input, options);
}

/**
 * INTERNAL PIN-GATED PREVIEW — a deliberately separate rendering boundary
 * from `buildEngineOutcome`, which stays the public one ("CURATED can never
 * become visible authority").
 *
 * Callers MUST have proven server-side PIN possession first (the `vo_internal`
 * httpOnly cookie, set only by `/api/visa-oracle-unlock` after a timing-safe
 * comparison). It exists so the Bali Zero team can exercise the real engine
 * while `VISA_ENGINE_EVALUATE_MODE` is still SHADOW: the backend already
 * computes and returns the full decision in that mode (`evaluate_path.py`
 * fills `decision`/`sources`/`display` unconditionally and only varies the
 * `mode` string), so nothing here reaches past what the response already
 * carries — no backend change, and NO durable ENFORCE write, which keys off
 * the global `engine_mode`, never off this string.
 *
 * A CURATED response rendered through here is comparison-grade, NOT
 * authoritative: the caller is responsible for labelling it as an internal
 * preview in the UI. Never call this for anonymous public traffic.
 */
export function buildInternalPreviewOutcome(
  input: VisaOracleEvaluateResponse,
  options: BuildEngineOutcomeOptions = {},
): OutcomeViewModel {
  if (input.mode !== "ENGINE" && input.mode !== "CURATED") {
    throw new VisaOracleResponseError("MALFORMED_RESPONSE");
  }
  return buildValidatedOutcome(input, options);
}
