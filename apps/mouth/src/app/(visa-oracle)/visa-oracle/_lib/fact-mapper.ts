/**
 * Pure interview-to-engine adapter. The wire contract is imported from the
 * generated OpenAPI operation; this module owns only the explicit mapping from
 * language-neutral UI answer keys to that contract.
 */
import { canonicalCountryCodes } from "./countries";
import {
  transitionalPermitCheck,
  hasFamilySponsorPermitConflict,
  parseIsoDateUtc,
  QUESTIONS,
  STAY_PERMIT_CODES,
  type CategoryKey,
  isPreinvestmentBusinessVisit,
  type OracleFacts,
} from "./tree";
import type {
  VisaOracleApplicantFacts,
  VisaOracleDisclosedReviewFlag,
  VisaOracleEvaluateRequest,
  VisaOracleRequestCategory,
  VisaOracleUnknownReason,
} from "./visa-oracle-contract";

export const SCHEMA_VERSION: VisaOracleEvaluateRequest["schema_version"] =
  "1.0.0";

export type ApplicantFactsDataWire = VisaOracleApplicantFacts;
export type ApplicantFactsWire = VisaOracleEvaluateRequest;
export type DisclosedReviewFlagWire = VisaOracleDisclosedReviewFlag;
export type UnknownReasonWire = VisaOracleUnknownReason;

/** Retained as a small test/helper type; the actual envelope is OpenAPI-derived. */
export type FactValue<T> =
  | { status: "KNOWN"; value: T }
  | { status: "UNKNOWN"; reason: UnknownReasonWire };

type KnownValue<Path extends keyof ApplicantFactsDataWire> = Extract<
  ApplicantFactsDataWire[Path],
  { status: "KNOWN" }
>["value"];

type Purpose = KnownValue<"intent.purposes">[number];
type Violation = KnownValue<"immigration.violation_history">[number];
type EntryPattern = KnownValue<"intent.entry_pattern">;
type ApplicationChannel = KnownValue<"process.application_channel">;
type MaritalStatus = KnownValue<"person.marital_status">;
type ProposedRole = KnownValue<"investment.proposed_role">;
type FamilyRelation = KnownValue<"family.relation_to_sponsor">;
type StudyLevel = KnownValue<"study.level">;
type SponsorTypeValue = KnownValue<"sponsor.type">;

const NOT_ASKED: UnknownReasonWire = "NOT_ASKED";
const UNVERIFIED: UnknownReasonWire = "UNVERIFIED";
const NOT_PROVIDED: UnknownReasonWire = "NOT_PROVIDED";
const NOT_APPLICABLE: UnknownReasonWire = "NOT_APPLICABLE";
const CONFLICTING: UnknownReasonWire = "CONFLICTING";

function known<T>(value: T): { status: "KNOWN"; value: T } {
  return { status: "KNOWN", value };
}

function unknownFact(reason: UnknownReasonWire): {
  status: "UNKNOWN";
  reason: UnknownReasonWire;
} {
  return { status: "UNKNOWN", reason };
}

function booleanFact(value: string | undefined): FactValue<boolean> {
  if (value === "yes") return known(true);
  if (value === "no") return known(false);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  return value === undefined
    ? unknownFact(NOT_ASKED)
    : unknownFact(NOT_PROVIDED);
}

function dateFact(value: string | undefined): FactValue<string> {
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  return parseIsoDateUtc(value) === null
    ? unknownFact(NOT_PROVIDED)
    : known(value);
}

function integerFact(
  value: string | undefined,
  minimum: number,
  maximum: number,
): FactValue<number> {
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  if (!/^(0|[1-9]\d*)$/.test(value)) return unknownFact(NOT_PROVIDED);
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed >= minimum && parsed <= maximum
    ? known(parsed)
    : unknownFact(NOT_PROVIDED);
}

function enumFact<T extends string>(
  value: string | undefined,
  accepted: readonly T[],
): FactValue<T> {
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  return (accepted as readonly string[]).includes(value)
    ? known(value as T)
    : unknownFact(NOT_PROVIDED);
}

/**
 * A SINGLE country code — the wire type `KnownCountryCode`, whose `value` is a
 * bare string, not a one-element array.
 *
 * Kept separate from `countryCodesFact` on purpose. The two shapes look alike
 * and are not: `person.nationalities` / `family.sponsor_nationalities` are
 * `KnownCountrySet`, while `work.employer_country_code` is `KnownCountryCode`.
 * Sending the set shape for the singular field made the API reject the whole
 * request (422 `string_type`), which the interview surfaced as a "Client
 * safety hold" — so every remote-work interview that answered the employer's
 * country died before it ever reached the engine.
 */
function countryCodeFact(value: string | undefined): FactValue<string> {
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  const codes = value.split(",");
  if (codes.length !== 1) return unknownFact(NOT_PROVIDED);
  return canonicalCountryCodes(codes, false) === value
    ? known(codes[0])
    : unknownFact(NOT_PROVIDED);
}

function countryCodesFact(
  value: string | undefined,
  multiple: boolean,
): FactValue<string[]> {
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (value === "unsure") return unknownFact(UNVERIFIED);
  const codes = value.split(",");
  const canonical = canonicalCountryCodes(codes, multiple);
  if (
    canonical !== value ||
    codes.length === 0 ||
    (!multiple && codes.length !== 1) ||
    (multiple && codes.length > 4)
  ) {
    return unknownFact(NOT_PROVIDED);
  }
  return known(codes);
}

function pairedBooleanFact(
  ...values: (string | undefined)[]
): FactValue<boolean> {
  const defined = values.filter((value) => value !== undefined);
  if (defined.length > 1 && new Set(defined).size > 1) {
    return unknownFact(CONFLICTING);
  }
  return booleanFact(defined[0]);
}

const ENTRY_PATTERNS = [
  "SINGLE",
  "MULTIPLE",
] as const satisfies readonly EntryPattern[];
const APPLICATION_CHANNELS = [
  "OFFSHORE",
  "ONSHORE_CONVERSION",
  "STATUS_BRIDGING",
] as const satisfies readonly ApplicationChannel[];
const MARITAL_STATUSES = [
  "SINGLE",
  "MARRIED",
  "DIVORCED",
  "WIDOWED",
  "OTHER",
] as const satisfies readonly MaritalStatus[];
const PROPOSED_ROLES = [
  "SHAREHOLDER_DIRECTOR",
  "SHAREHOLDER_COMMISSIONER",
  "EMPLOYEE",
  "NO_OPERATIONAL_ROLE",
  "OTHER",
] as const satisfies readonly ProposedRole[];
const FAMILY_RELATIONS = [
  "SPOUSE",
  "CHILD",
  "PARENT",
  "SIBLING",
  "DEPENDENT",
  // STEPCHILD added 2026-08-23 (owner ruling — E31D vocabulary extension,
  // `research/visa/2026-08-15-gold-family-refuter.md`).
  "STEPCHILD",
  "OTHER",
] as const satisfies readonly FamilyRelation[];
const STUDY_LEVELS = [
  "PRIMARY",
  "SECONDARY",
  "VOCATIONAL",
  "UNDERGRADUATE",
  "POSTGRADUATE",
  "RESEARCH",
  "OTHER",
] as const satisfies readonly StudyLevel[];
const CURRENT_STATUS_CODES = [
  "A1",
  "B1",
  "C1",
  "C2",
  "C6",
  "ITK_FROM_BVK",
  "ITK_FROM_VISIT_C",
  "ITK_FROM_VISIT_D",
  "ITK_PERALIHAN",
] as const;
// `STAY_PERMIT_CODES` (imported from tree.ts, single source of truth) is
// the ITAS/ITAP catalogue backing `derived.has_active_stay_permit`'s
// positive branch (fact_registry.py's `^E\d+[A-Z]?$` heuristic), reachable
// via `stay_permit_code` gated behind `holds_stay_permit === "yes"` (see
// `mapCurrentStatusCode` below), and — D4a — the closed-catalogue trust
// boundary for `family.sponsor_status_code` in `mapFamilySponsorStatus`.
// Not the same list as `CURRENT_STATUS_CODES` above, which is the non-E
// ITK/visit-class catalogue.
// Exported (PR-D4d) as the subject of fact-mapper.test.ts's pack-vocabulary
// pin: every `sponsor.type` value a production pack compares against must be
// one this list can send, or that rule is unreachable through the funnel —
// see that test for the ONE-direction reasoning (`EMPLOYER`/`INVESTMENT` are
// declared UI-only and are NOT expected to appear in any pack).
export const SPONSOR_TYPES = [
  "NONE",
  "INDIVIDUAL",
  "EMPLOYER",
  "EDUCATION",
  "INVESTMENT",
  "GOVERNMENT",
] as const satisfies readonly SponsorTypeValue[];

/**
 * Every tile now has a purpose. Typed `Partial` deliberately, even though
 * it is total over `CategoryKey`: `facts.category` is a raw browser string
 * cast to `CategoryKey`, so the lookup below CAN miss at runtime and
 * `mapPurposes`'s `undefined` branch must stay reachable to the compiler.
 * `fact-mapper.test.ts` pins the totality instead of the type doing it.
 *
 * `second_home` emits `SECOND_HOME` ALONE and never alongside `RETIREMENT`
 * (owner ruling 3, 2026-09-06): the pack's
 * `hit_policy.eligibility = COVER_ALL_DECLARED_PURPOSES` drops E33 the
 * moment a second purpose is declared, so a joined purpose would be a
 * silent no-path. One tile, one purpose is what makes that safe here.
 *
 * `diaspora` maps to `FAMILY` (owner ruling 4, 2026-09-06). It previously
 * mapped to nothing at all, so `mapPurposes` returned
 * `UNKNOWN(NOT_APPLICABLE)` and every diaspora interview dead-ended on
 * `intent.purposes` — a fact the interview HAD collected. The products a
 * diaspora applicant actually reaches (E31C/E31F) are family-reunification
 * products, and `flow.ts` now serves the family question set on this tile.
 */
export const CATEGORY_TO_PURPOSE: Partial<Record<CategoryKey, Purpose>> = {
  tourism: "TOURISM",
  business: "BUSINESS_MEETINGS",
  work: "EMPLOYMENT",
  invest: "INVESTMENT",
  remote: "REMOTE_WORK",
  family: "FAMILY",
  retirement: "RETIREMENT",
  second_home: "SECOND_HOME",
  study: "STUDY",
  diaspora: "FAMILY",
  other: "OTHER",
};

/**
 * `request_category` is an OPTIONAL query parameter whose vocabulary is
 * owned by the backend operation, not by this file. `second_home` has no
 * member there yet, so the tile deliberately sends NO `request_category`
 * rather than borrowing `retirement`'s — a wrong label is worse than an
 * absent optional one, and the decision itself is driven by
 * `intent.purposes`, never by this parameter. Hence `Partial`.
 */
const CATEGORY_TO_REQUEST_CATEGORY: Readonly<
  Partial<Record<CategoryKey, VisaOracleRequestCategory>>
> = {
  tourism: "long_tourism",
  business: "business",
  work: "work_employee",
  invest: "investor",
  remote: "work_remote",
  family: "family",
  retirement: "retirement",
  study: "student",
  diaspora: "diaspora",
  other: "other",
};

export function requestCategoryForFacts(
  facts: OracleFacts,
): VisaOracleRequestCategory | undefined {
  if (facts.category === undefined || facts.category === "unsure") {
    return undefined;
  }
  const category = facts.category as CategoryKey;
  return category && category in CATEGORY_TO_REQUEST_CATEGORY
    ? CATEGORY_TO_REQUEST_CATEGORY[category]
    : undefined;
}

export function mapCurrentlyInIndonesia(
  facts: OracleFacts,
): FactValue<boolean> {
  return booleanFact(facts.in_indonesia);
}

export function mapCurrentStatusExpiry(facts: OracleFacts): FactValue<string> {
  return dateFact(facts.permit_expiry);
}

export function mapPurposes(facts: OracleFacts): FactValue<Purpose[]> {
  if (facts.category === undefined) return unknownFact(NOT_ASKED);
  if (facts.category === "unsure") return unknownFact(UNVERIFIED);
  const category = facts.category as CategoryKey;
  // D3-1 (owner ruling SHWEB-20260911, PR-D3): an `invest` applicant whose
  // vehicle is a property purchase or a bank deposit is a Second Home
  // applicant, not an investor — `getCategoryQuestionIds` already serves the
  // Second Home question set for these two vehicles. SECOND_HOME ALONE,
  // never joined with INVESTMENT: `hit_policy.eligibility =
  // COVER_ALL_DECLARED_PURPOSES` drops E33 the moment a second purpose is
  // declared (owner ruling 3, 2026-09-06 — same reasoning as the
  // `second_home` tile's own entry above).
  if (
    category === "invest" &&
    (facts.investment_vehicle === "property" ||
      facts.investment_vehicle === "bank_deposit")
  ) {
    return known(["SECOND_HOME"]);
  }
  // D3-2 (owner ruling SHWEB-20260911, PR-D3): declared paid activity is
  // employment, not a generic OTHER purpose — `el.c1/c2/c6` all exclude paid
  // activity (UU 6/2011 Pasal 122) and only `el.e23-employment-support`
  // covers it. `no` and `unsure` fall through to OTHER unchanged: `no` is
  // the honest negative (C6 stays reachable) and `unsure` is a disclosed
  // uncertainty the NOT_CERTAIN flag already holds on.
  if (isTransitionalStay(facts)) return known(["OTHER"]);
  if (category === "other" && facts.other_paid_activity === "yes") {
    return known(["EMPLOYMENT"]);
  }
  // D4a (owner ruling SHWEB-20260911): `other_purpose = "transit"` maps to
  // the TRANSIT purpose. `el.a1.tourism` and the `el.d1-*` rules
  // (rulepack-prod-020) both cover it — a mouth-side mapping gap, not a
  // missing pack rule (PR-D4b already established no rule reads
  // `other_purpose` itself; see `ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS.
  // other_purpose` below). Deliberately checked AFTER the paid-activity
  // branch above, not before: a declared paid activity still wins
  // EMPLOYMENT if both questions are somehow answered, since no purpose in
  // this catch-all category may claim paid work Pasal 122 excludes.
  if (category === "other" && facts.other_purpose === "transit") {
    return known(["TRANSIT"]);
  }
  // The engine checks a visa against every declared purpose. Include meetings
  // only when the applicant explicitly combines them with field surveys.
  if (isPreinvestmentBusinessVisit(facts)) {
    return facts.business_activity === "exploring_meetings"
      ? known(["INVESTMENT", "BUSINESS_MEETINGS"])
      : known(["INVESTMENT"]);
  }
  const purpose = CATEGORY_TO_PURPOSE[category];
  return purpose === undefined ? unknownFact(NOT_APPLICABLE) : known([purpose]);
}

export function mapStayDays(facts: OracleFacts): FactValue<number> {
  return integerFact(facts.stay_days, 1, 36_500);
}

export function mapEmployerIsIndonesianEntity(
  facts: OracleFacts,
): FactValue<boolean> {
  return booleanFact(facts.work_payer);
}

export interface RemoteClientsDerived {
  servesIndonesianClients: FactValue<boolean>;
}

export function mapRemoteClientsDerived(
  facts: OracleFacts,
): RemoteClientsDerived {
  if (facts.remote_clients === "foreign") {
    return { servesIndonesianClients: known(false) };
  }
  if (
    facts.remote_clients === "indonesian" ||
    facts.remote_clients === "mixed"
  ) {
    return { servesIndonesianClients: known(true) };
  }
  return {
    servesIndonesianClients:
      facts.remote_clients === "unsure"
        ? unknownFact(UNVERIFIED)
        : facts.remote_clients === undefined
          ? unknownFact(NOT_ASKED)
          : unknownFact(NOT_PROVIDED),
  };
}

export function mapViolationHistory(
  facts: OracleFacts,
): FactValue<Violation[]> {
  if (facts.review_gate === undefined) return unknownFact(NOT_ASKED);
  const values = facts.review_gate.split(",").filter(Boolean);
  const unique = new Set(values);
  if (values.length === 0 || unique.size !== values.length) {
    return unknownFact(CONFLICTING);
  }
  if (unique.has("none")) {
    return unique.size === 1 ? known([]) : unknownFact(CONFLICTING);
  }
  const knownReviewItems = new Set([
    "criminal_record",
    "health_flag",
    "prior_refusal",
    "overstay",
    "blacklist",
    "immigration_investigation",
    "pep_or_sanctions",
    "source_of_funds_unclear",
    "diplomatic_passport",
    "ambiguous_sponsor",
    "activity_boundary",
    "not_certain",
  ]);
  if (values.some((value) => !knownReviewItems.has(value))) {
    return unknownFact(CONFLICTING);
  }

  const violations: Violation[] = [];
  if (unique.has("overstay")) violations.push("OVERSTAY");
  if (unique.has("blacklist")) violations.push("BLACKLIST");
  if (unique.has("immigration_investigation")) {
    violations.push("IMMIGRATION_INVESTIGATION");
  }
  return violations.length > 0 ? known(violations) : unknownFact(UNVERIFIED);
}

const REVIEW_FLAG_MAP: Readonly<
  Partial<Record<string, DisclosedReviewFlagWire>>
> = {
  criminal_record: "CRIMINAL_RECORD",
  health_flag: "HEALTH_CONCERN",
  prior_refusal: "PRIOR_VISA_REFUSAL",
  not_certain: "NOT_CERTAIN",
  pep_or_sanctions: "PEP_OR_SANCTIONS",
  source_of_funds_unclear: "SOURCE_OF_FUNDS_UNCLEAR",
  diplomatic_passport: "DIPLOMATIC_PASSPORT",
  ambiguous_sponsor: "AMBIGUOUS_SPONSOR",
  activity_boundary: "ACTIVITY_BOUNDARY",
  overstay: "PAST_OVERSTAY",
  blacklist: "BLACKLIST_ENTRY",
  immigration_investigation: "IMMIGRATION_INVESTIGATION",
};

/**
 * ACTIVITY_BOUNDARY is on its way OUT of the hold group: A3' (`DEAD_END_
 * DISCLOSED_FLAGS`, evaluate_path.py, slice A3'-B) turns a disclosed flag
 * into a dead end (`NO_SUPPORTED_PATH`) instead of the hold this comment
 * used to describe. `candidates=()` either way — `models.py` forbids a
 * non-empty candidate list in any state that is not SUPPORTED_CANDIDATES —
 * so raising it still DELETES a product the signed pack had already
 * proven, which is why it may be raised only for an answer the signed
 * vocabulary cannot decide, never for the mere fact that a question was
 * answered.
 *
 * Keyed by question id (`tree.ts`), listing per question the answers the pack
 * decides on its own. Every OTHER answer holds, including an option added to
 * `tree.ts` later without revisiting this table — fail-closed on purpose. A
 * question absent from the table never raises this flag at all. Rationale per
 * row, and the rows deliberately NOT here (`work_role`, engine-inert per the
 * owner ruling of 2026-09-06 decision 6; `tourism_duration`/`remote_income`,
 * question ids that exist nowhere in `tree.ts`): research/visa/
 * 2026-09-06-visa-oracle-decisiveness-investigation.md §4 PR-4 and §6 R3.
 * `diaspora_connection`/`diaspora_documents` decided 2026-09-07: measured in
 * production with `disclosed_review_flags=[]`, all 15 corpus diaspora walks
 * resolved to `SUPPORTED_CANDIDATES` with real candidates (C1, plus
 * E31A/E31C/E31F/E31G per the declared link) — the pack already decides
 * `former_wni`/`descendant`/`family` and both document answers on its own, so
 * holding on their mere presence was discarding a proven answer, the same
 * defect this table exists to cure for the other questions. `dual` (Indonesian
 * dual citizenship) and `other` stay undecidable on purpose: `dual` is the
 * legally most sensitive diaspora status the owner named as a legitimate
 * human-review case, and no corpus walk exercises it — releasing it would
 * open a branch never tested on the point that matters most; `other` is
 * fail-closed by construction, it names no specific status the pack can
 * reason about.
 * Guilt, innocence and the per-walk census: `activity-boundary.test.ts`.
 */
export const ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS = {
  // `exploring` added (W-VO-Q item 7): it maps to INVESTMENT (`mapPurposes`),
  // which `el.d12-*` and `el.c2.business` decide off facts the explorer
  // sequence asks (`businessExplorerQuestionIds`, flow.ts).
  business_activity: [
    "meetings",
    "negotiation",
    "conference",
    "exploring",
    "exploring_meetings",
  ],
  // `property`/`bank_deposit` added (PR-D3, D3-1): `mapPurposes` now routes
  // both to SECOND_HOME alone, and `el.e33.property-basis`/`el.e33.
  // deposit-basis` decide E33 off the Second Home facts the interview
  // already collects for these two vehicles — holding them discarded a
  // deterministic answer the same way `family_sponsor` did above.
  // `capital_market` added (W-VO-Q): `el.e28c.capital-market` (seq-21)
  // decides it off `investment.capital_market_only` and
  // `investment.meets_published_threshold`, both asked on this branch.
  // Measured at engine level: `offshore/invest/capital_market/capital_
  // market_only` is SUPPORTED [C2] on signed seq-20 (as `offshore/invest/
  // pt_pma` is) and [C2, E28C] on the seq-21 candidate. Holding it would
  // delete both.
  investment_vehicle: ["pt_pma", "property", "bank_deposit", "capital_market"],
  // `family_sponsor` added 2026-09-12 (NARROW-2, owner ruling SHWEB-20260911:
  // hold is the exception, a deterministic pack answer is not). `el.e33f.
  // retirement` (rulepack-prod-020) decides SUPPORT for E33F off
  // `secondhome.passive_monthly_income_usd >= 3000` and `family.
  // sponsor_confirmed == true` alone — it never reads `retirement_basis` at
  // all — so this table was UNDER-inclusive: an applicant who answers
  // `family_sponsor` and clears both of those facts already has a signed,
  // deterministic SUPPORTED E33F, and raising ACTIVITY_BOUNDARY here only
  // deletes it.
  // `property`/`undecided` added (PR-D3, D3-3): both used to stay
  // undecidable because "no pack rule grants either an E33F path" — that was
  // only true because `getCategoryQuestionIds` (flow.ts) never asked
  // the sponsor-confirmation question on these two branches. Now both do
  // (`property` unconditionally as a fallback; `undecided` via
  // `retirement_undecided_basis`) — since PR-M as the penjamin wording,
  // `retirement_penjamin_confirmed`, same `family.sponsor_confirmed` fact —
  // so both are exactly as decidable as `family_sponsor` was above, for the
  // identical reason.
  retirement_basis: [
    "bank_deposit",
    "passive_income",
    "family_sponsor",
    "property",
    "undecided",
  ],
  diaspora_connection: ["former_wni", "descendant", "family"],
  diaspora_documents: ["yes", "no"],
  // D3-B (PR-D3, owner ruling SHWEB-20260911) investigated pack-outward,
  // NARROW-2 style, whether any of the 8 options (transit/medical/
  // volunteer/religious/arts_sport/journalism/crew/other) is decided by a
  // seq-20 rule. RESULT at the time: none was, and the list stayed empty —
  // `other_purpose`'s own `decisionMapping` is still `HUMAN_CONTEXT`
  // (tree.ts, unchanged), and 7 of the 8 values still map to nothing a
  // rule can see. Releasing any of THOSE 7 here would still be inventing a
  // distinction the engine cannot draw, on a purpose where the wrong side
  // hands a visitor a visit visa for a legally excluded activity. C6's
  // actual release (D3-2) rests solely on the `other_paid_activity = no`
  // branch, which this table already lists below.
  //
  // `transit` is the ONE exception (D4a, owner ruling SHWEB-20260911):
  // `mapPurposes` above now reads `facts.other_purpose` directly (not via
  // `decisionMapping`, which stays `HUMAN_CONTEXT` — same idiom as
  // `other_paid_activity` immediately below) and emits the TRANSIT
  // purpose, which `el.a1.tourism`/`el.d1-*` (rulepack-prod-020) do decide
  // on. Verified: those are the only rules in the signed pack whose
  // `covered_purposes` include `TRANSIT`.
  other_purpose: ["transit", "permit_transition"],
  bridge_filing_receipt: ["yes"],
  // `yes`/`no` added (PR-D3, D3-2): `mapPurposes` now routes `yes` to
  // EMPLOYMENT (only `el.e23-employment-support` covers it) and leaves `no`
  // on OTHER (`el.c6.social` stays reachable) — both are decisive on the
  // pack's own terms, so holding either discarded a deterministic answer.
  // `unsure` is not listed: it stays undecidable, and the generic
  // `NOT_CERTAIN` flag (a disclosed uncertainty, not a derived one) already
  // holds on it.
  other_paid_activity: ["yes", "no"],
} as const satisfies Readonly<Record<string, readonly string[]>>;

/** Question ids the ACTIVITY_BOUNDARY table classifies. */
export type ActivityBoundaryQuestionId =
  keyof typeof ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS;

/** True when this interview answered a classified question with a value the
 * signed pack cannot decide. Unanswered questions never hold. */
function hasUndecidableActivityAnswer(facts: OracleFacts): boolean {
  for (const [questionId, decidable] of Object.entries(
    ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS,
  ) as [ActivityBoundaryQuestionId, readonly string[]][]) {
    const answer = facts[questionId];
    if (answer === undefined) continue;
    if (!decidable.includes(answer)) return true;
  }
  return false;
}

export function mapDisclosedReviewFlags(
  rawFacts: OracleFacts,
  collectedAt: Date = new Date(),
): DisclosedReviewFlagWire[] {
  const facts = resolveConservativeAnswers(rawFacts);
  const flags = new Set<DisclosedReviewFlagWire>();
  for (const item of facts.review_gate?.split(",") ?? []) {
    const mapped = REVIEW_FLAG_MAP[item];
    if (mapped) flags.add(mapped);
  }
  if (Object.values(facts).includes("unsure")) flags.add("NOT_CERTAIN");
  if (facts.trip_scope === "multiple") flags.add("MULTI_PURPOSE_TRIP");
  // Human-context answers the signed vocabulary cannot decide may only lower
  // the result to review. An answer it CAN decide must not: this flag is a
  // hold that deletes candidates, never a label (see the table above).
  if (
    hasUndecidableActivityAnswer(facts) ||
    (isTransitionalStay(facts) &&
      documentedTransition(facts, collectedAt).status !== "KNOWN")
  ) {
    flags.add("ACTIVITY_BOUNDARY");
  }
  // NARROW-1 (owner ruling SHWEB-20260911, 2026-09-12 20:35 WITA): the flag
  // used to fire on the mere PRESENCE of `family_sponsor_status_code` /
  // `family_sponsor_permit_basis` — i.e. because the sponsor is foreign, not
  // because any candidate the pack had proven actually needs that fact. That
  // is the OVER-match shape (guard #3): `el.c1.tourism-family` (rulepack-
  // prod-020) reads no sponsor fact at all, so a foreign sponsor deleted a
  // verdict it cannot affect. `family_sponsor_permit_basis` is dropped from
  // the trigger entirely: no rule in seq-20 reads `family.sponsor_permit_
  // basis` (it is HUMAN_CONTEXT only, never wired to a FACT — see
  // `mapFamilySponsorPermitBasis`, below), so it could never have been the
  // fact a held candidate needed.
  //
  // Hold now only when:
  //  (i) the applicant said `unsure` — a real disclosed uncertainty, not a
  //      derived one; or
  //  (ii) the relation answered has a pack product that genuinely depends on
  //       the sponsor being resolved. `_apply_disclosed_review_flags`
  //       (evaluate_path.py) is monotone over the WHOLE decision, so a
  //       per-candidate hold is not available here — this is the frontend,
  //       interview-time, RELATION-level proxy the constraint allows.
  //
  // Today exactly one relation qualifies for (ii): STEPCHILD.
  // `el.e31d-stepchild-support` requires `family.sponsor_confirmed` with
  // `on_unknown: NEEDS_INPUT` — the only family-relation product whose
  // ELIGIBILITY is gated (not merely annotated) by a sponsor fact. SPOUSE /
  // PARENT / CHILD / SIBLING each have a "*-sponsor-itas-itap" rule reading
  // `family.sponsor_status_code`, but every one of them is `on_unknown:
  // NO_EFFECT` — an unresolved sponsor status changes nothing they decide,
  // so holding on their behalf would delete a proven verdict for no reason,
  // the exact defect this narrowing exists to cure. The RELATION this
  // applies to is pinned against pack drift by "AMBIGUOUS_SPONSOR relation
  // proxy tracks the signed pack" in fact-mapper.test.ts, which reads every
  // production pack on disk and fails if the STEPCHILD dependency ever
  // changes.
  //
  // D3-4 (PR-D3, owner ruling SHWEB-20260911) had ADDED a hold here — the
  // direct question `family_stepchild_sponsor_permit_confirmed` (tree.ts):
  // "does your sponsor hold a valid KITAS/KITAP of their own?", holding on
  // `no`/`unsure` — reasoning that E31D might implicitly need it. REMOVED
  // (owner ruling SHWEB-20260911, 2026-09-13, fresh grader review): that
  // requirement does not exist for E31D. Permenkumham 11/2024 Pasal 33
  // ayat (2) huruf h enumerates the family-reunification categories by
  // sponsor permit; E31D's own entry names NO permit at all, while the
  // NEIGHBORING E31E entry explicitly requires the sponsor to hold an
  // "Izin Tinggal Terbatas atau Izin Tinggal Tetap" — the contrast is the
  // evidence that E31D was deliberately left out. Structurally, Pasal 193
  // makes E31D's guarantor a *Penanggung Jawab* who must be an Indonesian
  // citizen (WNI), and a WNI cannot hold a KITAS/KITAP at all — asking
  // whether E31D's sponsor holds one asks for something the guarantor
  // category rules out by definition. This was the same OVER-match shape
  // NARROW-1 (above) cured for the other relations: a hold with no pack
  // requirement behind it. `el.e31d-stepchild-support` itself is
  // untouched — it still requires `family.sponsor_confirmed`, which still
  // holds on `unsure` two lines below; only the SPONSOR'S OWN PERMIT
  // question and its hold are gone. The door back, if a future pack ever
  // adds a rule reading `family.sponsor_status_code` for E31D, is THE
  // PACK — see "no E31D rule reads family.sponsor_status_code"
  // (fact-mapper.test.ts), which goes red the day that happens; it is not
  // a reason to re-add this frontend hold.
  // PR-M (owner ruling 2026-09-27): `retirement_penjamin_confirmed` is
  // deliberately NOT in this list. A retiree without a penjamin is not
  // ambiguous — they simply do not have one yet, and from rule pack seq-24
  // onward they are an E33F candidate with the penjamin note on the verdict,
  // not a human review. (Its "not sure" is also mapped to "no" by
  // `resolveConservativeAnswers` before this function reads anything.)
  if (
    facts.family_sponsor_status_code === "unsure" ||
    facts.family_sponsor_confirmed === "unsure"
  ) {
    flags.add("AMBIGUOUS_SPONSOR");
  }
  return [...flags].sort();
}

// Two source questions feed this ONE FactPath. The `holds_stay_permit` gate
// (tree.ts) makes them mutually exclusive in the tree — "yes" routes to the
// KITAS/KITAP transcription question (`stay_permit_code`, validated against
// the real E-code catalogue), "no" routes to the original 8-code visit-class
// question (`current_status_code`), unchanged — and `pruneFacts` (flow.ts)
// drops whichever one falls out of history on every EDIT, so at most one of
// the two raw fields is ever populated at a time. Branching on THAT
// (presence of the raw field actually answered) rather than on
// `holds_stay_permit`'s value keeps this mapper correct even when it's
// invoked in isolation — e.g. a test that answers `stay_permit_code` alone,
// without also setting `holds_stay_permit` — instead of silently resolving
// to NOT_ASKED because the gate field was never populated. Both branches go
// through `enumFact`, so an unrecognized or "unsure" value resolves UNKNOWN
// either way — never a guessed KNOWN.
//
// A THIRD case (added 2026-08-24, P0 offshore-reachability fix): an
// OFFSHORE applicant (`in_indonesia === "no"`) who answers
// `holds_stay_permit === "no"` is never asked `current_status_code` at all
// — `flow.ts::computeNextNode`'s offshore branch converges straight to
// `nationalities` instead (D19, 2026-09-16: skipping `overstay_days` too —
// see `immigration.overstay_days` below), specifically to avoid paying a
// redundant question for a fact `holds_stay_permit`'s own answer already
// fully determines (measured funnel-cost review, PR #4727: asking it
// anyway would cost every offshore applicant of every product 3 questions
// to serve one product's rule). When neither raw field is populated but
// `holds_stay_permit` is explicitly "no", emit the synthesized
// `NO_STAY_PERMIT` sentinel directly (see `fact_registry.py`'s
// `_VISIT_CLASS_STATUS_CODES` docstring for why this is honest, not a
// guess) rather than falling through to NOT_ASKED. This branch can never
// fire for onshore: onshore always asks the real `current_status_code`
// question on "no" (unchanged), so that raw field is already populated by
// the time this mapper runs and the second branch above wins first.
function mapCurrentStatusCode(facts: OracleFacts): FactValue<string> {
  if (facts.stay_permit_code !== undefined) {
    return enumFact(facts.stay_permit_code, STAY_PERMIT_CODES);
  }
  if (facts.current_status_code !== undefined) {
    return enumFact(facts.current_status_code, CURRENT_STATUS_CODES);
  }
  if (facts.holds_stay_permit === "no") {
    return known("NO_STAY_PERMIT");
  }
  return unknownFact(NOT_ASKED);
}

/**
 * `sponsor.type` is the ONE backend fact path that ships with a default
 * (`UNKNOWN`/`NOT_ASKED`, models.py `_SPONSOR_TYPE_ROLLOUT_DEFAULT`) rather
 * than being strictly required — but this mapper still emits it on every
 * call, unconditionally, same as every other key. A fact that was never
 * asked and a key that was never sent are not the same thing to the
 * engine: only an explicit UNKNOWN can ever produce a follow-up question,
 * an omitted key cannot. See fact-mapper.test.ts's "staged contract"
 * describe block for the acceptance criteria this replaced.
 */
export function mapSponsorType(
  facts: OracleFacts,
): FactValue<SponsorTypeValue> {
  return enumFact(facts.sponsor_category, SPONSOR_TYPES);
}

/**
 * The sponsor-confirmation answer the two sponsor's-permit facts below key
 * on. The retirement branch asks its own penjamin sibling of the family
 * question (PR-M, owner ruling 2026-09-27) — same `family.sponsor_confirmed`
 * fact, no other branch asks it — so those two facts must follow whichever of
 * the two was answered: without this a retiree's "no" would stop resolving
 * them NOT_APPLICABLE and start resolving NOT_ASKED, a wire change the
 * copy-only rename must not make. `business_sponsor_confirmed` is
 * deliberately NOT read here — that D12 sibling never fed them.
 */
function sponsorConfirmedAnswer(facts: OracleFacts): string | undefined {
  return facts.family_sponsor_confirmed ?? facts.retirement_penjamin_confirmed;
}

/**
 * D4a (owner ruling SHWEB-20260911, 2026-09-13). Nine ELIGIBILITY rules
 * (`el.e31{b,e,h,j}-*`) read `family.sponsor_status_code`, every one
 * `on_unknown: NO_EFFECT` — while the UI took the sponsor's permit as free
 * text and this function forced every answer to UNVERIFIED, those nine
 * rules contributed nothing, and E31B/E31E/E31H/E31J were invisible (no
 * SUPPORT, no review, no reason code) rather than merely held.
 *
 * This function used to say, verbatim: "even a syntactically plausible
 * value must never satisfy an engine rule that checks `op: known`." That
 * was correct THEN: `research/visa/doctrine-factory/cards/E31B.md` §4
 * documented both `el.e31b-*` rules gating on
 * `{"fact":"family.sponsor_status_code","op":"known"}` — value-blind, any
 * non-null value (even a sentinel like `"NONE"`) would satisfy it. A later
 * fix attempt was HELD HARD
 * (`research/visa/doctrine-factory/e5/inc6-pack-edits/
 * HELD-fix4-sponsor-status-2026-08-23.json`): the proposed replacement
 * enum (`ITAS_ACTIVE`/`ITAP_ACTIVE`/`VITAS_APPROVED`) matched none of the
 * values the corpus actually carries for this fact ("E23", "NONE", even a
 * raw human name) — a vocabulary/domain mismatch, not a fix. That note
 * names two mechanisms a naive fix could reopen:
 *
 *  1. A KNOWN value OUTSIDE the pack's accepted set evaluates the rule's
 *     `op` silently FALSE — the product disappears with no reason code at
 *     all. Closed here structurally: `enumFact` below can only resolve
 *     KNOWN for a value inside `STAY_PERMIT_CODES`, the SAME 29-code array
 *     `stay_permit_code`'s own options use — never a value the pack cannot
 *     also accept. "sponsor status code catalogue tracks the signed pack"
 *     (fact-mapper.test.ts) pins the two catalogues to each other
 *     bidirectionally, so this can't drift silently either. A `"NONE"`-
 *     style sentinel is not a member of `STAY_PERMIT_CODES` and therefore
 *     never reaches KNOWN — see "guilt: a sponsor status outside the
 *     29-code catalogue never reaches KNOWN" below.
 *  2. UNKNOWN dead-ending into `NEEDS_INPUT` once the rule moved from
 *     `op:known` to `op:in`. Verified MOOT on the current signed pack
 *     (`rulepack-prod-020.source.json`): all 9 rules are
 *     `on_unknown: NO_EFFECT`, not `NEEDS_INPUT` — an unresolved sponsor
 *     status still yields silence, exactly as before this change.
 *
 * Verified live against `rulepack-prod-020.source.json` (signed
 * 2026-09-06, active in production, owner-signed): all 9 rules already
 * use `op:"in"` over the identical 29-code set below — the value-blind
 * `op:known` gate §4 documented is gone from the pack itself, independent
 * of this frontend change (mechanism 1, closed structurally as above).
 * Mechanism 2 (UNKNOWN -> NEEDS_INPUT dead end) was already MOOT: every
 * one of the 9 rules is `on_unknown: NO_EFFECT`, not `NEEDS_INPUT`.
 *
 * BOUNDED CLAIM (owner-confirmed, 2026-09-13): nine rules doing `op:in`
 * over 29 product codes, signed into production, means
 * `family.sponsor_status_code` IS the sponsor's permit code — de facto,
 * under the owner's own signature on this pack. The 2026-08-23 HELD note
 * predates that design and is superseded BY IT for this function; the
 * broader question of whether the fact should instead model an abstracted
 * immigration status is a separate, non-blocking data-modelling note for
 * the E4/E5/E6 track to pick up on its own schedule — this change neither
 * answers nor depends on that question, only on what the signed pack
 * already compares against today.
 *
 * If the E4/E5/E6 track later disputes this reading, THE PACK is the door
 * back — author a new `op:in` vocabulary there and re-sign it. Reverting
 * this function to always-UNVERIFIED does not undo anything the pack
 * itself now asserts, and re-introducing the old value-blind `op:known`
 * guard here would not be a fix either: it never checked the pack's
 * actual predicate, only worked around it.
 */
function mapFamilySponsorStatus(facts: OracleFacts): FactValue<string> {
  const sponsorConfirmed = sponsorConfirmedAnswer(facts);
  if (sponsorConfirmed === "no") {
    return unknownFact(NOT_APPLICABLE);
  }
  if (sponsorConfirmed === "unsure") {
    return unknownFact(UNVERIFIED);
  }
  if (sponsorConfirmed !== "yes") {
    return facts.family_sponsor_status_code === undefined
      ? unknownFact(NOT_ASKED)
      : unknownFact(UNVERIFIED);
  }
  return enumFact(facts.family_sponsor_status_code, STAY_PERMIT_CODES);
}

/**
 * `family.sponsor_permit_basis` shipped in PR #4650 wired straight to
 * `enumFact()` — self-declaration resolving directly to `KNOWN`. That
 * missed the parallel to its sibling immediately above: the applicant/
 * sponsor is asked to classify the sponsor's OWN permit into one of 13
 * Pasal 33 ayat (2) huruf a-l legal categories, a taxonomy they are no
 * more likely to know precisely than a signed status code. Ruling 2's
 * whole purpose is Pasal 33 ayat (7), an EXCLUSIONARY gate — a wrong
 * self-declared category does not just fail to help, it can wrongly
 * exclude an eligible applicant. Mirrors `mapFamilySponsorStatus` exactly:
 * collected, flagged for human review (`AMBIGUOUS_SPONSOR`, below), never
 * trusted for `op: known`, until a document-verified source (e.g. an
 * OCR'd sponsor permit card cross-checked against the signed catalogue —
 * which does not exist yet for `sponsor_status_code` either) supplies one.
 */
function mapFamilySponsorPermitBasis(
  facts: OracleFacts,
): FactValue<KnownValue<"family.sponsor_permit_basis">> {
  const sponsorConfirmed = sponsorConfirmedAnswer(facts);
  if (sponsorConfirmed === "no") {
    return unknownFact(NOT_APPLICABLE);
  }
  if (sponsorConfirmed === "unsure") {
    return unknownFact(UNVERIFIED);
  }
  if (sponsorConfirmed !== "yes") {
    return facts.family_sponsor_permit_basis === undefined
      ? unknownFact(NOT_ASKED)
      : unknownFact(UNVERIFIED);
  }
  const value = facts.family_sponsor_permit_basis;
  if (value === undefined) return unknownFact(NOT_ASKED);
  if (hasFamilySponsorPermitConflict(facts)) {
    return unknownFact(CONFLICTING);
  }
  return unknownFact(UNVERIFIED);
}

function mapMarriageRegistered(facts: OracleFacts): FactValue<boolean> {
  if (facts.family_marriage_registered === "not_applicable") {
    return unknownFact(NOT_APPLICABLE);
  }
  return booleanFact(facts.family_marriage_registered);
}

/**
 * D3-3 gate finding (2026-09-13): `el.e33.deposit-basis` / `el.e33e.
 * retirement` both read the deposit trio with `on_unknown: NEEDS_INPUT`
 * (rulepack-prod-020.source.json, verified) — an "all" AND over
 * `secondhome.bank_deposit_usd >= threshold`, `..._at_state_bank`,
 * `..._in_own_name`. When the interview has routed to a basis OTHER than
 * the deposit one for a purpose whose rules read this trio, the trio was
 * never asked because the CHOSEN basis already answers the question "is
 * this a deposit case?" — false. Leaving it UNKNOWN made the rule escalate
 * to NEEDS_INPUT instead of resolving to NOT-SUPPORTED, which is why a
 * below-threshold property/invest walk, or a retirement walk whose sponsor
 * fallback also failed, dead-ended on facts belonging to a basis the
 * applicant never claimed. Emitting KNOWN(0)/KNOWN(false) here is not a
 * guess: it states exactly what the chosen basis already implies, and
 * nothing this function does asks the applicant anything new.
 *
 * Scoped to the purposes whose signed rules actually read this trio:
 * SECOND_HOME (the `second_home` tile, and D3-1's `invest` → property/
 * bank_deposit route) and RETIREMENT (every basis except `bank_deposit`
 * itself, and `undecided` only once it has resolved to `family_sponsor` —
 * a genuine "I still can't say" leaves this UNKNOWN on purpose, see
 * `retirement_undecided_basis`'s tree.ts comment).
 */
export function depositBasisDecisivelyNotChosen(facts: OracleFacts): boolean {
  if (facts.category === "second_home") {
    return facts.secondhome_basis === "property";
  }
  if (facts.category === "invest") {
    return facts.investment_vehicle === "property";
  }
  if (facts.category === "retirement") {
    if (facts.retirement_basis === "undecided") {
      return facts.retirement_undecided_basis === "family_sponsor";
    }
    return (
      facts.retirement_basis === "property" ||
      facts.retirement_basis === "passive_income" ||
      facts.retirement_basis === "family_sponsor"
    );
  }
  return false;
}

/**
 * Mirror of `depositBasisDecisivelyNotChosen` for `secondhome.
 * qualifying_property_value_usd` (`el.e33.property-basis`, same
 * `on_unknown: NEEDS_INPUT` shape). RETIREMENT purpose has no rule that
 * reads this fact at all (`el.e33e.retirement`/`el.e33f.retirement`
 * verified: neither names it), so only the SECOND_HOME-reachable routes
 * need it decided.
 */
function propertyBasisDecisivelyNotChosen(facts: OracleFacts): boolean {
  if (facts.category === "second_home") {
    return facts.secondhome_basis === "bank_deposit";
  }
  if (facts.category === "invest") {
    return facts.investment_vehicle === "bank_deposit";
  }
  return false;
}

/**
 * NC-08 (Permenkumham 22/2023): villas, leasehold/freehold land, HGB titles,
 * and off-plan units do not qualify for the E33 Second Home property route, so
 * selecting the non-qualifying option (or "unsure", resolved conservatively to
 * it) records `secondhome.qualifying_property_value_usd` as KNOWN(0).
 */
function propertyTitleDisqualifies(facts: OracleFacts): boolean {
  return (
    facts.secondhome_property_title === "non_qualifying_leasehold_villa_offplan"
  );
}

/**
 * All 38 product codes declared by `rulepack-prod-033.source.json`. Kept as a
 * closed tuple so an explicit `requested_product_code` override validates
 * through `enumFact` (never an unchecked string).
 */
export const PRODUCT_CODES = [
  "A1",
  "B1",
  "BRIDGING",
  "C1",
  "C2",
  "C6",
  "C12",
  "D1",
  "D2",
  "D12",
  ...STAY_PERMIT_CODES,
] as const;

export function isTransitionalStay(facts: OracleFacts): boolean {
  return (
    facts.category === "other" && facts.other_purpose === "permit_transition"
  );
}

function documentedTransition(
  facts: OracleFacts,
  collectedAt: Date,
): FactValue<string> {
  if (transitionalPermitCheck(facts, collectedAt))
    return unknownFact(UNVERIFIED);
  return enumFact(facts.bridge_destination, STAY_PERMIT_CODES);
}

/**
 * Derive `intent.requested_product_code` when the selected onshore conversion /
 * status-bridging path determines it on `seq-33` (unblocking
 * `hf.visit.not-e28a-conversion` and `review.e28a.bridging-origin`). Keep
 * `UNKNOWN(NOT_ASKED)` unless the interview establishes the destination.
 */
export function mapRequestedProductCode(
  facts: OracleFacts,
  collectedAt: Date = new Date(),
): FactValue<string> {
  if (isTransitionalStay(facts))
    return documentedTransition(facts, collectedAt);
  if (facts.bridge_destination !== undefined) return unknownFact(UNVERIFIED);
  if (facts.requested_product_code !== undefined) {
    return enumFact(facts.requested_product_code, PRODUCT_CODES);
  }
  if (facts.in_indonesia !== "yes") {
    return unknownFact(NOT_ASKED);
  }
  const purposes = mapPurposes(facts);
  if (purposes.status !== "KNOWN") {
    return unknownFact(NOT_ASKED);
  }
  if (
    (facts.application_channel === "ONSHORE_CONVERSION" ||
      facts.application_channel === "STATUS_BRIDGING") &&
    purposes.value.includes("INVESTMENT") &&
    facts.investment_pt_pma === "yes"
  ) {
    return known("E28A");
  }
  return unknownFact(NOT_ASKED);
}

export interface MapFactsOptions {
  assessmentId: string;
  /** One frozen clock shared by evaluation, dedupe and presentation. */
  collectedAt: Date;
}

export function mapOracleFactsToApplicantFacts(
  rawFacts: OracleFacts,
  options: MapFactsOptions,
): ApplicantFactsWire {
  const facts = resolveConservativeAnswers(rawFacts);
  const remoteClients = mapRemoteClientsDerived(facts);
  const data: ApplicantFactsDataWire = {
    "person.birth_date": dateFact(facts.birth_date),
    "person.nationalities": countryCodesFact(facts.nationalities, true),
    "person.marital_status": enumFact(facts.marital_status, MARITAL_STATUSES),
    "immigration.currently_in_indonesia": mapCurrentlyInIndonesia(facts),
    "immigration.current_status_code": mapCurrentStatusCode(facts),
    "immigration.current_status_expiry": mapCurrentStatusExpiry(facts),
    "immigration.last_entry_date": unknownFact(NOT_ASKED),
    // D19 (owner ruling, Zero, 2026-09-16): an applicant outside Indonesia
    // cannot be overstaying inside it, so `flow.ts::computeNextNode` never
    // asks `overstay_days` on any offshore route — KNOWN(0) by the same
    // "the answer already resolves the fact" logic as `mapCurrentStatusCode`'s
    // `NO_STAY_PERMIT` sentinel above. Checked on `in_indonesia` directly,
    // not on whether `facts.overstay_days` happens to be populated, so a
    // stale answer left over from answering it onshore and then editing
    // `in_indonesia` back to "no" is never read.
    "immigration.overstay_days":
      facts.in_indonesia === "no"
        ? known(0)
        : integerFact(facts.overstay_days, 0, 36_500),
    "immigration.violation_history": mapViolationHistory(facts),
    // F4, 2026-08-24: the `renewal_paid` question now ships (tree.ts,
    // gated in flow.ts's `computeNextNode`/`shouldAskRenewalPaid` on an
    // already-collected `stay_permit_code` + `permit_expiry`). Same
    // `booleanFact` treatment as every other yes/no question — "never
    // asked" (the question was gated out) and "answered unsure" both
    // resolve to an explicit UNKNOWN (NOT_ASKED / UNVERIFIED respectively),
    // never a guessed `false`.
    "immigration.renewal_paid": booleanFact(facts.renewal_paid),
    // Slice A7-B, 2026-09-21: the wire key ships in this PR as CONTRACT-ONLY
    // (backend #FACT-A7B) — no question in tree.ts sets `facts.guardian_
    // consent` yet, so every walk yields UNKNOWN(NOT_ASKED) until A7-M ships
    // the question. Same `booleanFact` treatment as every other yes/no
    // question: "never asked" and "answered unsure" both resolve to an
    // explicit UNKNOWN, never a guessed `false` — a guessed `false` here
    // would wrongly manufacture the minor-privacy hold's earned reason.
    "person.guardian_consent": booleanFact(facts.guardian_consent),
    "intent.purposes": mapPurposes(facts),
    "intent.stay_days": mapStayDays(facts),
    "intent.desired_entry_date": unknownFact(NOT_ASKED),
    "intent.entry_pattern": enumFact(facts.entry_pattern, ENTRY_PATTERNS),
    ...(isPreinvestmentBusinessVisit(facts)
      ? { "intent.preinvestment_survey": known(true) }
      : {}),
    "intent.requested_product_code": mapRequestedProductCode(
      facts,
      options.collectedAt,
    ),
    "work.employer_country_code": countryCodeFact(
      facts.remote_employer_country,
    ),
    "work.foreign_employment_agreement_confirmed": booleanFact(
      facts.remote_foreign_employment_agreement_confirmed,
    ),
    "family.sponsor_golden_visa_confirmed": booleanFact(
      facts.family_sponsor_golden_visa_confirmed,
    ),
    "work.employer_is_indonesian_entity": mapEmployerIsIndonesianEntity(facts),
    "work.serves_indonesian_clients": remoteClients.servesIndonesianClients,
    "work.indonesia_source_compensation": pairedBooleanFact(
      facts.work_indonesia_compensation,
      facts.remote_compensation,
    ),
    "work.indonesian_work_sponsor_confirmed": booleanFact(
      facts.work_sponsor_confirmed,
    ),
    "work.annual_foreign_income_usd": integerFact(
      facts.remote_annual_income_usd,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "investment.pt_pma_committed": pairedBooleanFact(
      facts.investment_pt_pma,
      facts.remote_pt_pma,
    ),
    "investment.investment_capital_idr": integerFact(
      facts.investment_capital_idr,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "investment.paid_up_capital_idr": integerFact(
      facts.investment_paid_up_capital_idr,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "investment.sponsoring_company_confirmed":
      facts.investment_sponsoring_company_confirmed === "unconfirmed"
        ? unknownFact(UNVERIFIED)
        : facts.investment_sponsoring_company_confirmed === "yes" &&
            facts.sponsor_category === "NONE"
          ? unknownFact(CONFLICTING)
          : booleanFact(facts.investment_sponsoring_company_confirmed),
    "investment.own_shareholding_idr": integerFact(
      facts.investment_own_shareholding_idr,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "investment.proposed_role": enumFact(facts.investment_role, PROPOSED_ROLES),
    // PR-D4c-2, 2026-09-13: real answer, on the `merit`/`family`/`undecided`
    // investment-vehicle branches only (`getCategoryQuestionIds`, flow.ts).
    // `facts.investment_amount_usd` is populated only when
    // `investment_currency === "usd"` was chosen; every other branch
    // (including `pt_pma`, deliberately untouched) never asks the question
    // at all, so `integerFact` resolves the same `UNKNOWN(NOT_ASKED)` this
    // key always emitted under PR-D4c-1's contract-only placeholder — no
    // existing walk's wire value moves. No conversion is performed: this is
    // the literal USD figure the applicant typed, never derived from the
    // sibling IDR fact or vice versa.
    "investment.investment_amount_usd": integerFact(
      facts.investment_amount_usd,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "family.relation_to_sponsor": enumFact(
      facts.family_relation,
      FAMILY_RELATIONS,
    ),
    "family.sponsor_nationalities": countryCodesFact(
      facts.family_sponsor_nationalities,
      true,
    ),
    "family.sponsor_status_code": mapFamilySponsorStatus(facts),
    "family.marriage_registered": mapMarriageRegistered(facts),
    "family.stepchild_marriage_certificate_confirmed": booleanFact(
      facts.family_stepchild_marriage_certificate_confirmed,
    ),
    "family.stepchild_birth_certificate_confirmed": booleanFact(
      facts.family_stepchild_birth_certificate_confirmed,
    ),
    "family.sponsor_permit_basis": mapFamilySponsorPermitBasis(facts),
    // `business_sponsor_confirmed` (tree.ts) is the D12-explorer sibling of
    // `family_sponsor_confirmed` — company/guarantor wording instead of
    // family wording — and `retirement_penjamin_confirmed` is the E33F-only
    // sibling (owner ruling 2026-09-27, PR-M): penjamin wording instead of
    // family-sponsor wording, "not sure" conservatively mapped to "no". All
    // three write the SAME engine fact; the branch sequences
    // (`businessExplorerQuestionIds`, the retirement branch of
    // `getCategoryQuestionIds`, flow.ts) ask exactly one of the three per
    // walk, so `pairedBooleanFact` resolves it the same way
    // `investment.pt_pma_committed` merges
    // `investment_pt_pma`/`remote_pt_pma` above.
    "family.spouse_application_support_confirmed":
      facts.family_spouse_application_support_confirmed === "pending"
        ? unknownFact(UNVERIFIED)
        : booleanFact(facts.family_spouse_application_support_confirmed),
    "family.sponsor_confirmed": isTransitionalStay(facts)
      ? unknownFact(NOT_ASKED)
      : isPreinvestmentBusinessVisit(facts) &&
          facts.business_sponsor_confirmed === "yes" &&
          facts.sponsor_category === "NONE"
        ? unknownFact(CONFLICTING)
        : pairedBooleanFact(
            facts.family_sponsor_confirmed,
            facts.business_sponsor_confirmed,
            facts.retirement_penjamin_confirmed,
          ),
    "study.level": enumFact(facts.study_level, STUDY_LEVELS),
    "study.admission_confirmed": booleanFact(facts.study_admission_confirmed),
    "study.sponsor_confirmed": booleanFact(facts.study_sponsor_confirmed),
    "sponsor.type": mapSponsorType(facts),
    // The TEN seq-21 qualification facts. W-VO-S21 registered them on the
    // wire as `unknownFact(NOT_ASKED)`; W-VO-Q (mission SAETTA-VO3) asks
    // them (tree.ts, each on the one branch its rule's premises can match —
    // see `getCategoryQuestionIds` in flow.ts). Plain `booleanFact`: "yes"
    // is KNOWN(true), and "no" is KNOWN(false) — NEVER `unknownFact`. On
    // these `on_unknown: NEEDS_INPUT` rules a false answer makes the rule
    // DEFINITELY FALSE and the product is simply not offered, while an
    // UNKNOWN would make the engine ask the question the applicant just
    // answered (FACTS-FOR-THE-TREE.md, "the trap to avoid"). A question the
    // branch never asked stays UNKNOWN(NOT_ASKED), and every such rule is
    // already false on its purpose or sponsor premise for that walk.
    // `intent.requested_product_code` is now mapped via
    // `mapRequestedProductCode(facts)` above (unblocking seq-33's
    // E28A conversion/bridging rules).
    "sponsor.government_invitation": booleanFact(
      facts.sponsor_government_invitation,
    ),
    "sponsor.government_collaboration": booleanFact(
      facts.sponsor_government_collaboration,
    ),
    "sponsor.world_figure_invitation": booleanFact(
      facts.sponsor_world_figure_invitation,
    ),
    "sponsor.diplomatic_household": booleanFact(
      facts.sponsor_diplomatic_household,
    ),
    "sponsor.trade_office": booleanFact(facts.sponsor_trade_office),
    "investment.establishes_indonesian_company": booleanFact(
      facts.investment_establishes_company,
    ),
    "investment.capital_market_only": booleanFact(
      facts.investment_capital_market_only,
    ),
    "investment.foreign_branch_or_subsidiary": booleanFact(
      facts.investment_foreign_branch,
    ),
    // Asked only after `investment_establishes_company = yes` (flow.ts). A
    // "no" there already answers this fact: the question is about "the
    // company you are establishing", so none established means no IKN
    // subsidiary — KNOWN(false), which keeps `el.e28f.ikn-subsidiary`
    // decided on a walk that never shows the question. A stale "yes" left
    // by an edit is never read over that answer.
    "investment.ikn_subsidiary":
      facts.investment_establishes_company === "no"
        ? known(false)
        : booleanFact(facts.investment_ikn_subsidiary),
    "investment.meets_published_threshold": booleanFact(
      facts.investment_meets_threshold,
    ),
    "secondhome.bank_deposit_usd":
      facts.secondhome_deposit_usd === undefined &&
      depositBasisDecisivelyNotChosen(facts)
        ? known(0)
        : integerFact(facts.secondhome_deposit_usd, 0, Number.MAX_SAFE_INTEGER),
    "secondhome.bank_deposit_at_state_bank":
      facts.secondhome_state_bank === undefined &&
      depositBasisDecisivelyNotChosen(facts)
        ? known(false)
        : booleanFact(facts.secondhome_state_bank),
    "secondhome.bank_deposit_in_own_name":
      facts.secondhome_own_name === undefined &&
      depositBasisDecisivelyNotChosen(facts)
        ? known(false)
        : booleanFact(facts.secondhome_own_name),
    "secondhome.qualifying_property_value_usd":
      propertyTitleDisqualifies(facts) ||
      (facts.secondhome_property_value_usd === undefined &&
        propertyBasisDecisivelyNotChosen(facts))
        ? known(0)
        : integerFact(
            facts.secondhome_property_value_usd,
            0,
            Number.MAX_SAFE_INTEGER,
          ),
    "secondhome.passive_monthly_income_usd": integerFact(
      facts.secondhome_passive_income_usd,
      0,
      Number.MAX_SAFE_INTEGER,
    ),
    "process.application_channel": enumFact(
      facts.application_channel,
      APPLICATION_CHANNELS,
    ),
    "process.wants_onshore_conversion": booleanFact(
      facts.wants_onshore_conversion,
    ),
    "commercial.service_fee_budget_idr": unknownFact(NOT_ASKED),
    "commercial.wants_quote": unknownFact(NOT_ASKED),
  };

  return {
    schema_version: SCHEMA_VERSION,
    assessment_id: options.assessmentId,
    collected_at: options.collectedAt.toISOString(),
    facts: data,
    disclosed_review_flags: mapDisclosedReviewFlags(facts, options.collectedAt),
  };
}

/** Stable, PII-bearing only in memory. Hash it before storage or telemetry. */
export function stableFactsKey(data: ApplicantFactsDataWire): string {
  return JSON.stringify(
    Object.keys(data)
      .sort()
      .map((key) => [key, data[key as keyof ApplicantFactsDataWire]]),
  );
}

export function stableEvaluationInputKey(request: ApplicantFactsWire): string {
  return JSON.stringify({
    schemaVersion: request.schema_version,
    facts: stableFactsKey(request.facts),
    disclosedReviewFlags: [...request.disclosed_review_flags].sort(),
  });
}

/**
 * The wire seam (slice A6-2, spec `kit/DRAFT-SPEC-A6-1.v3.md` §2.4): the ONE
 * place a `"unsure"` answer can stop being `"unsure"` before either fact
 * mapper reads it — called as the first line of both `mapDisclosedReviewFlags`
 * and `mapOracleFactsToApplicantFacts`. For every fact whose question in
 * `QUESTIONS` declares `notSure: { mode: "conservative", conservativeValue }`,
 * an `"unsure"` answer here is replaced with that value; every other answer,
 * including every `"unsure"` on a `mode: "human-review"` question, passes
 * through unchanged. Slice A6-2 gives this function its seven non-empty
 * substitutions. A plain `function` (hoisted), so its
 * physical position in the file does not shift either call site's line
 * numbers.
 */
export function resolveConservativeAnswers(facts: OracleFacts): OracleFacts {
  let resolved: OracleFacts | undefined;
  for (const [questionId, value] of Object.entries(facts)) {
    if (value !== "unsure") continue;
    const notSure = QUESTIONS[questionId]?.notSure;
    if (notSure?.mode !== "conservative") continue;
    if (resolved === undefined) resolved = { ...facts };
    resolved[questionId] = notSure.conservativeValue;
  }
  return resolved ?? facts;
}
