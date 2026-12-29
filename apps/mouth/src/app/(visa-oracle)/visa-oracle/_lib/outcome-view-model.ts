/**
 * Presentation-only contract for Visa Oracle.
 *
 * The deterministic engine owns state, candidate membership and ordering.
 * This module deliberately contains no evaluator and no rule logic: adapters
 * may translate a verified backend response (or an explicit preview fixture)
 * into this shape, while presentational components render it without knowing
 * where it came from.
 */

import type { CategoryKey } from "./tree";

export type OutcomeState =
  | "SUPPORTED_CANDIDATES"
  | "NEEDS_INPUT"
  | "HUMAN_REVIEW_REQUIRED"
  | "NO_SUPPORTED_PATH"
  | "TEMPORARILY_UNAVAILABLE";

/** Makes a real engine decision visibly distinguishable from local safety
 * abstentions, transport failures, public shadow verification and developer
 * previews. Every non-ENGINE origin must carry zero candidates. */
export type OutcomeOrigin =
  | { provenance: "ENGINE"; assessment: OutcomeAssessment }
  | {
      provenance: "CLIENT_GUARD" | "NETWORK_FAILURE" | "SHADOW" | "PREVIEW";
      assessment: null;
    };

/** Copy supplied by the adapter, kept co-first-class for EN and ID. */
export interface LocalizedText {
  en: string;
  id: string;
}

export type SourceFreshness = "CURRENT" | "STALE" | "UNKNOWN";

export interface OutcomeSource {
  id: string;
  /** Set only after resolving a PAGE locator for one cited catalogue code. */
  cataloguePageCode?: string;
  title: string;
  publisher: string;
  url: string;
  authority: string;
  /** A decisive source must be primary. Secondary context may be displayed
   * but must never support a recommendation. */
  primary: boolean;
  effectiveAtIso: string;
  observedAtIso: string;
  freshness: SourceFreshness;
}

/** A stable reason code plus display copy and joinable source references. */
export interface OutcomeReason {
  code: string;
  message: LocalizedText;
  sourceIds: readonly string[];
}

export interface InterviewAssumption {
  id: string;
  questionId: string;
  message?: LocalizedText;
  assumedValue?: LocalizedText;
  editable: boolean;
}

export interface OutcomeMissingInput extends OutcomeReason {
  /** Present when the missing engine fact maps to a question the interview
   * can reopen. Omitted facts require a human handoff instead of a fake field. */
  questionId?: string;
  /**
   * `true` when `questionId` names a question this interview has NOT yet
   * asked (added 2026-09-06). The two cases must not be conflated in the
   * UI: an ALREADY-ASKED question is reopened by truncating history back to
   * it (destructive — every answer after it is discarded), while a
   * never-asked one is APPENDED to the interview and nothing is lost. Only
   * ever set alongside `questionId`.
   */
  followUp?: true;
}

export type LegalSupportStatus =
  "SUPPORTED" | "CONDITIONAL" | "NOT_SUPPORTED" | "UNKNOWN";

export type OperationalAvailabilityStatus =
  "AVAILABLE" | "TEMPORARILY_UNAVAILABLE" | "UNKNOWN";

export type ServiceAvailabilityStatus =
  "AVAILABLE" | "CONTACT_REQUIRED" | "NOT_OFFERED" | "UNKNOWN";

export interface OutcomeStatusAxis<Status extends string> {
  status: Status;
  reasons: readonly OutcomeReason[];
}

export type OutcomePrice =
  | {
      status: "AVAILABLE";
      currency: "IDR";
      /** Whole IDR amount returned by PricingTool. */
      amount: number;
      allInclusive: true;
      quotedAtIso: string;
      validUntilIso?: string;
    }
  | {
      status: "CONTACT_REQUIRED" | "UNAVAILABLE";
      message: LocalizedText;
    };

export type OutcomeTimeline =
  | {
      status: "AVAILABLE";
      /** Assessment clock used to derive the two calendar dates. */
      basisDateIso: string;
      earliestDateIso: string;
      latestDateIso: string;
      /** Bali Zero's typical window in Indonesian working days; absent from an older backend. */
      workingDaysMin?: number;
      workingDaysMax?: number;
    }
  | {
      status: "CONTACT_REQUIRED" | "UNAVAILABLE";
      /** Optional: the renderer owns the pending-timeline sentence. */
      message?: LocalizedText;
    };

export interface OutcomeDocument {
  id: string;
  label: LocalizedText;
  status: "REQUIRED" | "CONDITIONAL" | "UNKNOWN";
  sourceIds: readonly string[];
}

export interface OutcomeCandidate {
  initialStay?: import("./stay-details").InitialStay;
  id: string;
  code: string;
  rank: number;
  name: LocalizedText;
  tagline?: LocalizedText;
  /** Show the conditional C12 guidance only for compatible structured terms. */
  c12Extension?: boolean;
  /** Clarifies the scope of a verified quote, without changing its amount. */
  priceScope?: LocalizedText;
  /** These three axes must never be collapsed into one badge. */
  legal: OutcomeStatusAxis<LegalSupportStatus>;
  operational: OutcomeStatusAxis<OperationalAvailabilityStatus>;
  service: OutcomeStatusAxis<ServiceAvailabilityStatus>;
  decisionReasons: readonly OutcomeReason[];
  /** Candidate-scoped advisory, not a condition of the verdict, not verified by the team. */
  notes?: readonly OutcomeReason[];
  timeline: OutcomeTimeline;
  price: OutcomePrice;
  /** Present only when the engine priced a stay-permit duration (seq-26). */
  duration?: OutcomeDuration;
  documents: readonly OutcomeDocument[];
  /** Curated EN/ID sentences for what this permit does not allow (PR-20). */
  prohibitedActivities: readonly LocalizedText[];
}

export interface OutcomeDuration {
  selectedDays: number;
  options: readonly {
    days: number;
    amountIdr: number | null;
    selected: boolean;
  }[];
  extensionRequired: boolean;
  /** Verified renewal line from the signed pack's extension policy (PR-7). */
  renewal?: LocalizedText;
  /** Continuation note when the applicant's requested stay_days exceed the first permit (PR-7). */
  longerStay?: LocalizedText;
}

export interface OutcomeStep {
  id: string;
  title: LocalizedText;
  body?: LocalizedText;
}

/** Three steps, or two when one (the open door) has nothing to point at. */
export type OutcomeNextSteps =
  | readonly [OutcomeStep, OutcomeStep, OutcomeStep]
  | readonly [OutcomeStep, OutcomeStep];

export interface OutcomeAssessment {
  publicId?: string;
  effectiveAtIso: string;
  observedAtIso: string;
  evaluatedAtIso: string;
  displayUntilMs?: number;
  ruleset?: {
    id: string;
    version: string;
    sequence: number;
    digest?: string;
  };
}

interface OutcomeBase {
  state: OutcomeState;
  pathsRemaining: number;
  assumptions: readonly InterviewAssumption[];
  sources: readonly OutcomeSource[];
  nextSteps: OutcomeNextSteps;
  /**
   * `Decision.notices` (backend `models.py:1471`) rendered as named
   * conditions attached to whatever verdict this outcome already carries.
   * Unlike `reviewReasons`/`noPathReasons`, `notices` carries no backend
   * state constraint (PLAN VISA-ORACLE-DW-20260919 §1.6) — it can be
   * non-empty on any of the four identity-required states, so it lives here
   * rather than on one discriminated member below. Always `[]` for the
   * non-ENGINE origins and for `TEMPORARILY_UNAVAILABLE`, since no
   * evaluation occurs on either path.
   */
  conditions: readonly OutcomeReason[];
}

export type SupportedCandidatesOutcome = OutcomeBase &
  OutcomeOrigin & {
    state: "SUPPORTED_CANDIDATES";
    /** Verification needed for a family route alongside a separate C1. */
    familyCheck?: LocalizedText;
    candidates: readonly [OutcomeCandidate, ...OutcomeCandidate[]];
  };

export type NeedsInputOutcome = OutcomeBase &
  OutcomeOrigin & {
    state: "NEEDS_INPUT";
    candidates: readonly [];
    /** Preserve every engine path above the single question we can act on now. */
    missingInputs: readonly [OutcomeMissingInput, ...OutcomeMissingInput[]];
    nextInput?: OutcomeMissingInput & { why?: LocalizedText };
  };

export type HumanReviewOutcome = OutcomeBase &
  OutcomeOrigin & {
    state: "HUMAN_REVIEW_REQUIRED";
    candidates: readonly [];
    reviewReasons: readonly [OutcomeReason, ...OutcomeReason[]];
  };

export interface NoSupportedPathAlternative {
  /** The interview tile this door belongs to. */
  category: CategoryKey;
  /**
   * The product the signed pack supports behind this door, by code, plus the
   * pack's own name for it. NEVER an adapter's opinion: every code rendered
   * here is one a replay of the signed pack returned for this applicant's own
   * stated facts (`_lib/fixtures/no-path-doors.replay.json`). Optional
   * because a door may still name a category alone.
   */
  productCode?: string;
  productName?: LocalizedText;
  message?: LocalizedText;
  /**
   * `false` when nothing the visitor can answer today opens this door — a
   * fact about the world has to change first (turning 55). Rendered as a
   * sentence and never as a button, because the button would restart an
   * interview that ends in exactly the same place.
   */
  actionable?: boolean;
}

export type NoSupportedPathOutcome = OutcomeBase &
  OutcomeOrigin & {
    state: "NO_SUPPORTED_PATH";
    candidates: readonly [];
    noPathReasons: readonly [OutcomeReason, ...OutcomeReason[]];
    alternatives: readonly NoSupportedPathAlternative[];
  };

export type TemporarilyUnavailableOutcome = OutcomeBase &
  OutcomeOrigin & {
    state: "TEMPORARILY_UNAVAILABLE";
    candidates: readonly [];
    outage: {
      code: string;
      message: LocalizedText;
      retryable: boolean;
    };
  };

export type OutcomeViewModel =
  | SupportedCandidatesOutcome
  | NeedsInputOutcome
  | HumanReviewOutcome
  | NoSupportedPathOutcome
  | TemporarilyUnavailableOutcome;

export function localized(text: LocalizedText, language: "en" | "id"): string {
  return text[language];
}
