/**
 * Visa Oracle v2 — interview state machine.
 *
 * A pure reducer (`flowReducer`) plus a thin `useOracleFlow` hook wrapping
 * it in `useReducer`. History is a real stack (spec item 35 / GOV.UK
 * "mandatory Back link, real history") so Back and the confirmation card's
 * "Edit" both fall out of the same mechanism: truncate the stack.
 */
"use client";

import { useCallback, useEffect, useMemo, useReducer } from "react";
import {
  CATEGORY_KEYS,
  QUESTIONS,
  REVIEW_GATE_ITEMS,
  baliCalendarDate,
  daysRemaining,
  hasFamilySponsorPermitConflict,
  parseIsoDateUtc,
  type CategoryKey,
  isLocallyPaidBusinessVisit,
  isPreinvestmentBusinessVisit,
  type OracleFacts,
} from "./tree";
import type { InterviewAssumption } from "./outcome-view-model";
import { canonicalCountryCodes } from "./countries";
import {
  E28A_PAID_UP_CAPITAL_THRESHOLD_IDR,
  E28A_OWN_SHAREHOLDING_THRESHOLD_IDR,
} from "./investment-thresholds";
import { parseWholeNumberInput } from "./whole-number-input";

export type Language = "en" | "id";

export type OracleNode =
  | { kind: "framing" }
  | { kind: "question"; questionId: string }
  | { kind: "confirmation" }
  | { kind: "verdict" };

export interface FlowState {
  history: OracleNode[];
  /** Set only on an accepted live confirmation. Never part of a draft. */
  confirmedAt?: number;
  facts: OracleFacts;
  /** Trip answers supplied on the business visit and still ahead of the work interview. */
  carriedWorkAnswers?: OracleFacts;
  language: Language;
  /**
   * Identifies the current INTERVIEW ATTEMPT — a counter bumped ONLY by
   * `resetFlow` below, never by any other action. Every action that returns
   * the user to "verdict" via history-truncation (REVIEW_ANSWERS,
   * SELECT_CATEGORY's happy path, and whatever gets added next) leaves
   * `attempt` untouched by construction: none of them call
   * `resetFlow`/`initialFlowState`, so there is nothing to enumerate and
   * nothing for a future action to accidentally break. Only a TRUE reset —
   * full history + facts wipe, back to "framing" — is a new attempt, and
   * `resetFlow` is the one place that happens. Added 2026-07-27 to dedupe a
   * SHADOW-only fire-and-forget POST; OracleShell's evaluation effect now
   * keys its request-lease cache on `attempt` for every engine mode
   * (SHADOW, internal preview, and the rendered REAL verdict alike), not
   * SHADOW specifically — the response is awaited and rendered today, no
   * longer fired-and-forgotten.
   */
  attempt: number;
  /**
   * Set when `flowReducer` refused to record an ANSWER because it
   * contradicts an already-known fact (see
   * `channelConflictsWithOnshoreIntent` below) — never derived from the
   * conflicting facts, never silently dropped. The UI reads this to show a
   * "these two answers disagree" message and lets the user correct either
   * one themselves; the interface never guesses which side is right.
   * Cleared by every action except the conflicting ANSWER itself, so it can
   * never outlive the screen that produced it.
   */
  blockedAnswer: BlockedAnswer | null;
  /**
   * The question id pushed onto the interview by `ASK_FOLLOW_UP` and not
   * yet answered. Its answer needs a fresh review before submission.
   */
  pendingFollowUp: string | null;
}

export function isMinor(birthDate: string | undefined, today: Date): boolean {
  // Unknown answers stay on the engine's NEEDS_INPUT path.
  if (!birthDate || birthDate === "unsure") return false;
  const age = ageYearsAt(birthDate, today);
  // A contradictory date cannot establish that the visitor is an adult.
  return age === null || age < 18;
}

/**
 * The age below which the two retirement products (E33E / E33F) exclude an
 * applicant — `hf.e33e.age-below-55` / `hf.e33f.age-below-55`, `derived.
 * age_years lt 55`. Client-side copy of a pack constant: flow.test.ts pins it
 * to the newest signed pack so it cannot drift silently.
 */
export const RETIREMENT_MIN_AGE = 55;

/**
 * Whole years of age at `today`, computed exactly like the engine's
 * `derived.age_years` (Bali dates, birthday-inclusive; a 29 February birthday
 * falls on 1 March in a non-leap year). `null` when the date is unusable or
 * lies in the future — the engine turns those UNKNOWN, so the notice stays
 * silent and the pack decides.
 */
export function ageYearsAt(birthDate: string | undefined, today: Date) {
  if (!birthDate) return null;
  const birthMs = parseIsoDateUtc(birthDate);
  const date = baliCalendarDate(today);
  if (birthMs === null || !date || birthMs > date.getTime()) return null;
  const birth = new Date(birthMs);
  const ty = date.getUTCFullYear();
  const tm = date.getUTCMonth();
  const td = date.getUTCDate();
  const beforeBirthday =
    tm < birth.getUTCMonth() ||
    (tm === birth.getUTCMonth() && td < birth.getUTCDate());
  return ty - birth.getUTCFullYear() - (beforeBirthday ? 1 : 0);
}

/** The day the person turns `RETIREMENT_MIN_AGE` (UTC; 29 Feb -> 1 March when
 * that year is not a leap year, as in the engine's age rule). */
export function retirementAgeDate(birthDate: string): Date | null {
  const birthMs = parseIsoDateUtc(birthDate);
  if (birthMs === null) return null;
  const birth = new Date(birthMs);
  const year = birth.getUTCFullYear() + RETIREMENT_MIN_AGE;
  const month = birth.getUTCMonth();
  const day = birth.getUTCDate();
  const exists = new Date(Date.UTC(year, month, day));
  return exists.getUTCMonth() === month
    ? exists
    : new Date(Date.UTC(year, month + 1, 1));
}

/** True when the retirement-age notice applies: retirement tile chosen and a
 * usable date of birth puts the applicant below `RETIREMENT_MIN_AGE`. */
export function shouldShowRetirementAgeNotice(
  facts: OracleFacts,
  today: Date,
): boolean {
  if (facts.category !== "retirement") return false;
  const age = ageYearsAt(facts.birth_date, today);
  return age !== null && age < RETIREMENT_MIN_AGE;
}

/** The `{{date}}` the notice copy interpolates. */
export function retirementAgeNoticeDate(
  facts: OracleFacts,
  language: Language,
): string {
  const date = facts.birth_date ? retirementAgeDate(facts.birth_date) : null;
  if (!date) return "";
  return new Intl.DateTimeFormat(language === "id" ? "id-ID" : "en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}

/** See `FlowState.blockedAnswer`. */
export interface BlockedAnswer {
  questionId: string;
  conflictsWithQuestionId: string;
}

export const INTERVIEW_SNAPSHOT_SCHEMA_VERSION = 1 as const;

/**
 * Language-neutral, JSON-serializable resume payload. Storage, TTL and any
 * encryption policy belong to the integration layer; the flow only owns a
 * versioned representation and deterministic, pruning-aware restoration.
 */
export interface InterviewSnapshot {
  schemaVersion: typeof INTERVIEW_SNAPSHOT_SCHEMA_VERSION;
  attempt: number;
  history: readonly OracleNode[];
  facts: Readonly<OracleFacts>;
  carriedWorkAnswers?: Readonly<OracleFacts>;
  updatedAtIso: string;
}

export interface UseOracleFlowOptions {
  initialLanguage?: Language;
  /** May come from untrusted browser storage; invalid snapshots fail closed
   * to a fresh interview. */
  initialSnapshot?: unknown;
  onSnapshot?: (snapshot: InterviewSnapshot) => void;
  /** Clock injection for deterministic tests and storage adapters. */
  snapshotNow?: () => Date;
  /** One clock for all date-sensitive decisions made during hydration. */
  restoreToday?: Date;
}

type VisitFacts = Pick<InterviewSnapshot, "history" | "attempt" | "facts">;

export type FlowAction =
  | { type: "ANSWER"; questionId: string; value: string; today?: Date }
  | { type: "SKIP"; questionId: string; today?: Date }
  /** Leaves a non-question screen (framing's "Start", confirmation's "See
   * my options") without recording a fact — both are plain forward moves
   * through `computeNextNode`, never an answer. */
  | { type: "ADVANCE"; today?: Date }
  | { type: "BACK" }
  | { type: "EDIT"; questionId: string }
  | {
      type: "REVISE_STAY";
      value: string;
      previous: VisitFacts;
      today?: Date;
    }
  | {
      type: "UNDO_REVISION";
      previous: FlowState;
      capturedAt: number;
      today?: Date;
    }
  /**
   * The NEEDS_INPUT follow-up (2026-09-06): the engine named a fact whose
   * question exists in `QUESTIONS` but was never asked on this walk, so the
   * interview ASKS it — appending the node, keeping every answer already
   * given. Deliberately NOT routed through `EDIT`: `EDIT` truncates history
   * back to its target and `pruneFacts` then discards everything after it,
   * which for a never-asked target means `resetFlow` — the whole interview
   * thrown away to collect one fact. Append, never truncate.
   */
  | { type: "ASK_FOLLOW_UP"; questionId: string }
  /** Finding #15 (adversarial review 2026-07-17): "what instead" is never
   * a dead end — jumps back to the category question and immediately
   * re-answers it with the chosen alternative, re-deriving the forward
   * path from there (same mechanism as EDIT + ANSWER composed). */
  | { type: "SELECT_CATEGORY"; category: string; today?: Date }
  /** Jumps back to the confirmation screen without discarding any facts
   * ahead of it — the verdict screen's "Edit answers" link. */
  | { type: "REVIEW_ANSWERS" }
  | { type: "RESTART" }
  | { type: "SET_LANGUAGE"; language: Language };

export function initialFlowState(
  language: Language = "en",
  attempt = 0,
): FlowState {
  return {
    history: [{ kind: "framing" }],
    facts: {},
    language,
    attempt,
    blockedAnswer: null,
    pendingFollowUp: null,
  };
}

export function createInterviewSnapshot(
  state: Pick<
    FlowState,
    "attempt" | "history" | "facts" | "carriedWorkAnswers"
  >,
  now: Date = new Date(),
): InterviewSnapshot {
  return {
    schemaVersion: INTERVIEW_SNAPSHOT_SCHEMA_VERSION,
    attempt: state.attempt,
    history: state.history.map((node) => ({ ...node })),
    facts: { ...state.facts },
    ...(state.carriedWorkAnswers && {
      carriedWorkAnswers: { ...state.carriedWorkAnswers },
    }),
    updatedAtIso: now.toISOString(),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isOracleNode(value: unknown): value is OracleNode {
  if (!isRecord(value) || typeof value.kind !== "string") return false;
  if (
    value.kind === "framing" ||
    value.kind === "confirmation" ||
    value.kind === "verdict"
  ) {
    return Object.keys(value).length === 1;
  }
  return (
    value.kind === "question" &&
    typeof value.questionId === "string" &&
    Object.prototype.hasOwnProperty.call(QUESTIONS, value.questionId)
  );
}

function isValidFactValue(questionId: string, value: string): boolean {
  const question = QUESTIONS[questionId];
  if (!question || value.length === 0 || value.length > 256) return false;
  if (value === "unsure") {
    return (
      question.notSure !== undefined ||
      question.options.some((option) => option.key === value)
    );
  }
  if (question.kind === "date") return parseIsoDateUtc(value) !== null;
  if (question.kind === "country-codes") {
    const codes = value.split(",");
    return (
      question.codeInput !== undefined &&
      canonicalCountryCodes(codes, question.codeInput.multiple) === value &&
      codes.length <= (question.codeInput.maxSelections ?? 1)
    );
  }
  if (question.kind === "status-code") {
    return (
      value.length <= (question.codeInput?.maxLength ?? 32) &&
      /^[A-Z][A-Z0-9-]*$/.test(value)
    );
  }
  if (question.kind === "number") {
    const parsed = Number(value);
    return (
      question.numberInput !== undefined &&
      /^\d+$/.test(value) &&
      Number.isSafeInteger(parsed) &&
      parsed >= question.numberInput.min &&
      parsed <= question.numberInput.max &&
      (parsed - question.numberInput.min) % question.numberInput.step === 0
    );
  }
  if (question.kind === "review-gate") {
    const items = value.split(",").filter(Boolean);
    if (items.length === 0 || new Set(items).size !== items.length)
      return false;
    if (items.includes("none") && items.length !== 1) return false;
    return items.every((item) =>
      (REVIEW_GATE_ITEMS as readonly string[]).includes(item),
    );
  }
  return question.options.some((option) => option.key === value);
}

function validRecordedAnswer(
  id: string,
  value: string | undefined,
  at: Date,
): value is string {
  return (
    value !== undefined &&
    isValidFactValue(id, value) &&
    (value === "unsure" ||
      !QUESTIONS[id].dateInput?.maxToday ||
      ageYearsAt(value, at) !== null)
  );
}

/**
 * Hydrate by replaying the saved path, not by trusting its history/facts.
 * Any impossible node, invalid answer, or branch whose real graph has since
 * changed (e.g. a live deploy between save and resume) is truncated at the
 * last valid frontier; descendants are discarded by construction. Completely
 * malformed payloads return `null`.
 *
 * Validate answers against the day they were recorded, then follow today's
 * Bali route. A birthday or permit expiry can change the next question. Keep
 * the valid prefix and ask at that first divergence. A historical replay can
 * pass its own clock. The persistence adapter owns the lifetime of a draft.
 */
export function restoreInterviewSnapshot(
  value: unknown,
  language: Language = "en",
  today: Date = new Date(),
): FlowState | null {
  if (!isRecord(value)) return null;
  if (value.schemaVersion !== INTERVIEW_SNAPSHOT_SCHEMA_VERSION) return null;
  if (
    typeof value.attempt !== "number" ||
    !Number.isSafeInteger(value.attempt) ||
    value.attempt < 0
  ) {
    return null;
  }
  if (typeof value.updatedAtIso !== "string") return null;
  const savedAt = new Date(value.updatedAtIso);
  if (
    !Number.isFinite(savedAt.getTime()) ||
    !Number.isFinite(today.getTime()) ||
    savedAt > today
  ) {
    return null;
  }
  if (
    !Array.isArray(value.history) ||
    value.history.length === 0 ||
    value.history.length > 64 ||
    !value.history.every(isOracleNode) ||
    value.history[0].kind !== "framing"
  ) {
    return null;
  }
  if (!isRecord(value.facts)) return null;

  const savedFacts: OracleFacts = {};
  for (const [questionId, factValue] of Object.entries(value.facts)) {
    if (
      typeof factValue !== "string" ||
      !Object.prototype.hasOwnProperty.call(QUESTIONS, questionId)
    ) {
      return null;
    }
    savedFacts[questionId] = factValue;
  }

  const itinerary = recordedWorkItinerary(value.history, savedFacts);
  const dayChanged =
    baliCalendarDate(savedAt)?.getTime() !== baliCalendarDate(today)?.getTime();
  const history: OracleNode[] = [{ kind: "framing" }];
  let matched = true;
  let facts: OracleFacts = {};
  for (let index = 1; index < value.history.length; index += 1) {
    const current = history[history.length - 1];
    if (current.kind === "verdict") break;
    if (current.kind === "question") {
      const answer = savedFacts[current.questionId];
      if (!validRecordedAnswer(current.questionId, answer, savedAt)) {
        break;
      }
      // Defense-in-depth: a snapshot saved before this guard existed (or
      // tampered with in storage) could hold a self-contradictory
      // wants_onshore_conversion/application_channel pair. Treat it exactly
      // like any other impossible answer — truncate at this frontier rather
      // than resume into a state the live interview could never produce.
      if (conflictingQuestionId(current.questionId, answer, facts)) {
        break;
      }
      facts = { ...facts, [current.questionId]: answer };
    }
    const routeFacts = workRouteFacts(facts, itinerary);
    const expected = computeNextNode(current, routeFacts, today);
    const savedNext = value.history[index];
    history.push(expected);
    // Midnight can change the next question. Keep the shared prefix, but
    // never legitimise a step that was unreachable when the draft was saved.
    matched =
      sameNode(expected, savedNext) &&
      (!dayChanged ||
        sameNode(computeNextNode(current, routeFacts, savedAt), savedNext));
    if (!matched) break;
  }

  const current = history[history.length - 1];
  matched = matched && history.length === value.history.length;
  // Unlike a first-time question, an optional work itinerary node is reached
  // only with an earlier answer. Keep that answer when resuming Back or Edit.
  if (matched && current.kind === "question" && itinerary[current.questionId]) {
    facts[current.questionId] = itinerary[current.questionId];
  }
  const pending = portableWorkAnswers(value.carriedWorkAnswers, facts);
  for (const id of Object.keys(pending)) {
    if (pending[id] !== savedFacts[id]) delete pending[id];
  }
  const carried = matched
    ? futureWorkAnswers(pending, facts, current, today)
    : {};
  return {
    history,
    facts: { ...carried, ...pruneFacts(facts, history) },
    ...(Object.keys(carried).length && { carriedWorkAnswers: carried }),
    language,
    attempt: value.attempt,
    blockedAnswer: null,
    // A snapshot is replayed through `computeNextNode`, which stops at the
    // verdict — so a follow-up node saved AFTER the verdict is never
    // restored and its fact is pruned with it. That is fail-closed on
    // purpose. A stored path cannot establish which supplements the engine
    // requested. The browser asks for confirmation of this verified prefix.
    pendingFollowUp: null,
  };
}

/**
 * The reducer's ONE reset primitive: a full wipe back to
 * `initialFlowState`, with `attempt` incremented so every consumer that
 * needs to know "is this a genuinely new interview" (OracleShell's
 * evaluation-lease cache key, which now covers every engine mode — SHADOW,
 * internal preview and the rendered REAL verdict — not just SHADOW) can
 * key off `state.attempt` instead of enumerating which actions perform a
 * reset. Called from RESTART and the EDIT / SELECT_CATEGORY defensive
 * fallbacks below — all discard the ENTIRE interview (facts + history),
 * which is exactly what makes them resets rather than ordinary
 * forward/backward navigation.
 */
function resetFlow(state: FlowState): FlowState {
  return initialFlowState(state.language, state.attempt + 1);
}

function sameNode(a: OracleNode, b: OracleNode): boolean {
  if (a.kind !== b.kind) return false;
  if (a.kind === "question" && b.kind === "question")
    return a.questionId === b.questionId;
  return true;
}

/** `application_channel` values that only exist while the applicant stays
 * in Indonesia through the whole process — a status-bridging permit exists
 * solely to cover someone already onshore whose conversion is pending
 * (created by Permenkumham 11/2024, inserting Ps. 80(3)(f), 80(4)(d), 86A,
 * 94A, 94B into Permenkumham 22/2023 — the bridging articles are
 * unaffected by the later Permen Imipas 3/2025 partial revocation, which
 * touches only Ps. 43/45/52/53/54/55; see
 * `research/visa/2026-07-24-w2-factbase-bridging.md:21,37`); an onshore
 * conversion is, by definition, done without leaving. `OFFSHORE` is the
 * only channel that requires leaving. */
const ONSHORE_APPLICATION_CHANNELS = new Set([
  "ONSHORE_CONVERSION",
  "STATUS_BRIDGING",
]);

/**
 * `wants_onshore_conversion` and `application_channel` ask the SAME
 * real-world question — will this proceed while the applicant stays in
 * Indonesia? — from two different angles: a plain yes/no, and a
 * closed-enum channel pick. Neither is ever derived from the other here:
 * `why.wants_onshore_conversion` (i18n.ts) promises the boolean is "sent
 * without choosing a conversion path", and `why.application_channel`
 * promises the channel is "sent unchanged ... the interface never assigns
 * a channel from your dates". This only recognizes when the two answers
 * can never both be true, so `flowReducer` can refuse to record the second
 * one instead of sending a self-contradictory pair.
 *
 * This is the exact pairing that, left unchecked, let a `false` answer
 * here disarm the safety-critical hard filter
 * `hf.d12-onshore-conversion-excluded` (which reads only
 * `process.wants_onshore_conversion`) while `ONSHORE_CONVERSION` sat
 * unread by every rule in the pack — D12 ("Visit Visa Pre-Investment —
 * Multiple Entry", `names.en` in rulepack-prod-012.source.json:1583-1586;
 * NOT the pricing-catalog `item_key` "D12 Business Investigation (1
 * Year)" at line 1622, a price-list label, not the product's regulatory
 * identity) got recommended as if the applicant were applying from
 * offshore.
 *
 * "unsure" on either side is never a disagreement — it is the tri-state
 * safety net the engine already relies on (NEEDS_INPUT) — so it is
 * deliberately excluded here, as is an as-yet-unanswered
 * `wantsOnshoreConversion`.
 *
 * LIMITATION — this is a browser-side courtesy, not an API boundary.
 * `ApplicantFactsData` in `models.py` has no cross-field validator between
 * `process.application_channel` and `process.wants_onshore_conversion`
 * (verified by reading the model: no `model_validator` sits on that
 * class), so a request built outside this interview can still POST the
 * exact contradictory pair straight to `/api/visa-oracle/evaluate` and
 * have it accepted. This guard improves the honest interview user's
 * experience; it closes nothing at the API.
 *
 * The rulepack-side gap — `hf.d12-onshore-conversion-excluded` reads only
 * `process.wants_onshore_conversion` — is real, but the correct fix for
 * it is NOT yet determined (as of 2026-08-23; under adjudication whether
 * D12's affected eligibility rule is missing a conjunct its siblings
 * correctly carry, or its siblings wrongly carry one D12 was never
 * supposed to gate on). Do not read this guard's existence as evidence
 * that gap is closed, and do not assume any specific rulepack edit is
 * already agreed — the mechanism is undetermined, not merely unlanded.
 * Any such fix is out of this PR's scope (apps/mouth only) regardless.
 */
export function conflictingQuestionId(
  questionId: string,
  value: string,
  facts: OracleFacts,
): string | null {
  if (
    questionId === "application_channel" &&
    channelConflictsWithOnshoreIntent(facts.wants_onshore_conversion, value)
  )
    return "wants_onshore_conversion";
  if (
    questionId === "investment_sponsoring_company_confirmed" &&
    value === "yes" &&
    facts.sponsor_category === "NONE"
  )
    return "sponsor_category";
  return null;
}

export function channelConflictsWithOnshoreIntent(
  wantsOnshoreConversion: string | undefined,
  applicationChannel: string,
): boolean {
  if (
    wantsOnshoreConversion === undefined ||
    wantsOnshoreConversion === "unsure" ||
    applicationChannel === "unsure"
  ) {
    return false;
  }
  const channelIsOnshore = ONSHORE_APPLICATION_CHANNELS.has(applicationChannel);
  return (wantsOnshoreConversion === "yes") !== channelIsOnshore;
}

/**
 * Gate for the `renewal_paid` question (F4, 2026-08-24): asked only when
 * the applicant holds a stay permit (`holds_stay_permit === "yes"`, the
 * only route that reaches `stay_permit_code`) AND `permit_expiry` is
 * either KNOWN-and-in-the-past or itself UNKNOWN — a known-current permit
 * skips it. Reuses `daysRemaining` (tree.ts) so "in the past" and "unknown"
 * share the exact same parsing/validity rules the rest of the interview
 * already relies on: an invalid/missing/"unsure" `permit_expiry` yields
 * `null`, which this treats as unknown (ask), never as current (skip).
 */
export function shouldAskRenewalPaid(
  facts: OracleFacts,
  today: Date = new Date(),
): boolean {
  if (facts.holds_stay_permit !== "yes") return false;
  const remaining = daysRemaining(facts.permit_expiry ?? "", today);
  return remaining === null || remaining < 0;
}

/**
 * The flow graph, pure function of the current node + facts so far. This
 * is the single source of truth for "what comes next" — used by the
 * reducer and by tests.
 */
export function computeNextNode(
  current: OracleNode,
  facts: OracleFacts,
  today: Date = new Date(),
): OracleNode {
  if (current.kind === "framing") {
    return { kind: "question", questionId: "in_indonesia" };
  }
  if (current.kind === "confirmation") {
    return { kind: "verdict" };
  }
  if (current.kind === "verdict") {
    return current;
  }

  switch (current.questionId) {
    case "in_indonesia": {
      // Fixed 2026-08-24 (Kimi refuter P0 finding on the D12
      // offshore-reachability gap, then re-fixed same day after a
      // team-lead funnel-cost review rejected the first version): before
      // the P0 fix, `"no"` skipped straight to `overstay_days`, so
      // `permit_expiry`/`holds_stay_permit`/`stay_permit_code`/
      // `current_status_code` were structurally unreachable for every
      // offshore applicant — D12's own target population, including the
      // exact person the owner's D12 ruling names (someone abroad holding
      // an unlapsed KITAS). #4695 fixed the codes on offer but never the
      // reachability of the gate itself.
      //
      // The FIRST fix mirrored the onshore chain unconditionally (ask
      // `permit_expiry` first, same as onshore) — team-lead measured that
      // as a flat 3-question cost added to EVERY offshore applicant of
      // EVERY product (~38), to serve exactly one product's rule (grepped
      // the live signed pack: no product other than D12 reads these facts
      // for an offshore applicant — the only other consumer, `BRIDGING`,
      // is itself onshore-only). This version instead asks
      // `holds_stay_permit` FIRST for offshore — a single gate question —
      // and only expands into the full `permit_expiry`/`stay_permit_code`
      // chain on "yes". A "no" answer converges straight to
      // `nationalities`: `fact-mapper.ts::mapCurrentStatusCode` derives
      // `immigration.current_status_code` directly from that "no" (the
      // synthesized `NO_STAY_PERMIT` sentinel — see its docstring and
      // `fact_registry.py`'s `_VISIT_CLASS_STATUS_CODES`), so the fact
      // still resolves definitely without a redundant extra question.
      // Onshore is completely unchanged — see the `permit_expiry` and
      // `holds_stay_permit` cases below for how the two orders coexist
      // without looping.
      //
      // D19 (owner ruling, Zero, 2026-09-16): every offshore route below
      // also skips `overstay_days` itself — you cannot overstay while
      // outside Indonesia — and lands on `nationalities` instead; see the
      // `holds_stay_permit`/`stay_permit_code`/`renewal_paid` cases below.
      return facts.in_indonesia === "yes"
        ? { kind: "question", questionId: "permit_expiry" }
        : { kind: "question", questionId: "holds_stay_permit" };
    }
    case "permit_expiry":
      // Onshore always arrives here FIRST (before `holds_stay_permit`,
      // the pre-existing order — deliberately not redesigned by this fix).
      // Offshore arrives here ONLY after `holds_stay_permit === "yes"`
      // (see that case below), so routing offshore straight to
      // `stay_permit_code` here — instead of back to `holds_stay_permit` —
      // is required to avoid an infinite loop, not an inconsistency.
      return facts.in_indonesia === "yes"
        ? { kind: "question", questionId: "holds_stay_permit" }
        : { kind: "question", questionId: "stay_permit_code" };
    case "holds_stay_permit": {
      if (facts.in_indonesia === "yes") {
        // Onshore: unchanged pre-existing behavior.
        return facts.holds_stay_permit === "yes"
          ? { kind: "question", questionId: "stay_permit_code" }
          : { kind: "question", questionId: "current_status_code" };
      }
      // Offshore: this is the gate question itself (asked before
      // `permit_expiry`, unlike onshore). "yes" still needs the real
      // code+expiry chain; "no" converges directly — see the
      // `fact-mapper.ts` comment above for why no further question is
      // needed to resolve the fact. D19: it converges to `nationalities`,
      // not `overstay_days` — offshore never shows that question at all.
      return facts.holds_stay_permit === "yes"
        ? { kind: "question", questionId: "permit_expiry" }
        : { kind: "question", questionId: "nationalities" };
    }
    case "stay_permit_code":
      // D19: offshore (only reachable here via `holds_stay_permit === "yes"`
      // above) skips `overstay_days` too, straight to `nationalities`.
      return shouldAskRenewalPaid(facts, today)
        ? { kind: "question", questionId: "renewal_paid" }
        : facts.in_indonesia === "yes"
          ? { kind: "question", questionId: "overstay_days" }
          : { kind: "question", questionId: "nationalities" };
    case "renewal_paid":
      // D19: same offshore/onshore split as `stay_permit_code` above.
      return facts.in_indonesia === "yes"
        ? { kind: "question", questionId: "overstay_days" }
        : { kind: "question", questionId: "nationalities" };
    case "current_status_code":
      // Onshore only (offshore's "no" branch never reaches this question —
      // see `holds_stay_permit` above), so `overstay_days` is unchanged here.
      return { kind: "question", questionId: "overstay_days" };
    case "overstay_days":
      // D19: the offshore branch below is no longer reached by any live
      // route into this case (every offshore transition above now skips
      // straight to `nationalities`) — kept only so a pre-D19 saved
      // snapshot that still holds an offshore `overstay_days` node replays
      // to the same next node it always did, instead of truncating.
      return facts.in_indonesia === "yes"
        ? { kind: "question", questionId: "wants_onshore_conversion" }
        : { kind: "question", questionId: "nationalities" };
    case "wants_onshore_conversion":
      // Two call sites since 2026-09-06. ONSHORE it is a spine question
      // (asked right after `overstay_days`, see that case above) and leads
      // into `application_channel`. OFFSHORE the spine skips it entirely
      // and the invest branch asks it as a CATEGORY question
      // (`getCategoryQuestionIds` below) — routing that occurrence to
      // `application_channel` would splice the applicant back into the
      // onshore spine mid-branch and re-ask questions they already passed.
      // Fall through to the category sequence instead.
      return facts.in_indonesia === "yes"
        ? { kind: "question", questionId: "application_channel" }
        : nextCategoryQuestion(current.questionId, facts);
    case "application_channel":
      return { kind: "question", questionId: "nationalities" };
    case "nationalities":
      return { kind: "question", questionId: "birth_date" };
    case "birth_date":
      return isMinor(facts.birth_date, today)
        ? { kind: "question", questionId: "guardian_consent" }
        : { kind: "question", questionId: "category" };
    case "guardian_consent":
      return { kind: "question", questionId: "category" };
    case "category":
      return { kind: "question", questionId: "trip_scope" };
    case "trip_scope": {
      // R2 (owner decision 2026-10-11): a retirement visitor below the
      // retirement age is told so right after the purpose answers. The
      // notice never decides — Continue (the only answer it records) goes on
      // to the unchanged retirement branch and the pack still rules.
      if (shouldShowRetirementAgeNotice(facts, today)) {
        return { kind: "question", questionId: "retirement_age_notice" };
      }
      const first = getCategoryQuestionIds(facts)[0] ?? "stay_days";
      return { kind: "question", questionId: first };
    }
    case "retirement_age_notice": {
      const first = getCategoryQuestionIds(facts)[0] ?? "stay_days";
      return { kind: "question", questionId: first };
    }
    case "review_gate":
      return { kind: "confirmation" };
    default:
      return nextCategoryQuestion(current.questionId, facts);
  }
}

/**
 * The step after `questionId` inside the current category's own sequence,
 * or `review_gate` when the sequence is finished (or does not contain the
 * question at all). Extracted from `computeNextNode`'s `default` arm so the
 * offshore `wants_onshore_conversion` occurrence — which the switch above
 * matches by id before ever reaching `default` — can reuse the identical
 * rule rather than a hand-copied one.
 */
function nextCategoryQuestion(
  questionId: string,
  facts: OracleFacts,
): OracleNode {
  const sequence = getCategoryQuestionIds(facts);
  const index = sequence.indexOf(questionId);
  if (index === -1 || index === sequence.length - 1) {
    return { kind: "question", questionId: "review_gate" };
  }
  return { kind: "question", questionId: sequence[index + 1] };
}

/**
 * W-VO-Q (mission SAETTA-VO3): the seq-21 sponsor qualification questions an
 * EMPLOYMENT-purpose branch asks right after `sponsor_category`. Each rule's
 * `sponsor.type` premise decides which answer asks which question
 * (`rulepack-prod-021.source.json`): GOVERNMENT → `el.e33a.government-
 * invitation` and `el.e23v.trade-office`, INDIVIDUAL → `el.e23u.diplomatic-
 * household`, NONE → `el.e33b.government-collaboration`. Every other answer
 * (EMPLOYER, EDUCATION, INVESTMENT, unsure, not yet answered) asks nothing:
 * no seq-21 EMPLOYMENT rule has that premise, so the answer could not move a
 * verdict. The purpose is the caller's to guarantee — only `work` and the
 * paid-activity arm of `other` map to EMPLOYMENT (`mapPurposes`).
 */
function employmentSponsorQualificationIds(
  facts: OracleFacts,
): readonly string[] {
  switch (facts.sponsor_category) {
    case "GOVERNMENT":
      return ["sponsor_government_invitation", "sponsor_trade_office"];
    case "INDIVIDUAL":
      return ["sponsor_diplomatic_household"];
    case "NONE":
      return ["sponsor_government_collaboration"];
    default:
      return [];
  }
}

/**
 * W-VO-Q: the seq-21 investment route questions (`el.e28b/c/d/f.*`) for an
 * INVESTMENT-purpose `invest` walk. Two are always asked:
 * `investment_establishes_company` and `investment_foreign_branch`. The
 * company answer then splits the rest, because both follow-ups are worded
 * against it: `investment_ikn_subsidiary` ("the company you are
 * establishing") only after a "yes", `investment_capital_market_only`
 * ("without establishing a company") only after a "no". The shared threshold
 * question follows only when a route on THIS sequence was answered "yes" — a
 * stale answer left behind by an edit is never read, because its route is no
 * longer listed.
 *
 * Every route rule is decided by an answer on every walk, never left for the
 * engine to ask: after a company "no" the IKN fact is KNOWN(false) by
 * `fact-mapper.ts` (none established, so no IKN subsidiary) — without that,
 * an applicant answering "no" everywhere ended NEEDS_INPUT on
 * `investment.ikn_subsidiary` + `investment.meets_published_threshold`,
 * measured on the seq-21 candidate. After a company "yes" the threshold
 * question is always asked; after a "no" the capital-market route is. The
 * signed E28D/E28F rules additionally read the proposed company role when a
 * foreign branch or subsidiary is selected. The PT PMA vehicle always asks for
 * that role. Some other routes ask it after a PT PMA commitment. Preserve the
 * first question in its original position when either route already asks it.
 */
function investmentRouteQuestionIds(
  facts: OracleFacts,
  precedingQuestions: readonly string[],
): readonly string[] {
  const routes = [
    "investment_establishes_company",
    "investment_foreign_branch",
    ...(facts.investment_establishes_company === "yes"
      ? ["investment_ikn_subsidiary"]
      : facts.investment_establishes_company === "no"
        ? ["investment_capital_market_only"]
        : []),
  ];
  const anyRouteYes = routes.some((id) => facts[id] === "yes");
  return [
    ...routes,
    ...(anyRouteYes ? ["investment_meets_threshold"] : []),
    ...(facts.investment_foreign_branch === "yes" &&
    !precedingQuestions.includes("investment_role")
      ? ["investment_role"]
      : []),
  ];
}

/** Once both E28A figures qualify, ask about that company's commitment to sponsor. */
function e28aShareholderQuestionIds(facts: OracleFacts): string[] {
  if (facts.investment_pt_pma !== "yes") return [];
  const hasQualifyingCapital =
    parseWholeNumberInput(
      facts.investment_paid_up_capital_idr ?? "",
      E28A_PAID_UP_CAPITAL_THRESHOLD_IDR,
      Number.MAX_SAFE_INTEGER,
    ) !== null;
  const hasQualifyingShares =
    parseWholeNumberInput(
      facts.investment_own_shareholding_idr ?? "",
      E28A_OWN_SHAREHOLDING_THRESHOLD_IDR,
      Number.MAX_SAFE_INTEGER,
    ) !== null;
  return [
    "investment_own_shareholding_idr",
    ...(hasQualifyingCapital && hasQualifyingShares
      ? ["investment_sponsoring_company_confirmed"]
      : []),
  ];
}

/**
 * `el.e28a.investment` and its two filters (`hf.e28a.paid-capital-below-min`
 * and, from seq-31, `hf.e28a.own-shareholding-below-min` — seq-20..30 carried
 * `hf.e28a.total-investment-below-min` in its place — both `on_unknown:
 * NEEDS_INPUT`) for a branch that is INVESTMENT-purpose but not the `pt_pma`
 * vehicle. The commitment question comes first: a "no" makes the E28A rule
 * DEFINITELY FALSE and the engine then asks for no figure (measured on seq-20
 * and seq-21); only a "yes" asks the capital and role questions the rule and
 * its filters read.
 */
function ptPmaCommitmentQuestionIds(facts: OracleFacts): readonly string[] {
  return [
    "investment_pt_pma",
    ...(facts.investment_pt_pma === "yes"
      ? [
          "investment_capital_idr",
          "investment_paid_up_capital_idr",
          ...e28aShareholderQuestionIds(facts),
          "investment_role",
        ]
      : []),
  ];
}

/**
 * The stay bound of the six `el.d12-*` rules (`intent.stay_days <= 360`): the
 * initial stay is up to 180 days, followed by at most one approved extension
 * of up to 180 days. The maximum continuous stay is 360 days. Read by the explorer
 * sequence below only to decide whether D12 can still answer the walk; a
 * second copy of a number the pack owns, so `flow.test.ts` pins it to the
 * rule in the highest-sequence pack on disk.
 */
export const D12_MAX_STAY_DAYS = 360;

/**
 * W-VO-Q item 7 (owner ruling 2026-09-14): the business visitor exploring
 * whether to invest or open a business (`business_activity = exploring`,
 * INVESTMENT purpose in `mapPurposes`). Asked instead of the meetings
 * sequence, and only the facts an INVESTMENT-purpose rule reads:
 *
 * - `business_sponsor_confirmed` — `el.c2.business`. D12-only sibling of
 *   `family_sponsor_confirmed` (Zero decision 2026-09-16): same engine fact
 *   (`family.sponsor_confirmed`, merged in fact-mapper.ts via
 *   `pairedBooleanFact`), company/guarantor wording instead of family
 *   wording — this branch's sponsor is a business, not a relative.
 * - `wants_onshore_conversion`, offshore only (onshore the spine already
 *   asked it) — `hf.d12-onshore-conversion-excluded`. With "no", `el.d12-*`
 *   names D12 for a stay inside its bound, whatever the sponsor answer.
 * - `stay_days`, then — only when the answers so far exclude D12 (a
 *   conversion "yes", or a stay beyond D12's own bound) — what the investor
 *   products read, or the engine would be left asking for facts this walk
 *   never offered: `sponsor_category` (`el.e33c.*` and its `hf.e33c`
 *   filter), the world-figure question on GOVERNMENT, the PT PMA commitment
 *   (`el.e28a.investment` — a "no" decides it without a figure) and, after a
 *   "yes", the capital and role questions its filters read, then the seq-21
 *   route questions (`investmentRouteQuestionIds`). Measured on seq-20 and
 *   seq-21: an explorer answering "no" to all of them ends NO_SUPPORTED_PATH
 *   on `D12_NOT_CONVERTIBLE`, never NEEDS_INPUT.
 *
 * Offshore explorers also report local pay and their entry pattern. The
 * visit rules use those answers to distinguish the single-entry C12 and
 * multiple-entry D12, and to exclude locally paid activity.
 */
function businessExplorerQuestionIds(facts: OracleFacts): readonly string[] {
  const staysBeyondD12 =
    facts.stay_days !== undefined &&
    Number(facts.stay_days) > D12_MAX_STAY_DAYS;
  const commitmentQuestions = ptPmaCommitmentQuestionIds(facts);
  const investorFacts =
    facts.wants_onshore_conversion === "yes" || staysBeyondD12
      ? [
          "sponsor_category",
          ...(facts.sponsor_category === "GOVERNMENT"
            ? ["sponsor_world_figure_invitation"]
            : []),
          ...commitmentQuestions,
          ...investmentRouteQuestionIds(facts, commitmentQuestions),
        ]
      : [];
  return [
    "business_activity",
    "business_sponsor_confirmed",
    ...(facts.in_indonesia === "no" ? ["wants_onshore_conversion"] : []),
    "stay_days",
    "work_indonesia_compensation",
    "entry_pattern",
    ...investorFacts,
  ];
}

const FIXED_CATEGORY_QUESTIONS: Record<CategoryKey, readonly string[]> = {
  tourism: ["stay_days", "entry_pattern"],
  business: [
    "business_activity",
    "work_indonesia_compensation",
    "stay_days",
    "entry_pattern",
  ],
  work: [
    "sponsor_category",
    "work_payer",
    "work_indonesia_compensation",
    "work_sponsor_confirmed",
    // `work_role` removed 2026-09-06 (owner ruling 6) — see the deletion
    // note where it used to sit in tree.ts.
    "stay_days",
  ],
  remote: [
    "sponsor_category",
    "remote_clients",
    "remote_compensation",
    // `work_payer` added 2026-09-06. It is the ONLY input to
    // `work.employer_is_indonesian_entity` (fact-mapper.ts's
    // `mapEmployerIsIndonesianEntity`), and `hf.e33g.indonesian-employer`
    // is `on_unknown: NEEDS_INPUT` — so before this, every remote-work
    // interview dead-ended on a fact it was never offered a way to answer.
    // NOT derived from `remote_employer_country` (asked next, and read by
    // no rule in the pack): "the employer's country is not ID" does not
    // entail "the employer is not an Indonesian entity" — an ID-registered
    // branch of a foreign group is both.
    "work_payer",
    "remote_employer_country",
    "remote_foreign_employment_agreement_confirmed",
    "remote_annual_income_usd",
    "remote_pt_pma",
    "stay_days",
  ],
  family: [],
  invest: [],
  retirement: [],
  second_home: [],
  study: [
    "sponsor_category",
    "study_level",
    "study_admission_confirmed",
    "study_sponsor_confirmed",
    "study_kek_campus",
    "study_formal_exchange",
    "stay_days",
  ],
  diaspora: [],
  // `other`'s real sequence is computed dynamically in
  // `getCategoryQuestionIds` (D3-2, PR-D3): a declared paid activity
  // branches to the employment facts instead of this fixed list. Kept here,
  // unreached, only so this Record stays total over `CategoryKey`.
  other: [
    "other_purpose",
    "other_paid_activity",
    "family_sponsor_confirmed",
    "stay_days",
    "entry_pattern",
  ],
};

function secondHomePropertyQuestionIds(facts: OracleFacts): readonly string[] {
  return [
    "secondhome_property_title",
    ...(facts.secondhome_property_title === "completed_strata"
      ? ["secondhome_property_value_usd"]
      : []),
  ];
}

/**
 * The behavioral question sequence for the selected interview category.
 * This is navigation only. It never interprets answers as eligibility and
 * never selects, orders, adds, or removes a visa candidate.
 */
export function getCategoryQuestionIds(facts: OracleFacts): readonly string[] {
  const category = facts.category as CategoryKey | undefined;
  if (!category || !CATEGORY_KEYS.includes(category)) return ["stay_days"];

  if (category === "invest") {
    const branch = facts.investment_vehicle;
    // D3-1 (owner ruling SHWEB-20260911): `property`/`bank_deposit` route to
    // Second Home (`mapPurposes` emits SECOND_HOME alone), and no E33 rule
    // reads `sponsor.type` or `family.sponsor_confirmed` — same reasoning as
    // the `second_home` tile's own branch below. Asking either question here
    // would only add review volume (an `unsure` answer trips `NOT_CERTAIN`)
    // for a fact no rule this route reaches ever consults.
    const isSecondHomeRoute =
      branch === "property" || branch === "bank_deposit";
    // PR-D4c-2 (owner ruling SHWEB-20260911): `merit`/`family`/`undecided`
    // are the three vehicles that ask NOTHING today — no IDR-bound E28A rule
    // reads any fact this branch collects, unlike `pt_pma` (left untouched,
    // see that branch below and the doc comment on `investment_currency` in
    // tree.ts). `investment_currency` always comes first; the amount
    // question that follows depends on the answer, and `still_unsure` (or no
    // answer yet) adds none — both `investment.investment_capital_idr` and
    // `investment.investment_amount_usd` then stay honestly UNKNOWN.
    const isUndeterminedVehicleRoute =
      branch === "merit" || branch === "family" || branch === "undecided";
    const branchQuestions =
      branch === "pt_pma"
        ? [
            "investment_pt_pma",
            "investment_capital_idr",
            "investment_paid_up_capital_idr",
            // E28A: a "no" on the commitment makes the rule false, so the own
            // shareholding is asked only after a "yes" (red team B, finding 1).
            ...e28aShareholderQuestionIds(facts),
            "investment_role",
          ]
        : branch === "property"
          ? secondHomePropertyQuestionIds(facts)
          : branch === "bank_deposit"
            ? [
                "secondhome_deposit_usd",
                "secondhome_state_bank",
                "secondhome_own_name",
              ]
            : isUndeterminedVehicleRoute
              ? [
                  "investment_currency",
                  ...(facts.investment_currency === "idr"
                    ? ["investment_capital_idr"]
                    : facts.investment_currency === "usd"
                      ? ["investment_amount_usd"]
                      : []),
                ]
              : // W-VO-Q: without the commitment question a capital-market
                // investor whose stay or conversion answer excluded C2 and
                // D12 ended NEEDS_INPUT on the E28A capital figures, which
                // this vehicle never asked (measured on seq-20: 840 of the
                // exhaustive edge walks through this branch).
                branch === "capital_market"
                ? ptPmaCommitmentQuestionIds(facts)
                : [];
    return [
      "sponsor_category",
      "investment_vehicle",
      // W-VO-Q: `el.e33c.world-figure-invitation` covers INVESTMENT only, so
      // the question waits for a vehicle that keeps that purpose — a
      // `property`/`bank_deposit` answer re-routes to SECOND_HOME
      // (`mapPurposes`), where no rule could read it.
      ...(!isSecondHomeRoute && facts.sponsor_category === "GOVERNMENT"
        ? ["sponsor_world_figure_invitation"]
        : []),
      ...branchQuestions,
      ...(isSecondHomeRoute
        ? []
        : investmentRouteQuestionIds(facts, branchQuestions)),
      ...(isSecondHomeRoute
        ? []
        : [
            // `family_sponsor_confirmed` added 2026-09-06: `el.c2.business`
            // is the rule that covers a declared INVESTMENT purpose and it
            // requires `family.sponsor_confirmed == true`. Already asked in
            // the family and retirement branches — same question, same
            // fact, new branch.
            "family_sponsor_confirmed",
            // `wants_onshore_conversion` added 2026-09-06, OFFSHORE ONLY.
            // Onshore the spine already asks it (`computeNextNode`'s
            // `overstay_days` case), so adding it here would ask it twice.
            // Offshore it was structurally unaskable, which is exactly
            // where `hf.d12-onshore-conversion-excluded`
            // (`on_unknown: NEEDS_INPUT`, `safety_critical`) bites: D12's
            // own target population is offshore. Measured 2026-09-06 on
            // signed seq-19: with the answer supplied,
            // offshore/invest/PT-PMA returns `SUPPORTED_CANDIDATES [D12]`
            // on "no" and `NO_SUPPORTED_PATH` on "yes" — decisive both
            // ways.
            //
            // ASKED, never derived. Deriving `false` from "offshore and
            // holding no permit" was measured as a fail-open on this exact
            // persona: the fact is forward-looking INTENT ("are you asking
            // to change status without leaving Indonesia?"), so an investor
            // planning "enter on D12, then alih status onshore" answers
            // TRUE, and a derived `false` returns a confident D12
            // recommendation with zero review reasons for a visa that by
            // regulation cannot be converted onshore.
            ...(facts.in_indonesia === "no"
              ? ["wants_onshore_conversion"]
              : []),
          ]),
      "stay_days",
    ];
  }

  // Second Home (owner ruling 3, 2026-09-06; comment corrected PR-D4d —
  // the prior wording ("no E33 rule reads sponsor.type") was false: the
  // ACTIVE pack (rulepack-prod-020.signed.json) carries three HARD_FILTERs
  // on `sponsor.type` — `hf.e33a.sponsor-not-government`, `hf.e33b`/
  // `hf.e33c.sponsor-not-government-or-none` — all `on_unknown:
  // NEEDS_INPUT`. They just never reach this tile: E33A/E33B/E33C's own
  // `covered_purposes` do not include SECOND_HOME (E33A: EMPLOYMENT/
  // TOURISM/FAMILY; E33B: +BUSINESS_MEETINGS/INVESTMENT; E33C: INVESTMENT/
  // BUSINESS_MEETINGS/TOURISM/FAMILY), so `hit_policy:
  // COVER_ALL_DECLARED_PURPOSES` excludes all three as candidates before
  // their HARD_FILTER is ever evaluated — measured PR-D4d on all three
  // `second_home` corpus walks (offshore/property, offshore/bank_deposit,
  // onshore), `sponsor.type` UNKNOWN(NOT_ASKED): every one still resolves
  // `SUPPORTED_CANDIDATES [E33]` (the separate, plain E33 product), missing
  // facts empty. Ruling stands regardless (imperator, 2026-09-13):
  // `second_home` keeps its omission until Zero decides — every extra
  // question here carries `notSure: { mode: "human-review" }`, so asking
  // one a rule cannot use would only add review volume.
  if (category === "second_home") {
    const branch = facts.secondhome_basis;
    const branchQuestions =
      branch === "bank_deposit"
        ? [
            "secondhome_deposit_usd",
            "secondhome_state_bank",
            "secondhome_own_name",
          ]
        : branch === "property"
          ? secondHomePropertyQuestionIds(facts)
          : [];
    return ["secondhome_basis", ...branchQuestions, "stay_days"];
  }

  if (category === "retirement") {
    const branch = facts.retirement_basis;
    // D3-3 (PR-D3, owner ruling SHWEB-20260911): the funnel census found
    // `bank_deposit` the LARGEST dead end (30 walks ending NEEDS_INPUT on
    // `family.sponsor_confirmed` because it was never asked on this branch)
    // and `property`/`undecided` were allowlisted for the same reason.
    // PR-M (owner ruling 2026-09-27) renamed the question this branch asks
    // to `retirement_penjamin_confirmed` — an E33F needs a penjamin, not a
    // family sponsor — but it is still `el.e33f.retirement`'s fact
    // (`family.sponsor_confirmed`, merged by `pairedBooleanFact`), and it is
    // still independent of the financial basis chosen — a below-threshold
    // deposit or property may still have a confirmed penjamin — so every
    // basis that can reach E33F still asks it as a fallback, not only the
    // two bases whose NAME says "sponsor".
    const undecidedChoice = facts.retirement_undecided_basis;
    const branchQuestions =
      branch === "bank_deposit"
        ? [
            "secondhome_deposit_usd",
            "secondhome_state_bank",
            "secondhome_own_name",
            "secondhome_passive_income_usd",
            "retirement_penjamin_confirmed",
          ]
        : branch === "property"
          ? [
              ...secondHomePropertyQuestionIds(facts),
              // `el.e33f.retirement` reads BOTH `secondhome.
              // passive_monthly_income_usd` and `family.sponsor_confirmed`
              // (fact-mapper.ts) — measured 2026-09-13: without asking
              // passive income too, a `property` walk whose penjamin answer
              // is "no" still dead-ends NEEDS_INPUT on the passive-income
              // fact instead of resolving decisively, because the rule AND
              // does not short-circuit on the known-false penjamin
              // conjunct. PR-M (2026-09-27): the wording is a penjamin, not
              // a family sponsor, and from rule pack seq-24 onward a missing
              // penjamin no longer excludes E33F at all — the applicant
              // stays an E33F candidate and the verdict carries the penjamin
              // note — so asking both keeps the rule decidable in either
              // pack world.
              "secondhome_passive_income_usd",
              "retirement_penjamin_confirmed",
            ]
          : branch === "passive_income"
            ? ["secondhome_passive_income_usd", "retirement_penjamin_confirmed"]
            : branch === "family_sponsor"
              ? [
                  "secondhome_passive_income_usd",
                  "retirement_penjamin_confirmed",
                ]
              : branch === "undecided"
                ? [
                    "retirement_undecided_basis",
                    ...(undecidedChoice === "deposit_or_income"
                      ? [
                          "secondhome_deposit_usd",
                          "secondhome_state_bank",
                          "secondhome_own_name",
                          "secondhome_passive_income_usd",
                          "retirement_penjamin_confirmed",
                        ]
                      : undecidedChoice === "family_sponsor"
                        ? [
                            "secondhome_passive_income_usd",
                            "retirement_penjamin_confirmed",
                          ]
                        : // `still_unsure` (or not yet answered): no evidence
                          // question follows. `family.sponsor_confirmed`
                          // stays genuinely UNKNOWN, and the applicant is
                          // never asked for evidence supporting a basis they
                          // just said they cannot name — that would be
                          // exactly the dead end this PR cures, worn as a
                          // false choice.
                          []),
                  ]
                : [];
    // R3 (owner decision 2026-10-11): `sponsor_category` is NOT asked here.
    // Measured on the newest signed pack: `sponsor.type` in every value gives
    // the identical SUPPORTED [E33E, E33F] result, and no rule that covers
    // RETIREMENT reads it (guarded by a pack-scan test, sponsor-retirement-guard.test.ts) — the
    // same omission ruling as `second_home` above: asking a question no rule
    // can use only adds review volume. `sponsor.type` stays
    // UNKNOWN(NOT_ASKED).
    return ["retirement_basis", ...branchQuestions, "stay_days"];
  }

  if (category === "family") {
    // Ask unsponsored adult visitors for their stay first. Past the C1
    // family visit bound (el.c1.tourism-family), the engine needs relationship
    // and nationality even when sponsor_category is NONE.
    if (
      facts.sponsor_category === "NONE" &&
      facts.in_indonesia === "no" &&
      facts.holds_stay_permit === "no" &&
      facts.trip_scope === "single" &&
      facts.birth_date &&
      facts.birth_date !== "unsure" &&
      facts.guardian_consent === undefined
    ) {
      const days = Number(facts.stay_days);
      const visit = ["sponsor_category", "stay_days"];
      if (
        facts.stay_days === undefined ||
        (days > 0 && days <= 180 && facts.family_relation === undefined)
      )
        return visit;
      return [...visit, ...familyDetailQuestionIds(facts)];
    }
    return familyQuestionIds(facts);
  }

  // Diaspora reuses the FAMILY question set (owner ruling 4, 2026-09-06).
  // `CATEGORY_TO_PURPOSE` now maps `diaspora → FAMILY` (fact-mapper.ts),
  // and the products a diaspora applicant actually reaches — E31C/E31F —
  // are family-reunification products whose rules read
  // `family.relation_to_sponsor`, `family.sponsor_nationalities` and
  // `family.sponsor_confirmed`. Asking the diaspora context first keeps the
  // two questions that make this tile distinct; everything after them is
  // the identical family branch, so a future family-branch change cannot
  // silently diverge here.
  if (category === "diaspora") {
    return [
      "diaspora_connection",
      "diaspora_documents",
      ...familyQuestionIds(facts),
    ];
  }

  if (isPreinvestmentBusinessVisit(facts)) {
    return businessExplorerQuestionIds(facts);
  }

  // W-VO-Q: `work` is EMPLOYMENT, so its sponsor answer selects the seq-21
  // qualification questions (`employmentSponsorQualificationIds`). The rest
  // of the sequence is `FIXED_CATEGORY_QUESTIONS.work`, unchanged.
  if (category === "work") {
    const [sponsor, ...rest] = FIXED_CATEGORY_QUESTIONS.work;
    // Keep each retained itinerary answer editable on the work confirmation.
    return [
      ...(facts.entry_pattern ? ["entry_pattern"] : []),
      ...(facts.entry_pattern &&
      facts.in_indonesia === "no" &&
      facts.wants_onshore_conversion
        ? ["wants_onshore_conversion"]
        : []),
      sponsor,
      ...employmentSponsorQualificationIds(facts),
      ...rest,
    ];
  }

  // D3-2 (owner ruling SHWEB-20260911): a declared paid activity is
  // employment, not a generic OTHER purpose — `mapPurposes` emits
  // EMPLOYMENT for `yes`, so the interview asks the two facts
  // `el.e23-employment-support` actually reads (`work.
  // employer_is_indonesian_entity`, `work.indonesian_work_sponsor_confirmed`)
  // instead of holding on a bare ACTIVITY_BOUNDARY flag. `no` and `unsure`
  // keep today's `family_sponsor_confirmed` question: `el.c6.social` (the
  // OTHER-purpose rule) still needs it, and neither branch changes purpose.
  //
  // `sponsor_category` joined the `yes` arm only (PR-D4d): an EMPLOYMENT-
  // purpose walk down THIS branch is the other reachable path (besides
  // `work`) into `el.e33a/b.government-*`, `el.e23u.diplomatic-household`
  // and `el.e23v.trade-office` (seq-21, unsigned) — all keyed on
  // `sponsor.type`, none readable before this. `no`/`unsure` stay OTHER
  // purpose, which none of those rules cover, so they must NOT gain the
  // question — asking it there would only add review volume for a fact no
  // rule on that path reads.
  if (category === "other") {
    if (facts.other_purpose === "permit_transition") {
      return [
        "other_purpose",
        "bridge_destination",
        "bridge_filing_receipt",
        "stay_days",
      ];
    }
    // A social visit has its own filing sponsor and institutional letter.
    // Neither answer supplies the signed pack's family.sponsor_confirmed fact.
    const social = facts.other_purpose === "volunteer";
    return [
      "other_purpose",
      ...(social ? ["social_activity"] : []),
      "other_paid_activity",
      ...(facts.other_paid_activity === "yes"
        ? [
            ...(social ? ["social_payment_source"] : []),
            "sponsor_category",
            ...employmentSponsorQualificationIds(facts),
            "work_payer",
            "work_sponsor_confirmed",
          ]
        : social
          ? ["social_filing_sponsor", "social_activity_letter"]
          : ["family_sponsor_confirmed"]),
      "stay_days",
      "entry_pattern",
    ];
  }

  if (
    category === "remote" &&
    (facts.work_payer === "yes" || facts.remote_employer_country === "ID")
  ) {
    return FIXED_CATEGORY_QUESTIONS[category].filter(
      (question) =>
        question !== "remote_foreign_employment_agreement_confirmed",
    );
  }
  return FIXED_CATEGORY_QUESTIONS[category];
}

// These sponsor permits already settle the ordinary family route. The signed
// engine decides eligibility even for callers that submit a contradictory answer.
const ORDINARY_FAMILY_EXCLUDED_PERMITS = new Set([
  "E28B",
  "E28C",
  "E28D",
  "E28F",
  "E33",
  "E33A",
  "E33B",
  "E33C",
  "E33E",
  "E31A",
  "E31B",
  "E31C",
  "E31D",
  "E31E",
  "E31F",
  "E31G",
  "E31H",
  "E31J",
]);

export function excludesOrdinaryFamilyPermit(code: string): boolean {
  return ORDINARY_FAMILY_EXCLUDED_PERMITS.has(code);
}
export function isFamilyReunificationBasis(basis: string): boolean {
  return basis === "FAMILY_REUNIFICATION";
}

/** The FAMILY branch sequence, shared verbatim by the `family` and
 * `diaspora` tiles (owner ruling 4) so the two can never drift apart. */
function familyQuestionIds(facts: OracleFacts): readonly string[] {
  return ["sponsor_category", ...familyDetailQuestionIds(facts), "stay_days"];
}

function familyDetailQuestionIds(facts: OracleFacts): readonly string[] {
  const sponsorCodes = facts.family_sponsor_nationalities?.split(",") ?? [];
  const indonesianSpouse =
    facts.family_relation === "SPOUSE" && sponsorCodes.includes("ID");
  const needsPermitCode =
    facts.family_sponsor_nationalities !== undefined &&
    facts.family_sponsor_nationalities !== "unsure" &&
    !sponsorCodes.includes("ID");
  return [
    "family_relation",
    "marital_status",
    "family_sponsor_nationalities",
    // `family_sponsor_permit_basis` rides the same condition as
    // `family_sponsor_status_code` (2026-08-23 owner ruling): the
    // Permenkumham 11/2024 Pasal 33 ayat (7) family-reunification-chaining
    // exclusion only matters when the sponsor itself is a foreign
    // ITAS/ITAP holder, not an Indonesian citizen.
    ...(needsPermitCode
      ? ["family_sponsor_status_code", "family_sponsor_permit_basis"]
      : []),
    // PARENT added 2026-08-19 (seq-10 companion change, Kimi refuter
    // finding 1): E31C's engine rules require the PARENTS' registered
    // marriage (`family.marriage_registered`), but this question only
    // fired for SPOUSE — so every PARENT-relation interview shipped the
    // fact UNKNOWN by construction and the seq-10 HARD_FILTER would
    // dead-end those applicants in NEEDS_INPUT with no way to answer.
    ...(facts.family_relation === "SPOUSE" || facts.family_relation === "PARENT"
      ? ["family_marriage_registered"]
      : []),
    // STEPCHILD added 2026-08-23 (owner ruling — E31D vocabulary
    // extension): both evidence facts the ruling named, marriage
    // certificate of the WNA-WNI parents and birth certificate of the
    // stepchild, asked together whenever the relation is STEPCHILD.
    // D3-4's third question, the sponsor's own KITAS/KITAP, was REMOVED
    // (owner ruling SHWEB-20260911, 2026-09-13) — no pack requirement for
    // it exists for E31D; see tree.ts and `mapDisclosedReviewFlags`
    // (fact-mapper.ts).
    ...(facts.family_relation === "STEPCHILD"
      ? [
          "family_stepchild_marriage_certificate_confirmed",
          "family_stepchild_birth_certificate_confirmed",
        ]
      : []),
    // A minor's general sponsor answer separately feeds the signed global
    // minor safety filter. An adult Indonesian-spouse walk needs only the letter.
    ...(!indonesianSpouse ||
    facts.guardian_consent !== undefined ||
    facts.birth_date === "unsure"
      ? ["family_sponsor_confirmed"]
      : []),
    ...(needsPermitCode &&
    (facts.family_relation === "PARENT" || facts.family_relation === "CHILD") &&
    facts.family_sponsor_confirmed === "yes" &&
    !isFamilyReunificationBasis(facts.family_sponsor_permit_basis) &&
    !excludesOrdinaryFamilyPermit(facts.family_sponsor_status_code)
      ? ["family_sponsor_golden_visa_confirmed"]
      : []),
    ...(indonesianSpouse
      ? ["family_spouse_application_support_confirmed"]
      : []),
  ];
}

/**
 * Hard bound on the replay below. The spine plus the longest branch is far
 * short of it; the cap exists so that a future routing mistake degrades
 * into a truncated list instead of a frozen tab.
 */
const WALK_REPLAY_LIMIT = 64;

/**
 * Every question this walk WOULD ask, replayed from the framing screen
 * against `facts` as they stand — the same `computeNextNode` the interview
 * itself runs, so the list can never disagree with the routing.
 */
export function walkQuestionIds(
  facts: OracleFacts,
  today?: Date,
): readonly string[] {
  const ids: string[] = [];
  let node: OracleNode = { kind: "framing" };
  for (let step = 0; step < WALK_REPLAY_LIMIT; step += 1) {
    node = computeNextNode(node, facts, today);
    if (node.kind !== "question") break;
    // Defensive only: `computeNextNode` is acyclic today, and a cycle
    // introduced later must not hang the verdict screen.
    if (ids.includes(node.questionId)) break;
    ids.push(node.questionId);
  }
  return ids;
}

/**
 * Whether the NEEDS_INPUT follow-up may append `questionId` to THIS
 * interview (adversarial review 2026-09-06, finding 1 — accepted,
 * narrowed).
 *
 * Many questions appear in their branch only under a condition on the
 * facts: `family_marriage_registered` exists for a SPOUSE or PARENT
 * relation, the Second Home evidence questions for one documented basis,
 * `renewal_paid` for one permit shape. Splicing such a question in when
 * its condition is unmet asks the applicant something their own earlier
 * answer has already ruled out — the tree's prerequisite ordering
 * bypassed, which is exactly the blocker the review raised.
 *
 * The test is structural, not a hand-maintained table of gates, so it
 * cannot drift from the routing: hold every answer given so far fixed and
 * replay the walk once per category. If ANY category's walk asks the
 * question, its prerequisites are satisfied (a question that "declares no
 * gate" is asked by its own branch for any facts, so choosing that branch
 * surfaces it). If NO category can reach it, the only thing standing in
 * the way is a fact the applicant has already answered the other way, and
 * the interview keeps today's behaviour: the human-handoff row.
 */
export function followUpPrerequisitesMet(
  questionId: string,
  facts: OracleFacts,
  today?: Date,
): boolean {
  if (walkQuestionIds(facts, today).includes(questionId)) return true;
  return CATEGORY_KEYS.some((category) =>
    walkQuestionIds({ ...facts, category }, today).includes(questionId),
  );
}

function truncateToNode(
  history: OracleNode[],
  target: OracleNode,
): OracleNode[] {
  const idx = history.findIndex((n) => sameNode(n, target));
  if (idx === -1) return history;
  return history.slice(0, idx + 1);
}

/**
 * Finding #1 (adversarial review 2026-07-17): Back/Edit truncate the
 * history stack but previously left every fact ever answered in place —
 * so re-answering a branch-determining question (e.g. `category`) down a
 * DIFFERENT path left stale facts from the abandoned branch (e.g.
 * `work_payer`) sitting in `state.facts`, silently feeding later evaluation
 * with answers to questions the user never reached on their current path.
 *
 * Facts are pruned to exactly the set of question ids present in the
 * (already-truncated) history — anything beyond the new frontier is
 * dropped, so the next `computeNextNode`/`evaluate` call only ever sees
 * facts for questions actually on the current path.
 */
function pruneFacts(facts: OracleFacts, history: OracleNode[]): OracleFacts {
  const reachable = new Set(
    history
      .filter((n) => n.kind === "question")
      .map((n) => (n as { questionId: string }).questionId),
  );
  const out: OracleFacts = {};
  for (const [id, value] of Object.entries(facts)) {
    if (reachable.has(id)) out[id] = value;
  }
  return out;
}

// A supplemental answer always leads to review. After Back or Edit the
// pending id is cleared, but the earlier verdict marker still distinguishes
// a supplement from a question reached on the ordinary interview path.
function nextAfterAnswer(
  state: FlowState,
  questionId: string,
  facts: OracleFacts,
  today?: Date,
): OracleNode {
  if (
    state.pendingFollowUp === questionId ||
    state.history.some((node) => node.kind === "verdict")
  ) {
    return { kind: "confirmation" };
  }
  return computeNextNode(
    state.history[state.history.length - 1],
    workRouteFacts(facts, state.carriedWorkAnswers),
    today,
  );
}

const WORK_ITINERARY = ["entry_pattern", "wants_onshore_conversion"] as const;

// The paid visit's optional questions belong immediately after work trip
// scope. A question appended later (including a verdict follow-up) has no
// bearing on the earlier route when a draft or confirmation is reopened.
function recordedWorkItinerary(
  history: readonly OracleNode[],
  facts: OracleFacts,
): OracleFacts {
  const answers: OracleFacts = {};
  if (facts.category !== "work") return answers;
  const category = history.findIndex(
    (node) => node.kind === "question" && node.questionId === "category",
  );
  const scope = history[category + 1];
  if (
    category < 0 ||
    scope?.kind !== "question" ||
    scope.questionId !== "trip_scope"
  )
    return answers;
  for (const [offset, id] of WORK_ITINERARY.entries()) {
    const node = history[category + 2 + offset];
    const answer = facts[id];
    if (
      node?.kind !== "question" ||
      node.questionId !== id ||
      !answer ||
      !isValidFactValue(id, answer) ||
      (id === "wants_onshore_conversion" && facts.in_indonesia !== "no")
    )
      break;
    answers[id] = answer;
  }
  return answers;
}

function workRouteFacts(
  facts: OracleFacts,
  earlier?: OracleFacts,
): OracleFacts {
  if (facts.category !== "work" || !earlier) return facts;
  const route = { ...facts };
  for (const id of WORK_ITINERARY) {
    if (
      (id !== "wants_onshore_conversion" ||
        (route.entry_pattern && facts.in_indonesia === "no")) &&
      route[id] === undefined &&
      earlier[id] &&
      isValidFactValue(id, earlier[id])
    ) {
      route[id] = earlier[id];
    }
  }
  return route;
}

// A survey guarantor has not agreed to sponsor employment. Only answers with
// the same meaning on both routes can cross this boundary.
const PORTABLE_WORK_QUESTIONS = [
  "trip_scope",
  "sponsor_category",
  "work_indonesia_compensation",
  "stay_days",
  "entry_pattern",
  "wants_onshore_conversion",
  "review_gate",
] as const;

function portableWorkAnswers(source: unknown, facts: OracleFacts): OracleFacts {
  const carried: OracleFacts = {};
  if (facts.category !== "work" || !isRecord(source)) return carried;
  for (const id of PORTABLE_WORK_QUESTIONS) {
    const answer = source[id];
    if (
      facts[id] !== undefined ||
      (id === "wants_onshore_conversion" &&
        (facts.in_indonesia !== "no" ||
          !(facts.entry_pattern || carried.entry_pattern))) ||
      typeof answer !== "string" ||
      !isValidFactValue(id, answer) ||
      conflictingQuestionId(id, answer, facts)
    )
      continue;
    if (id === "sponsor_category" && answer === "unsure") continue;
    carried[id] = answer;
  }
  return carried;
}

// Only a question still ahead of the applicant may hold a pending answer.
// A terminal screen and a decision to revisit the purpose both end the carry.
function futureWorkAnswers(
  pending: OracleFacts,
  facts: OracleFacts,
  current: OracleNode,
  today?: Date,
): OracleFacts {
  if (
    current.kind !== "question" ||
    current.questionId === "category" ||
    !Object.keys(pending).length
  )
    return {};
  const route = walkQuestionIds({ ...facts, ...pending }, today);
  const index = route.indexOf(current.questionId);
  if (index === -1) return {};
  const future = route.slice(index + 1);
  return Object.fromEntries(
    Object.entries(pending).filter(([id]) => future.includes(id)),
  );
}

function advanceInterview(
  state: FlowState,
  facts: OracleFacts,
  next: OracleNode,
  today?: Date,
): FlowState {
  const history = [...state.history];
  const carried = portableWorkAnswers(state.carriedWorkAnswers, facts);
  // Record carried answers in their normal positions. Back, Edit and
  // snapshot replay therefore see the same sequence as a first-time visitor.
  while (next.kind === "question" && carried[next.questionId] !== undefined) {
    const id = next.questionId;
    facts[id] = carried[id];
    delete carried[id];
    history.push(next);
    next = computeNextNode(next, workRouteFacts(facts, carried), today);
  }
  history.push(next);
  const pending = futureWorkAnswers(carried, facts, next, today);
  return {
    ...state,
    confirmedAt: undefined,
    history,
    facts: { ...pending, ...facts },
    carriedWorkAnswers: Object.keys(pending).length ? pending : undefined,
    blockedAnswer: null,
    pendingFollowUp: null,
  };
}

function reopenInterview(state: FlowState, history: OracleNode[]): FlowState {
  const facts = pruneFacts(state.facts, history);
  const current = history[history.length - 1];
  // Entry pattern is supplied on this route only by the business handoff.
  // Editing an earlier row moves its itinerary answers ahead of the new
  // frontier again, even when they were already consumed on the first pass.
  const priorHistory = truncateToNode(state.history, { kind: "confirmation" });
  const prior = pruneFacts(state.facts, priorHistory);
  const itinerary = recordedWorkItinerary(priorHistory, prior);
  const carried =
    state.carriedWorkAnswers || itinerary.entry_pattern
      ? futureWorkAnswers(
          portableWorkAnswers({ ...state.carriedWorkAnswers, ...prior }, facts),
          facts,
          current,
        )
      : {};
  return {
    ...state,
    confirmedAt: undefined,
    history,
    facts: { ...carried, ...facts },
    carriedWorkAnswers: Object.keys(carried).length ? carried : undefined,
    blockedAnswer: null,
    pendingFollowUp: null,
  };
}

// A review can stay open across midnight in Bali. Recheck the ordinary
// interview on the day of submission. Only supplements entered in this
// session may extend that prefix, and only while their prerequisites hold.
function checkReview(state: FlowState, today: Date): FlowState {
  if (!Number.isFinite(today.getTime())) return resetFlow(state);
  const history = truncateToNode(state.history, { kind: "confirmation" });
  const base = restoreInterviewSnapshot(
    createInterviewSnapshot({ ...state, history }, today),
    state.language,
    today,
  );
  if (!base) return resetFlow(state);
  if (
    base.history[base.history.length - 1]?.kind !== "confirmation" ||
    base.history.length !== history.length
  )
    return base;

  const checked = { ...base.facts };
  for (const node of state.history.slice(history.length)) {
    if (node.kind !== "question") continue;
    const id = node.questionId;
    const value = state.facts[id];
    if (
      checked[id] !== undefined ||
      !validRecordedAnswer(id, value, today) ||
      conflictingQuestionId(id, value, checked) ||
      !followUpPrerequisitesMet(id, checked, today)
    )
      return base;
    checked[id] = value;
  }
  // Never send silently pruned or changed answers on the previous click.
  return Object.keys(checked).length === Object.keys(state.facts).length &&
    Object.keys(checked).every((id) => checked[id] === state.facts[id])
    ? state
    : base;
}

export function flowReducer(state: FlowState, action: FlowAction): FlowState {
  // A queued tap can arrive after this question has left the screen.
  if (action.type === "ANSWER" || action.type === "SKIP") {
    const current = state.history[state.history.length - 1];
    if (current.kind !== "question" || current.questionId !== action.questionId)
      return state;
  }
  switch (action.type) {
    case "ANSWER": {
      const conflict = conflictingQuestionId(
        action.questionId,
        action.value,
        state.facts,
      );
      if (conflict) {
        return {
          ...state,
          blockedAnswer: {
            questionId: action.questionId,
            conflictsWithQuestionId: conflict,
          },
        };
      }
      const facts = pruneFacts(
        { ...state.facts, [action.questionId]: action.value },
        state.history,
      );
      const next = nextAfterAnswer(
        state,
        action.questionId,
        facts,
        action.today,
      );
      return advanceInterview(state, facts, next, action.today);
    }
    case "SKIP": {
      const facts = pruneFacts(
        { ...state.facts, [action.questionId]: "unsure" },
        state.history,
      );
      const next = nextAfterAnswer(
        state,
        action.questionId,
        facts,
        action.today,
      );
      return advanceInterview(state, facts, next, action.today);
    }
    case "ADVANCE": {
      const current = state.history[state.history.length - 1];
      if (current.kind !== "framing" && current.kind !== "confirmation")
        return state;
      if (current.kind === "confirmation" && action.today) {
        const checked = checkReview(state, action.today);
        if (checked !== state) return checked;
      }
      const next = computeNextNode(current, state.facts, action.today);
      return {
        ...state,
        confirmedAt:
          next.kind === "verdict" ? action.today?.getTime() : undefined,
        history: [...state.history, next],
        blockedAnswer: null,
        pendingFollowUp: null,
      };
    }
    case "BACK": {
      if (state.history.length <= 1) return state;
      const history = state.history.slice(0, -1);
      // Cancelling a newly requested supplement returns to the preceding
      // review. An old submission marker is never a navigable screen.
      if (history[history.length - 1]?.kind === "verdict") history.pop();
      return reopenInterview(state, history);
    }
    case "REVISE_STAY": {
      const current = state.history[state.history.length - 1];
      if (
        current?.kind !== "question" ||
        current.questionId !== "stay_days" ||
        !isValidFactValue("stay_days", action.value)
      )
        return state;
      const revised = flowReducer(state, {
        type: "ANSWER",
        questionId: "stay_days",
        value: action.value,
        today: action.today,
      });
      const next = revised.history[revised.history.length - 1];
      const old = action.previous.facts;
      const entry = old.entry_pattern;
      // Preserve only an explicitly chosen entry pattern on the same route.
      // Never replay the declaration or a follow-up that the engine may no longer need.
      if (
        next?.kind !== "question" ||
        next.questionId !== "entry_pattern" ||
        state.attempt !== action.previous.attempt ||
        !entry ||
        entry === "unsure" ||
        !isValidFactValue("entry_pattern", entry) ||
        Object.entries(state.facts).some(
          ([id, value]) => id !== "stay_days" && old[id] !== value,
        ) ||
        !action.previous.history.some(
          (n) => n.kind === "question" && n.questionId === "entry_pattern",
        )
      )
        return revised;
      const carried = flowReducer(revised, {
        type: "ANSWER",
        questionId: "entry_pattern",
        value: entry,
        today: action.today,
      });
      return carried.blockedAnswer ? revised : carried;
    }
    case "UNDO_REVISION": {
      const { previous, capturedAt } = action;
      const captured = new Date(capturedAt);
      if (
        previous.attempt !== state.attempt ||
        !Number.isFinite(captured.getTime())
      )
        return state;
      const now = action.today ?? new Date();
      // Replay the ordinary interview at capture and today, including any
      // birthday or permit boundary. Never reopen the earlier decision.
      const restored = restoreInterviewSnapshot(
        createInterviewSnapshot(previous, captured),
        state.language,
        now,
      );
      if (!restored) return state;
      if (restored.history[restored.history.length - 1]?.kind !== "verdict")
        return restored;

      // Only a live, confirmed interview can supply the engine's follow-ups.
      // Cold storage still stops at the first verdict. Recheck the complete
      // review on both days before preserving any supplements.
      if (
        previous.history.length > restored.history.length &&
        previous.history[previous.history.length - 1]?.kind === "verdict" &&
        previous.confirmedAt !== undefined &&
        previous.confirmedAt <= capturedAt &&
        restored.history.every((node, i) => sameNode(node, previous.history[i]))
      ) {
        const review = flowReducer(
          { ...previous, language: state.language },
          { type: "REVIEW_ANSWERS" },
        );
        if (
          review.history[review.history.length - 1]?.kind === "confirmation" &&
          checkReview(review, new Date(previous.confirmedAt)) === review &&
          checkReview(review, now) === review
        )
          return review;
      }
      return flowReducer(restored, { type: "REVIEW_ANSWERS" });
    }
    case "EDIT": {
      const target: OracleNode = {
        kind: "question",
        questionId: action.questionId,
      };
      if (!state.history.some((node) => sameNode(node, target))) {
        // An absent target cannot safely reopen this interview's branch.
        return resetFlow(state);
      }
      const history = truncateToNode(state.history, target);
      return reopenInterview(state, history);
    }
    case "ASK_FOLLOW_UP": {
      if (state.history[state.history.length - 1]?.kind !== "verdict")
        return state;
      const question = QUESTIONS[action.questionId];
      // Two refusals, both no-ops rather than guesses. An unregistered id
      // could not be rendered. An id ALREADY in history is not a follow-up
      // at all — reopening it is `EDIT`'s job, and silently redirecting
      // here would append a duplicate node for a question the user can
      // already see on the confirmation card.
      if (!question) return state;
      // A claimed family-reunification permit basis paired with a concrete
      // non-family sponsor code is documentary conflict, not an unanswered
      // Golden-Visa question.  Do not let a forged follow-up action turn a
      // document-review path into a self-attested Golden answer.
      if (
        action.questionId === "family_sponsor_golden_visa_confirmed" &&
        hasFamilySponsorPermitConflict(state.facts)
      ) {
        return state;
      }
      const target: OracleNode = {
        kind: "question",
        questionId: action.questionId,
      };
      if (state.history.some((node) => sameNode(node, target))) return state;
      return {
        ...state,
        confirmedAt: undefined,
        // Append. `facts` is untouched — nothing the applicant already
        // answered is discarded to collect this one fact, which is the
        // whole difference from `EDIT`.
        history: [...state.history, target],
        blockedAnswer: null,
        pendingFollowUp: action.questionId,
      };
    }
    case "SELECT_CATEGORY": {
      // Finding #15: NO_SUPPORTED_PATH's "what instead" alternatives are
      // never a dead end — jump back to the category question (dropping
      // every fact from the abandoned branch via pruneFacts) and
      // immediately re-answer it with the chosen alternative, exactly as
      // if the user had used Back + a different tap.
      const target: OracleNode = { kind: "question", questionId: "category" };
      if (!state.history.some((n) => sameNode(n, target))) {
        // Defensive fallback: "category" isn't in this session's history
        // (should be unreachable — SELECT_CATEGORY is only ever offered
        // from NO_SUPPORTED_PATH, which requires a completed interview
        // that passed through "category"). Restart rather than risk
        // dispatching into an inconsistent mid-flow state.
        return resetFlow(state);
      }
      const truncated = truncateToNode(state.history, target);
      const prunedFacts = pruneFacts(state.facts, truncated);
      const facts = { ...prunedFacts, category: action.category };
      const next = computeNextNode(target, facts, action.today);
      const fromPaidVisit =
        action.category === "work" &&
        isLocallyPaidBusinessVisit(state.facts) &&
        state.history[state.history.length - 1]?.kind === "verdict";
      return advanceInterview(
        {
          ...state,
          history: truncated,
          carriedWorkAnswers: fromPaidVisit
            ? portableWorkAnswers(state.facts, facts)
            : undefined,
        },
        facts,
        next,
        action.today,
      );
    }
    case "REVIEW_ANSWERS": {
      // Each accepted supplement has its own confirmation. Editing or
      // expiring the latest result reopens exactly what was submitted.
      if (state.history[state.history.length - 1]?.kind !== "verdict")
        return state;
      return reopenInterview(state, state.history.slice(0, -1));
    }
    case "RESTART":
      return resetFlow(state);
    case "SET_LANGUAGE":
      // Facts are keys, never localized strings — switching languages
      // never touches them (design doc §3 "instant, no lost history").
      return { ...state, language: action.language };
    default:
      return state;
  }
}

export function useOracleFlow(options: UseOracleFlowOptions = {}) {
  const {
    initialLanguage = "en",
    initialSnapshot,
    onSnapshot,
    snapshotNow,
    restoreToday,
  } = options;
  const [state, dispatch] = useReducer(
    flowReducer,
    { initialLanguage, initialSnapshot, restoreToday },
    ({
      initialLanguage: language,
      initialSnapshot: snapshot,
      restoreToday: hydrationClock,
    }) => {
      const restored = restoreInterviewSnapshot(
        snapshot,
        language,
        hydrationClock,
      );
      // Pure replay preserves historical markers. Hydration never treats
      // one of those markers as permission to evaluate.
      return restored
        ? flowReducer(restored, { type: "REVIEW_ANSWERS" })
        : initialFlowState(language);
    },
  );

  const answer = useCallback(
    (questionId: string, value: string) =>
      dispatch({ type: "ANSWER", questionId, value }),
    [],
  );
  const skip = useCallback(
    (questionId: string) => dispatch({ type: "SKIP", questionId }),
    [],
  );
  const advance = useCallback(
    (today = new Date()) => dispatch({ type: "ADVANCE", today }),
    [],
  );
  const reviseStay = useCallback(
    (value: string, previous: VisitFacts) =>
      dispatch({ type: "REVISE_STAY", value, previous }),
    [],
  );
  const undoRevision = useCallback(
    (previous: FlowState, capturedAt: number) => {
      // A refused replay is a no-op. Give the shell a chance to keep a
      // usable screen instead of discarding the only visible result.
      const action: FlowAction = {
        type: "UNDO_REVISION",
        previous,
        capturedAt,
        today: new Date(),
      };
      if (flowReducer(state, action) === state) return false;
      dispatch(action);
      return true;
    },
    [state],
  );
  const back = useCallback(() => dispatch({ type: "BACK" }), []);
  const edit = useCallback(
    (questionId: string) => dispatch({ type: "EDIT", questionId }),
    [],
  );
  /** NEEDS_INPUT follow-up — appends a never-asked question, keeps every
   * answer. See the `ASK_FOLLOW_UP` action's doc comment for why this is
   * not `edit`. */
  const askFollowUp = useCallback(
    (questionId: string) => dispatch({ type: "ASK_FOLLOW_UP", questionId }),
    [],
  );
  // Finding #15: NO_SUPPORTED_PATH's "what instead" alternatives and the
  // verdict screen's "Edit answers" link, both wired through the same
  // history-truncation + fact-pruning mechanism as EDIT/BACK.
  const selectCategory = useCallback(
    (category: string) => dispatch({ type: "SELECT_CATEGORY", category }),
    [],
  );
  const reviewAnswers = useCallback(
    () => dispatch({ type: "REVIEW_ANSWERS" }),
    [],
  );
  const restart = useCallback(() => dispatch({ type: "RESTART" }), []);
  const setLanguage = useCallback(
    (language: Language) => dispatch({ type: "SET_LANGUAGE", language }),
    [],
  );

  const current = state.history[state.history.length - 1];
  const assumptions = useMemo<InterviewAssumption[]>(
    () =>
      Object.entries(state.facts)
        .filter(([, value]) => value === "unsure")
        .map(([questionId]) => ({
          id: `unsure:${questionId}`,
          questionId,
          editable: true,
        })),
    [state.facts],
  );
  const selectedCategory = state.facts.category as CategoryKey | undefined;
  const interviewBranchesRemaining =
    selectedCategory && CATEGORY_KEYS.includes(selectedCategory)
      ? 1
      : CATEGORY_KEYS.length;
  const getSnapshot = useCallback(
    () =>
      createInterviewSnapshot(
        {
          attempt: state.attempt,
          history: state.history,
          facts: state.facts,
          carriedWorkAnswers: state.carriedWorkAnswers,
        },
        snapshotNow?.() ?? new Date(),
      ),
    [
      snapshotNow,
      state.attempt,
      state.facts,
      state.history,
      state.carriedWorkAnswers,
    ],
  );

  useEffect(() => {
    if (!onSnapshot) return;
    onSnapshot(getSnapshot());
  }, [getSnapshot, onSnapshot]);

  return {
    state,
    current,
    assumptions,
    interviewBranchesRemaining,
    canGoBack: state.history.length > 1,
    getSnapshot,
    reviseStay,
    undoRevision,
    answer,
    skip,
    advance,
    back,
    edit,
    askFollowUp,
    selectCategory,
    reviewAnswers,
    restart,
    setLanguage,
  };
}

export { QUESTIONS };
