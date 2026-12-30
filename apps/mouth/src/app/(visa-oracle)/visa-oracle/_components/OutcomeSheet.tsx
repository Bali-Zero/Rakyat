"use client";

import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  CalendarClock,
  Check,
  CircleAlert,
  CircleCheck,
  CircleHelp,
  Copy,
  ExternalLink,
  FileCheck,
  Printer,
  Share2,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import {
  QUESTIONS,
  formatIsoDateForDisplay,
  questionPromptI18nKey,
  transitionalPermitCheck,
  transitionalPermitQuestion,
  type OracleFacts,
} from "../_lib/tree";
import type { Language } from "../_lib/flow";
import { sourceList } from "../_lib/source-scope";
import {
  localized,
  type LegalSupportStatus,
  type OperationalAvailabilityStatus,
  type OutcomeCandidate,
  type OutcomeDuration,
  type OutcomePrice,
  type OutcomeReason,
  type OutcomeSource,
  type OutcomeTimeline,
  type OutcomeViewModel,
  type ServiceAvailabilityStatus,
} from "../_lib/outcome-view-model";
import { translate, type I18nKey } from "../_lib/i18n";
import {
  B1_METHODS,
  B1_TICKET_SOURCE,
  filingMethods,
  stayCopy,
  type B1Method,
} from "../_lib/stay-details";
import { investmentReferences } from "../_lib/investment-visit";
import { D12VisitOption } from "./D12VisitOption";
import {
  EducationDocumentReview,
  getStudyPresentation,
} from "./EducationDocumentReview";
import {
  SocialActivityReview,
  socialActivityCheck,
} from "./SocialActivityReview";
import {
  ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS,
  depositBasisDecisivelyNotChosen,
  resolveConservativeAnswers,
} from "../_lib/fact-mapper";
import {
  E33F_E33E_DEPOSIT_NOTE_CODE,
  SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
  SECOND_HOME_STUDIO_URL,
  REVIEW_REASON_ELEMENTS,
  SHAREABLE_SPONSOR_CODES,
  UNMAPPED_REASON_COPY,
  evidenceHint,
  isNoPathWithoutDoors,
  shouldOfferWorkAssessment,
  isSecondHomeStudioOnly,
} from "../_lib/engine-adapter";
import {
  DISPLAY_ORDER,
  assumptionDisplay,
  formatFactDisplay,
} from "./ConfirmationCard";

export interface OutcomeSheetProps {
  language: Language;
  outcome: OutcomeViewModel;
  facts: OracleFacts;
  onSelectCategory?: (category: string) => void;
  onCheckStay?: () => void;
  /** Reopen an ALREADY-ASKED question (history truncates back to it). */
  onEditMissingInput?: (questionId: string) => void;
  /** Ask a question this interview never reached (history appends; every
   * answer already given is kept). Distinct slot from
   * `onEditMissingInput` on purpose — the two do opposite things to the
   * interview and must not be wired to the same handler. */
  onAskMissingInput?: (questionId: string) => void;
  /** Integration-owned, consent-gated handoff. No WhatsApp/CRM destination
   * is rendered unless the caller supplies this slot explicitly. */
  handoffSlot?: ReactNode;
}

type AxisStatus =
  | LegalSupportStatus
  | OperationalAvailabilityStatus
  | ServiceAvailabilityStatus;

const STATUS_ICON: Record<AxisStatus, typeof CircleCheck> = {
  SUPPORTED: CircleCheck,
  CONDITIONAL: CircleHelp,
  NOT_SUPPORTED: CircleAlert,
  UNKNOWN: CircleHelp,
  AVAILABLE: CircleCheck,
  TEMPORARILY_UNAVAILABLE: CircleAlert,
  CONTACT_REQUIRED: CircleHelp,
  NOT_OFFERED: CircleAlert,
};

function localeFor(language: Language): string {
  return language === "id" ? "id-ID" : "en-GB";
}

function SourceReferences({
  sources,
  candidates,
  language,
}: {
  sources: readonly OutcomeSource[];
  candidates: readonly OutcomeCandidate[];
  language: Language;
}) {
  const [showDates, setShowDates] = useState(false);
  const date = (iso: string) => {
    const d = new Date(iso);
    return Number.isFinite(d.getTime())
      ? new Intl.DateTimeFormat(localeFor(language), {
          dateStyle: "long",
          timeZone: "UTC",
        }).format(d)
      : "—";
  };
  const t = (key: I18nKey) => translate(language, key);
  return (
    <details className="oracle-outcome__legal">
      <summary>{t("outcome.legal_references")}</summary>
      <button
        type="button"
        className="oracle-question__back oracle-no-print"
        aria-expanded={showDates}
        onClick={() => setShowDates((v) => !v)}
      >
        {t(
          showDates ? "outcome.source_hide_dates" : "outcome.source_show_dates",
        )}
      </button>
      <ol className="oracle-source-list">
        {sourceList(sources, candidates).map(
          ({
            source,
            code,
            catalogue,
            unavailable,
            dateKey,
            statusKey,
            documents,
          }) => (
            <li key={source.id} data-visa-reference={code}>
              <span>
                {code
                  ? t(
                      catalogue
                        ? "outcome.source_catalog"
                        : "outcome.source_page",
                    ) +
                    " · " +
                    code
                  : t("outcome.source_context")}
              </span>
              {unavailable ? (
                <>
                  <strong>{source.title}</strong>
                  <span>{t("outcome.source_unavailable")}</span>
                  {documents.map((doc) => (
                    <a
                      key={doc.id}
                      href={doc.url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {translate(language, "outcome.source_register", {
                        document: doc.id,
                        from: date(doc.from),
                      })}
                      <ExternalLink aria-hidden="true" size={14} />
                    </a>
                  ))}
                </>
              ) : (
                <a href={source.url} target="_blank" rel="noopener noreferrer">
                  {source.title}
                  <ExternalLink aria-hidden="true" size={14} />
                </a>
              )}
              <span>{source.publisher}</span>
              <span
                className={
                  showDates
                    ? "oracle-tabular-nums"
                    : "oracle-print-only oracle-tabular-nums"
                }
              >
                {translate(language, dateKey, {
                  effective: date(source.effectiveAtIso),
                  observed: date(source.observedAtIso),
                })}
              </span>
              <span
                className={
                  showDates
                    ? "oracle-source-freshness"
                    : "oracle-print-only oracle-source-freshness"
                }
                data-freshness={
                  unavailable && source.freshness !== "STALE"
                    ? "archived"
                    : source.freshness.toLowerCase()
                }
              >
                {t(statusKey)}
              </span>
            </li>
          ),
        )}
      </ol>
    </details>
  );
}

function formatIDR(amount: number, language: Language): string {
  return new Intl.NumberFormat(language === "id" ? "id-ID" : "en-US", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(amount);
}

function formatAssessmentDate(value: string, language: Language): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) return value;
  return new Intl.DateTimeFormat(localeFor(language), {
    dateStyle: "long",
    timeStyle: "short",
  }).format(parsed);
}

function answerRows(language: Language, facts: OracleFacts) {
  return DISPLAY_ORDER.filter(
    (id) => facts[id] !== undefined && facts[id] !== "unsure",
  ).map((id) => {
    const question = QUESTIONS[id];
    const value = facts[id];
    return {
      id,
      label: question
        ? translate(language, questionPromptI18nKey(question, facts) as I18nKey)
        : id,
      value: question ? formatFactDisplay(language, id, value) : value,
    };
  });
}

function typicalTimingText(
  language: Language,
  min: number | undefined,
  max: number | undefined,
): string | null {
  if (min === undefined || max === undefined) return null;
  if (min === 0 && max === 1) {
    return translate(language, "outcome.timeline_within_one" as I18nKey);
  }
  if (min === max) {
    return translate(language, "outcome.timeline_typical_exact" as I18nKey, {
      days: String(min),
    });
  }
  return translate(language, "outcome.timeline_typical_range" as I18nKey, {
    min: String(min),
    max: String(max),
  });
}

/** Timing for the shared text: no dates (read later), never for UNKNOWN. */
function shareTimingText(
  language: Language,
  timeline: OutcomeTimeline,
): string | null {
  if (timeline.status !== "AVAILABLE") return null;
  const { workingDaysMin: min, workingDaysMax: max } = timeline;
  if (min === 0 && max === 0) {
    return translate(language, "outcome.timeline_none" as I18nKey);
  }
  const typical = typicalTimingText(language, min, max);
  return typical === null
    ? null
    : translate(language, "outcome.share_timing_indicative" as I18nKey, {
        typical,
      });
}

/**
 * The pack names 37 of its 38 products with a trailing " (CODE)". The card
 * eyebrow and the share line already lead with the code, so strip a trailing
 * "(CODE)" only when it is this candidate's OWN code: a different code in
 * parentheses, or one that is not at the end, is the pack's wording and stays.
 * Never returns an empty name.
 */
export function candidateDisplayName(code: string, name: string): string {
  const escaped = code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const stripped = name.replace(new RegExp(`\\s*\\(${escaped}\\)\\s*$`), "");
  return stripped.length > 0 ? stripped : name;
}

function buildShareSummary(
  language: Language,
  outcome: OutcomeViewModel,
  study: ReturnType<typeof getStudyPresentation>,
  social: ReturnType<typeof socialActivityCheck>,
  workHandoff: boolean,
): string {
  // D23 "OPTION B-STUDIO": the share text must never carry the generic
  // "needs a human, not an algorithm" headline for a Studio-only hold.
  // Likewise a dead end with no open door must not share "here’s what
  // instead".
  const headlineKey: I18nKey = workHandoff
    ? "verdict.headline.LOCAL_PAY"
    : isSecondHomeStudioOnly(outcome)
      ? ("verdict.headline.SECOND_HOME_STUDIO" as I18nKey)
      : isNoPathWithoutDoors(outcome)
        ? ("verdict.headline.NO_SUPPORTED_PATH_NO_DOOR" as I18nKey)
        : (`verdict.headline.${outcome.state}` as I18nKey);
  const lines = [
    translate(language, "outcome.share_title" as I18nKey),
    translate(language, study.primary ? "education.review" : headlineKey),
  ];
  if (outcome.assessment?.publicId) {
    lines.push(
      translate(language, "outcome.decision_reference" as I18nKey, {
        id: outcome.assessment.publicId,
      }),
    );
  }
  if (study.familyCheck) lines.push(localized(study.familyCheck, language));
  for (const item of study.items) {
    lines.push(translate(language, item.title));
    if (item.needsClarification)
      lines.push(translate(language, item.clarification));
    lines.push(translate(language, item.documents));
  }
  if (outcome.state === "SUPPORTED_CANDIDATES") {
    for (const candidate of study.candidates) {
      const name = `${candidate.code} — ${candidateDisplayName(
        candidate.code,
        localized(candidate.name, language),
      )}`;
      const timing = shareTimingText(language, candidate.timeline);
      const scope = stayCopy(language, candidate.initialStay);
      const priceParts =
        candidate.price.status === "AVAILABLE"
          ? candidate.price.amount === 0
            ? [translate(language, "outcome.price_free" as I18nKey)]
            : [
                (scope?.longer ? scope.priceLabel + " · " : "") +
                  formatIDR(candidate.price.amount, language),
                candidate.priceScope
                  ? localized(candidate.priceScope, language)
                  : translate(
                      language,
                      "outcome.price_all_inclusive" as I18nKey,
                    ),
              ]
          : [localized(candidate.price.message, language)];
      const parts = [
        ...priceParts,
        candidate.duration
          ? durationLabel(language, candidate.duration.selectedDays, "permit")
          : scope?.initial,
        scope?.condition,
        scope?.quote,
        timing,
      ].filter((part): part is string => !!part);
      lines.push(parts.length > 0 ? `${name}: ${parts.join(" · ")}` : name);
      if (candidate.code === "C12" && candidate.tagline) {
        lines.push(localized(candidate.tagline, language));
        if (candidate.c12Extension)
          lines.push(
            translate(language, "outcome.c12_extension_180"),
            translate(language, "outcome.c12_extension_60"),
          );
      }
      if (
        candidate.price.status === "AVAILABLE" &&
        candidate.price.amount === 0 &&
        candidate.priceScope
      )
        lines.push(localized(candidate.priceScope, language));
      for (const note of candidate.notes ?? []) {
        if (
          note.code === "D12_VISIT_EXTENSION" ||
          note.code === "FAMILY_PERMIT_DATES"
        )
          lines.push(localized(note.message, language));
      }
    }
  }
  const reasons =
    outcome.state === "NO_SUPPORTED_PATH"
      ? outcome.noPathReasons
      : outcome.conditions;
  const sponsorLines = reasons
    .filter((reason) => SHAREABLE_SPONSOR_CODES.has(reason.code))
    .map((reason) => localized(reason.message, language));
  if (outcome.state === "NEEDS_INPUT") {
    // Keep only the sponsor prompt the visitor actually sees. A deferred
    // prompt is not a request for documents, and other answers stay private.
    for (const input of outcome.nextInput
      ? [outcome.nextInput]
      : outcome.missingInputs) {
      if (
        input.questionId === "investment_sponsoring_company_confirmed" ||
        input.questionId === "family_sponsor_confirmed" ||
        input.questionId === "family_spouse_application_support_confirmed"
      ) {
        sponsorLines.push(localized(input.message, language));
      }
    }
  }
  lines.push(...new Set(sponsorLines));
  if (social) {
    lines.push(
      translate(language, social.heading),
      ...social.details.map((key) => translate(language, key)),
    );
  }
  return lines.join("\n");
}

/**
 * PR-O4 / Δ2 (spec §3, D6 "Δ2: SÌ"): review codes whose hold is about OUR
 * sources or OUR process, never about anything the applicant answered. The
 * spec names the three families — `DECISIVE_*`, `SAFETY_CRITICAL_*`,
 * `MINOR_GUARDIAN_PRIVACY` — and PR-O2 documents `CLIENT_UNABLE_TO_VERIFY_
 * DETAIL` (outcome-fallbacks.ts) as the client-side technical exception of
 * the same kind. They render under their own heading so a reader can tell a
 * hold we owe them from a hold their own answers caused.
 *
 * Every other code — known or not — renders under the neutral "about your
 * case" heading, which is true of any review reason and never says the
 * applicant did something wrong. That is the fail-closed direction: an
 * unclassified new code can at worst be under-specific, never mis-attributed
 * to the visitor. `OutcomeSheet.test.tsx` pins the three families against
 * `REVIEW_REASON_COPY` so a new source/system code cannot ship unclassified.
 */
export const SYSTEM_REVIEW_REASON_CODES: ReadonlySet<string> = new Set([
  "DECISIVE_PRIMARY_SOURCE_NOT_APPLICABLE",
  "DECISIVE_SOURCE_FRESHNESS_UNKNOWN",
  "DECISIVE_SOURCE_STALE",
  "SAFETY_CRITICAL_PRIMARY_SOURCE_NOT_APPLICABLE",
  "SAFETY_CRITICAL_SOURCE_FRESHNESS_UNKNOWN",
  "SAFETY_CRITICAL_SOURCE_STALE",
  "MINOR_GUARDIAN_PRIVACY_REVIEW",
  "CLIENT_UNABLE_TO_VERIFY_DETAIL",
]);

/** One answer of this interview that demonstrably triggered a review code. */
export interface DemonstratedReviewCause {
  questionId: string;
  value: string;
}

/**
 * Review codes raised by a `review_gate` checklist item, keyed by the item
 * the applicant actually ticked. `fact-mapper.ts::mapDisclosedReviewFlags`
 * reads the same CSV fact and `evaluate_path.py::_DISCLOSED_REVIEW_REASON_
 * CODES` turns each flag into the code on the left, so ticking the item IS
 * the demonstrated cause. Mirrored rather than imported because the mapper's
 * own table is module-private; `OutcomeSheet.test.tsx` re-derives every row
 * through `mapDisclosedReviewFlags` so a drift in either file goes red.
 */
const REVIEW_GATE_CAUSE_ITEM: Readonly<Record<string, string>> = {
  DISCLOSED_CRIMINAL_RECORD_REVIEW: "criminal_record",
  DISCLOSED_HEALTH_CONCERN_REVIEW: "health_flag",
  DISCLOSED_PRIOR_VISA_REFUSAL_REVIEW: "prior_refusal",
  DISCLOSED_PEP_OR_SANCTIONS_REVIEW: "pep_or_sanctions",
  DISCLOSED_SOURCE_OF_FUNDS_REVIEW: "source_of_funds_unclear",
  DISCLOSED_DIPLOMATIC_PASSPORT_REVIEW: "diplomatic_passport",
  DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW: "ambiguous_sponsor",
  DISCLOSED_UNCERTAINTY_REVIEW: "not_certain",
  DISCLOSED_ACTIVITY_BOUNDARY_REVIEW: "activity_boundary",
  // Slice A3-M (DRAFT-SPEC-A3-1.v2-M §4.1, M7): three rows for M1's new
  // `REVIEW_FLAG_MAP` keys — each REVIEW code is reachable only under the
  // `VISA_ORACLE_HOLDING_FLAGS` kill switch (its own review-reason copy is
  // a slice of its own the day a flag is held for real), but the mapping
  // back to the ticked item must exist now so the drift test below stays
  // green.
  DISCLOSED_PAST_OVERSTAY_REVIEW: "overstay",
  DISCLOSED_BLACKLIST_ENTRY_REVIEW: "blacklist",
  DISCLOSED_IMMIGRATION_INVESTIGATION_REVIEW: "immigration_investigation",
  // A3'-M (M4): the one NO_PATH code this row set covers. Unlike every row
  // above, no `DisclosedReviewFlag` backs it (it is a NO_SUPPORTED_PATH
  // code, never a review one) — the row exists so ticking "activity
  // boundary" on the review-gate checklist attributes a cause on THIS dead
  // end exactly as it already does on `DISCLOSED_ACTIVITY_BOUNDARY_REVIEW`.
  DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH: "activity_boundary",
};

/**
 * The answers of THIS interview that demonstrably raised `code` — never a
 * guess, never a plausible-looking cause. Each branch mirrors the exact
 * trigger `fact-mapper.ts::mapDisclosedReviewFlags` uses to raise the flag
 * the backend turns into this code (or, for `E33F_E33E_DEPOSIT_NOTE`,
 * `e33fE33eDepositNote` / `depositBasisDecisivelyNotChosen`), so a cause
 * shown here is one the applicant can act on. When nothing demonstrates the
 * code (a backend-only trigger, or a relation-driven hold the interview
 * cannot attribute to one answer), this returns `[]` and only the code's
 * own copy is shown — an unexplained hold is better than an invented
 * explanation.
 *
 * Every returned `questionId` is a key of `facts`, and `flow.ts::pruneFacts`
 * keeps `facts` a subset of the questions this walk actually asked — so
 * reopening one is always `EDIT` on a node present in history, which
 * truncates back to it and keeps every prerequisite. `EDIT` on a never-asked
 * question resets the whole interview (flow.ts `EDIT` case): that is why the
 * guard below is `facts[id] !== undefined`, not `QUESTIONS[id] !== undefined`.
 */
export function demonstratedReviewCauses(
  code: string,
  facts: OracleFacts,
): DemonstratedReviewCause[] {
  const causes = new Map<string, string>();
  const add = (questionId: string) => {
    const value = facts[questionId];
    if (value === undefined || !QUESTIONS[questionId]) return;
    causes.set(questionId, value);
  };

  if (code === "DISCLOSED_UNCERTAINTY_REVIEW") {
    for (const [questionId, value] of Object.entries(facts)) {
      if (value === "unsure") add(questionId);
    }
  }
  if (
    code === "DISCLOSED_ACTIVITY_BOUNDARY_REVIEW" ||
    // A3'-M (M4): the sourceless dead end reads the SAME undecidable-answer
    // table as the hold above — same cause, different destination state.
    code === "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"
  ) {
    for (const [questionId, decidable] of Object.entries(
      ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS,
    ) as [string, readonly string[]][]) {
      const answer = facts[questionId];
      if (answer !== undefined && !decidable.includes(answer)) add(questionId);
    }
  }
  if (code === "DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW") {
    if (facts.trip_scope === "multiple") add("trip_scope");
  }
  if (code === "DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW") {
    // Only the "unsure" half of the NARROW-1 trigger is attributable: the
    // other half is the STEPCHILD relation itself, which no single answer
    // demonstrates.
    for (const questionId of [
      "family_sponsor_status_code",
      "family_sponsor_confirmed",
    ]) {
      if (facts[questionId] === "unsure") add(questionId);
    }
  }
  const gateItem = REVIEW_GATE_CAUSE_ITEM[code];
  if (gateItem && (facts.review_gate?.split(",") ?? []).includes(gateItem)) {
    add("review_gate");
  }
  if (
    code === E33F_E33E_DEPOSIT_NOTE_CODE &&
    depositBasisDecisivelyNotChosen(resolveConservativeAnswers(facts))
  ) {
    add("retirement_basis");
  }

  return [...causes].map(([questionId, value]) => ({ questionId, value }));
}

function ReviewCauseList({
  language,
  facts,
  causes,
  onEditMissingInput,
}: {
  language: Language;
  facts: OracleFacts;
  causes: readonly DemonstratedReviewCause[];
  onEditMissingInput?: (questionId: string) => void;
}) {
  if (causes.length === 0) return null;
  return (
    <ul className="oracle-action-list">
      {causes.map((cause) => {
        const question = QUESTIONS[cause.questionId];
        const prompt = translate(
          language,
          questionPromptI18nKey(question, facts) as I18nKey,
        );
        return (
          <li key={cause.questionId} data-review-cause={cause.questionId}>
            <span>
              {cause.value === "unsure"
                ? translate(language, "outcome.review_cause_unsure", {
                    question: prompt,
                  })
                : translate(language, "outcome.review_cause_answer", {
                    question: prompt,
                    answer: formatFactDisplay(
                      language,
                      cause.questionId,
                      cause.value,
                    ),
                  })}
            </span>
            {onEditMissingInput && (
              <button
                type="button"
                className="oracle-confirmation__edit"
                aria-label={translate(
                  language,
                  "outcome.review_cause_edit_aria",
                  { question: prompt },
                )}
                onClick={() => onEditMissingInput(cause.questionId)}
              >
                {translate(language, "confirmation.edit")}
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ReviewReasonGroup({
  language,
  titleKey,
  reasons,
  facts,
  onEditMissingInput,
}: {
  language: Language;
  titleKey: I18nKey;
  reasons: readonly OutcomeReason[];
  facts: OracleFacts;
  onEditMissingInput?: (questionId: string) => void;
}) {
  if (reasons.length === 0) return null;
  return (
    <>
      <h2 className="oracle-outcome__section-title">
        {translate(language, titleKey)}
      </h2>
      <ReasonList
        language={language}
        reasons={reasons}
        causeFacts={facts}
        onEditMissingInput={onEditMissingInput}
      />
    </>
  );
}

// ENDING-ROUND E5 regex: matches the legacy engine-adapter.ts `reasonMessage()`
// fallback ("Verified reason: CODE" / "Alasan terverifikasi: CODE") — never
// a mapped SUPPORT_REASON_COPY sentence, which always reads as prose.
const GENERIC_SUPPORT_REASON_RE =
  /^(Verified reason|Alasan terverifikasi): [A-Z0-9_]+$/;

// A reason may name an official page as a bare https URL. Renders it as an
// anchor; everything else stays text. Only https is linked; trailing
// punctuation stays outside the link. React nodes only, never raw HTML.
const REASON_URL_RE = /https:\/\/[^\s<>"'`]+/g;
const REASON_URL_TRAILING_RE = /[.,;:!?)\]]+$/;

function linkifyReasonText(text: string): ReactNode {
  const nodes: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(REASON_URL_RE)) {
    const start = match.index ?? 0;
    const url = match[0].replace(REASON_URL_TRAILING_RE, "");
    if (url.length <= "https://".length) continue;
    if (start > last) nodes.push(text.slice(last, start));
    nodes.push(
      <a key={start} href={url} target="_blank" rel="noopener noreferrer">
        {url}
      </a>,
    );
    last = start + url.length;
  }
  if (nodes.length === 0) return text;
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function ReasonList({
  language,
  reasons,
  causeFacts,
  onEditMissingInput,
  variant,
}: {
  language: Language;
  reasons: readonly OutcomeReason[];
  /** Supplied under HUMAN_REVIEW, under NO_SUPPORTED_PATH (since A3'-M M4),
   * and for a candidate's `notes` (the edit row is how the visitor switches
   * basis): the interview whose answers may be shown as the demonstrated
   * cause of each reason. Absent on a candidate's `decisionReasons` — a
   * support reason is not something the applicant "caused". */
  causeFacts?: OracleFacts;
  onEditMissingInput?: (questionId: string) => void;
  /** ENDING-ROUND E5 (+extension): "support" and "no_path" are the only
   * variants whose reasons are built by `reason()`/`reasonMessage()`
   * (engine-adapter.ts) and can therefore surface the raw fallback —
   * review/condition reasons always have their own mapped, already-neutral
   * copy. Collapses every such fallback into ONE generic sentence — a
   * DIFFERENT sentence per variant, because "the assessment supports this
   * option" would assert support inside a NO_SUPPORTED_PATH result. */
  variant?: "support" | "no_path" | "review";
}) {
  if (reasons.length === 0) return null;
  const genericKey: I18nKey | undefined =
    variant === "support"
      ? ("outcome.reason_generic" as I18nKey)
      : variant === "no_path"
        ? ("outcome.reason_generic_no_path" as I18nKey)
        : undefined;
  let genericShown = false;
  const rows = reasons.flatMap((reason) => {
    const localizedText = localized(reason.message, language);
    if (
      genericKey &&
      (GENERIC_SUPPORT_REASON_RE.test(localizedText) ||
        localizedText === UNMAPPED_REASON_COPY[language])
    ) {
      if (genericShown) return [];
      genericShown = true;
      return [{ reason, text: translate(language, genericKey) }];
    }
    return [{ reason, text: localizedText }];
  });
  return (
    <ul className="oracle-reason-list">
      {rows.map(({ reason, text }) => (
        <li key={reason.code}>
          <span>{linkifyReasonText(text)}</span>
          {REVIEW_REASON_ELEMENTS[reason.code] && (
            <dl className="oracle-review-elements">
              {(
                [
                  ["rule", "outcome.review.element.rule"],
                  ["checked", "outcome.review.element.checked"],
                  ["prepare", "outcome.review.element.prepare"],
                  ["handling", "outcome.review.element.handling"],
                ] as const
              ).map(([field, labelKey]) => (
                <div key={field} className="oracle-review-elements__row">
                  <dt>{translate(language, labelKey as I18nKey)}</dt>
                  <dd>
                    {localized(
                      REVIEW_REASON_ELEMENTS[reason.code]![field],
                      language,
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {causeFacts && (
            <ReviewCauseList
              language={language}
              facts={causeFacts}
              causes={demonstratedReviewCauses(reason.code, causeFacts)}
              onEditMissingInput={onEditMissingInput}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

function AxisBadge({
  language,
  labelKey,
  status,
}: {
  language: Language;
  labelKey: I18nKey;
  status: AxisStatus;
}) {
  const Icon = STATUS_ICON[status];
  return (
    <div className="oracle-axis" data-status={status.toLowerCase()}>
      <span className="oracle-axis__label">
        {translate(language, labelKey)}
      </span>
      <span className="oracle-axis__value">
        <Icon aria-hidden="true" size={16} />
        {translate(language, `outcome.status.${status}` as I18nKey)}
      </span>
    </div>
  );
}

function Timeline({
  language,
  timeline,
}: {
  language: Language;
  timeline: OutcomeTimeline;
}) {
  if (timeline.status !== "AVAILABLE") {
    return (
      <p className="oracle-question__hint oracle-timeline__pending">
        {translate(language, "outcome.timeline_pending" as I18nKey)}
      </p>
    );
  }
  const { workingDaysMin: min, workingDaysMax: max } = timeline;
  if (min === 0 && max === 0) {
    return (
      <div className="oracle-timeline">
        <p>{translate(language, "outcome.timeline_none" as I18nKey)}</p>
      </div>
    );
  }
  const locale = localeFor(language);
  const from = formatIsoDateForDisplay(timeline.earliestDateIso, locale);
  const to = formatIsoDateForDisplay(timeline.latestDateIso, locale);
  const typical = typicalTimingText(language, min, max);
  return (
    <div className="oracle-timeline">
      {typical && <p>{typical}</p>}
      <p className="oracle-tabular-nums">
        {from === to
          ? translate(language, "outcome.timeline_if_today_single" as I18nKey, {
              date: from,
            })
          : translate(language, "outcome.timeline_if_today" as I18nKey, {
              from,
              to,
            })}
      </p>
      <p className="oracle-question__hint">
        {translate(language, "outcome.timeline_indicative" as I18nKey)}
      </p>
    </div>
  );
}

function durationLabel(
  language: Language,
  days: number,
  style: "permit" | "short",
): string {
  const years = days % 365 === 0;
  const count = years ? days / 365 : days;
  const key = years
    ? style === "permit"
      ? "outcome.duration_years"
      : "outcome.duration_label_years"
    : style === "permit"
      ? "outcome.duration_days"
      : "outcome.duration_label_days";
  return translate(language, key as I18nKey, { count });
}

function Price({
  language,
  price,
  duration,
  scope,
  priceScope,
}: {
  priceScope?: string;
  language: Language;
  price: OutcomePrice;
  duration?: OutcomeDuration;
  scope?: ReturnType<typeof stayCopy>;
}) {
  const caution = scope?.longer && (
    <>
      <span className="oracle-question__hint">{scope.condition}</span>{" "}
      <strong className="oracle-price__note">{scope.quote}</strong>
    </>
  );
  if (price.status !== "AVAILABLE") {
    return (
      <div className={scope ? "oracle-price" : undefined}>
        {scope && <p>{scope.initial}</p>}
        <p>{localized(price.message, language)}</p>
        {caution}
      </div>
    );
  }
  // VN-visit-V02 F012/F105: a zero price is "Free"/"Gratis", never
  // "IDR 0"/"Rp 0", and carries no "service included" note — there is no
  // fee to call all-inclusive. Non-zero prices render unchanged.
  const isFree = price.amount === 0;
  return (
    <div className="oracle-price">
      <span className="oracle-price__value oracle-tabular-nums">
        {isFree
          ? translate(language, "outcome.price_free" as I18nKey)
          : formatIDR(price.amount, language)}
      </span>
      {duration && (
        <span className="oracle-price__duration">
          {durationLabel(language, duration.selectedDays, "permit")}
        </span>
      )}
      {(priceScope || !isFree) && (
        <span className="oracle-price__note">
          {priceScope ?? translate(language, "outcome.price_all_inclusive")}
        </span>
      )}
      {duration?.options
        .filter((option) => !option.selected)
        .map((option) => (
          <span key={option.days} className="oracle-price__note">
            {option.amountIdr === null
              ? translate(language, "outcome.duration_quote", {
                  label: durationLabel(language, option.days, "short"),
                })
              : translate(language, "outcome.duration_alternative", {
                  label: durationLabel(language, option.days, "short"),
                  price:
                    option.amountIdr === 0
                      ? translate(language, "outcome.price_free")
                      : formatIDR(option.amountIdr, language),
                })}
          </span>
        ))}
      {duration?.renewal && (
        <span className="oracle-question__hint">
          {localized(duration.renewal, language)}
        </span>
      )}
      {duration?.extensionRequired && (
        <span className="oracle-question__hint">
          {translate(language, "outcome.duration_extension" as I18nKey)}
        </span>
      )}
      {caution}
      {!scope?.longer && duration?.longerStay && (
        <span className="oracle-question__hint">
          {localized(duration.longerStay, language)}
        </span>
      )}
      {price.validUntilIso && (
        <span className="oracle-question__hint">
          {translate(language, "outcome.price_valid_until" as I18nKey, {
            date: formatAssessmentDate(price.validUntilIso, language),
          })}
        </span>
      )}
    </div>
  );
}

// This is an extra guide for cards without document rows. A visa's
// checklist cannot establish requirements for an in-country change of
// status. Keep the engine's eligibility decision and documents intact.
function FamilyFilingGuide({
  language,
  code,
  facts,
}: {
  language: Language;
  code: "E31E" | "E31H";
  facts?: OracleFacts;
}) {
  const channel = facts?.application_channel;
  const intent = facts?.wants_onshore_conversion;
  const location = facts?.in_indonesia;
  const initial =
    (location === "no" &&
      (channel === undefined || channel === "OFFSHORE") &&
      (intent === undefined || intent === "no")) ||
    (location === "yes" && channel === "OFFSHORE" && intent === "no");

  if (initial) {
    return (
      <section>
        <h3 className="oracle-outcome__section-title">
          {translate(language, "outcome.family_initial_title")}
        </h3>
        <p>
          {translate(language, "outcome.family_filing_statement")}{" "}
          {translate(
            language,
            code === "E31E"
              ? "outcome.family_filing_child"
              : "outcome.family_filing_parent",
          )}
        </p>
        <a
          href={`https://www.imigrasi.go.id/wna/daftar-visa-indonesia/${code}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          {translate(language, "outcome.family_filing_source")}
        </a>
      </section>
    );
  }

  const permit = facts?.current_status_code;
  if (
    location === "yes" &&
    channel === "ONSHORE_CONVERSION" &&
    intent === "yes" &&
    facts?.holds_stay_permit === "no" &&
    facts.stay_permit_code === undefined &&
    (permit === "C1" ||
      permit === "C2" ||
      permit === "C6" ||
      permit === "ITK_FROM_VISIT_C" ||
      permit === "ITK_FROM_VISIT_D")
  ) {
    return (
      <section>
        <h3 className="oracle-outcome__section-title">
          {translate(language, "outcome.family_change_title")}
        </h3>
        <p>{translate(language, "outcome.family_change_check")}</p>
        <a
          href="https://www.imigrasi.go.id/id/saat-berada-di-indonesia"
          target="_blank"
          rel="noopener noreferrer"
        >
          {translate(language, "outcome.family_change_source")}
        </a>
        <p className="oracle-question__hint">
          <a
            href="https://peraturan.bpk.go.id/Download/330147/Permenkumham%20Nomor%2022%20Tahun%202023.pdf#page=98"
            target="_blank"
            rel="noopener noreferrer"
          >
            Permenkumham 22/2023, {language === "id" ? "Pasal" : "Art."} 168
          </a>
          {" · "}
          {language === "id" ? "Berlaku" : "Effective"} 2023-08-24
          {" · "}
          {language === "id" ? "Diperiksa" : "Checked"} 2026-12-30
        </p>
      </section>
    );
  }

  return (
    <section>
      <h3 className="oracle-outcome__section-title">
        {translate(language, "outcome.family_method_title")}
      </h3>
      <p>{translate(language, "outcome.family_method_check")}</p>
    </section>
  );
}

function CandidateCard({
  language,
  candidate,
  index,
  total,
  checkedDocs,
  onToggleDoc,
  onReturnToPaths,
  facts,
  onEditMissingInput,
}: {
  language: Language;
  candidate: OutcomeCandidate;
  /** ENDING-ROUND E4: zero-based position among the candidates shown —
   * renders as the "01/02…" index, replacing the removed "Rank N" chip. */
  index: number;
  total: number;
  checkedDocs: ReadonlySet<string>;
  onToggleDoc: (key: string) => void;
  onReturnToPaths: () => void;
  facts?: OracleFacts;
  onEditMissingInput?: (questionId: string) => void;
}) {
  const [method, setMethod] = useState<B1Method | null>(null);
  const scope = stayCopy(language, candidate.initialStay);
  const methods = filingMethods(candidate.code, candidate.documents);
  const hasMethods = !!methods;
  const documents = methods && method ? methods[method] : candidate.documents;
  const progress = (items: OutcomeCandidate["documents"]) => {
    const done = items.filter((doc) =>
      checkedDocs.has(`${candidate.id}:${doc.id}`),
    ).length;
    return (
      <span
        key={language}
        className="oracle-documents__progress oracle-tabular-nums oracle-no-print"
        aria-live={hasMethods && !method ? "off" : "polite"}
        aria-atomic="true"
      >
        <span aria-hidden="true">
          {done} / {items.length}
        </span>
        <progress aria-hidden="true" value={done} max={items.length} />
        <span className="oracle-sr-only">
          {translate(language, "outcome.checked", {
            code: candidate.code,
            done,
            total: items.length,
          })}
        </span>
      </span>
    );
  };
  return (
    <article className="oracle-candidate-card">
      <header className="oracle-candidate-card__header">
        <div className="oracle-candidate-card__row">
          <p className="oracle-eyebrow">{candidate.code}</p>
          {total > 1 && (
            <span className="oracle-candidate-card__index oracle-tabular-nums">
              {translate(language, "outcome.path_counter" as I18nKey, {
                index: index + 1,
                total,
              })}
            </span>
          )}
        </div>
        <h2
          className="oracle-candidate-card__title"
          tabIndex={-1}
          data-path-title={index}
        >
          {candidateDisplayName(
            candidate.code,
            localized(candidate.name, language),
          )}
        </h2>
      </header>
      {candidate.tagline && (
        <p className="oracle-question__hint">
          {localized(candidate.tagline, language)}
        </p>
      )}

      {candidate.notes && candidate.notes.length > 0 && (
        <div className="oracle-candidate-card__notes">
          <ReasonList
            language={language}
            reasons={candidate.notes}
            causeFacts={facts}
            onEditMissingInput={onEditMissingInput}
          />
        </div>
      )}

      <div className="oracle-candidate-card__details">
        <section>
          {candidate.price.status === "AVAILABLE" && (
            <h3 className="oracle-outcome__section-title">
              <Wallet aria-hidden="true" size={18} />
              {candidate.priceScope
                ? translate(language, "outcome.visa_application_price")
                : scope?.longer
                  ? scope.priceLabel
                  : translate(language, "outcome.price_label")}
            </h3>
          )}
          <Price
            language={language}
            price={candidate.price}
            duration={candidate.duration}
            priceScope={
              candidate.priceScope
                ? localized(candidate.priceScope, language)
                : undefined
            }
            scope={scope}
          />
        </section>
        <section>
          <h3 className="oracle-outcome__section-title">
            <CalendarClock aria-hidden="true" size={18} />
            {translate(language, "outcome.timeline_title")}
          </h3>
          <Timeline language={language} timeline={candidate.timeline} />
        </section>
      </div>

      {/* ENDING-ROUND E4: axis badges + support reasons behind ONE closed
          disclosure — the prototype ending never showed a provenance wall
          by default; a visitor who wants the mechanics opens it. */}
      <details className="oracle-candidate__why">
        <summary>{translate(language, "outcome.why_fits" as I18nKey)}</summary>
        <div className="oracle-axis-grid">
          <AxisBadge
            language={language}
            labelKey={"outcome.axis.legal" as I18nKey}
            status={candidate.legal.status}
          />
          {candidate.operational.status !== "UNKNOWN" && (
            <AxisBadge
              language={language}
              labelKey={"outcome.axis.operational" as I18nKey}
              status={candidate.operational.status}
            />
          )}
          {candidate.service.status !== "UNKNOWN" && (
            <AxisBadge
              language={language}
              labelKey={"outcome.axis.service" as I18nKey}
              status={candidate.service.status}
            />
          )}
        </div>
        <ReasonList
          language={language}
          reasons={candidate.decisionReasons}
          variant="support"
        />
      </details>

      {candidate.documents.length === 0 &&
        (candidate.code === "E31E" || candidate.code === "E31H") && (
          <FamilyFilingGuide
            language={language}
            code={candidate.code}
            facts={facts}
          />
        )}

      {candidate.documents.length > 0 && (
        <section className="oracle-documents">
          <div className="oracle-documents__heading">
            <h3 className="oracle-outcome__section-title">
              <FileCheck aria-hidden="true" size={18} />
              {translate(language, "outcome.checklist_title")}
            </h3>
            {!hasMethods && progress(documents)}
          </div>
          {hasMethods && (
            <fieldset className="oracle-filing-method">
              <legend>{translate(language, "outcome.b1_method")}</legend>
              <div>
                {B1_METHODS.map((m) => (
                  <button
                    type="button"
                    key={m}
                    aria-pressed={method === m}
                    onClick={() => setMethod(method === m ? null : m)}
                  >
                    {translate(
                      language,
                      m === "online"
                        ? "outcome.b1_online"
                        : "outcome.b1_arrival",
                    )}
                    {(!method || method === m) && progress(methods[m])}
                  </button>
                ))}
              </div>
            </fieldset>
          )}
          {methods?.arrival.some((doc) => doc.id.endsWith(":border")) && (
            <p className="oracle-question__hint">
              {language === "id"
                ? "Periksa syarat tiket dan pengecualian bagi awak alat angkut."
                : "Check the ticket requirement and crew exception."}{" "}
              <a
                href={B1_TICKET_SOURCE.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {B1_TICKET_SOURCE.title}
              </a>{" "}
              · {language === "id" ? "Berlaku" : "Effective"}{" "}
              {B1_TICKET_SOURCE.effective} ·{" "}
              {language === "id" ? "Diperiksa" : "Checked"}{" "}
              {B1_TICKET_SOURCE.checked}
            </p>
          )}
          <fieldset className="oracle-checklist oracle-checklist-doc--checkable">
            <legend className="oracle-sr-only">
              {translate(language, "outcome.checklist_title")}
            </legend>
            {documents.map((document) => {
              const key = `${candidate.id}:${document.id}`;
              return (
                <label key={document.id} className="oracle-checklist__item">
                  <input
                    type="checkbox"
                    checked={checkedDocs.has(key)}
                    onChange={() => onToggleDoc(key)}
                  />
                  <span>
                    {localized(document.label, language)}
                    {document.status !== "REQUIRED" && (
                      <small>
                        {translate(
                          language,
                          `outcome.document_status.${document.status}` as I18nKey,
                        )}
                      </small>
                    )}
                  </span>
                </label>
              );
            })}
          </fieldset>
          <a
            href={`https://www.imigrasi.go.id/wna/daftar-visa-indonesia/${encodeURIComponent(candidate.code)}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            {translate(language, "outcome.family_filing_source")}
            <ExternalLink size={16} aria-hidden="true" />
          </a>
        </section>
      )}

      {candidate.code === "C12" && candidate.c12Extension && (
        <section>
          <h3 className="oracle-outcome__section-title">
            {translate(language, "outcome.c12_extension_title")}
          </h3>
          <p>{translate(language, "outcome.c12_extension_180")}</p>
          <p>{translate(language, "outcome.c12_extension_60")}</p>
        </section>
      )}
      {investmentReferences(candidate, language).map((ref) => (
        <p className="oracle-question__hint" key={ref.url}>
          <a href={ref.url} target="_blank" rel="noopener noreferrer">
            {ref.title}
          </a>
          {" · "}
          {ref.detail}
        </p>
      ))}

      {candidate.prohibitedActivities.length > 0 && (
        <section className="oracle-candidate__prohibited">
          <h3 className="oracle-outcome__section-title">
            <CircleAlert aria-hidden="true" size={18} />
            {translate(language, "outcome.prohibited_title")}
          </h3>
          <ul className="oracle-reason-list">
            {candidate.prohibitedActivities.map((item, itemIndex) => (
              <li key={`${itemIndex}:${item.en}`}>
                {localized(item, language)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {total > 1 && (
        <button
          type="button"
          className="oracle-question__back oracle-no-print"
          onClick={onReturnToPaths}
        >
          <ArrowUp size={16} aria-hidden="true" />
          {translate(language, "outcome.back_to_paths")}
        </button>
      )}
    </article>
  );
}

function referralPreparation(facts: OracleFacts): I18nKey {
  switch (facts.category) {
    case "business":
      return "outcome.prepare_business_activity";
    case "invest":
      return "outcome.prepare_investment";
    case "diaspora":
      return "outcome.prepare_diaspora";
    default:
      return "outcome.prepare_activity";
  }
}

export function OutcomeSheet({
  language,
  outcome,
  facts,
  onSelectCategory,
  onCheckStay,
  onEditMissingInput,
  onAskMissingInput,
  handoffSlot,
}: OutcomeSheetProps) {
  const rows = answerRows(language, facts);
  const bridgeCheck =
    facts.category === "other" && facts.other_purpose === "permit_transition"
      ? transitionalPermitCheck(
          facts,
          outcome.provenance === "ENGINE"
            ? new Date(outcome.assessment.effectiveAtIso)
            : new Date(),
        )
      : null;
  const bridgeQuestion = transitionalPermitQuestion(bridgeCheck, facts);
  const channelConflict =
    bridgeQuestion === "application_channel" &&
    facts.application_channel === "ONSHORE_CONVERSION";
  const noPathWithoutAlternative = isNoPathWithoutDoors(outcome);
  // Collapse repeated fallback copy only in this view. The adapter retains
  // every missing fact code for SHADOW parity; each editable row stays distinct.
  const showWorkAssessment = shouldOfferWorkAssessment(outcome, facts);
  // The engine keeps alternatives for a change of purpose. While the visitor
  // is still planning paid work, keep both the switch and its pointer hidden.
  const nextSteps = showWorkAssessment
    ? outcome.nextSteps.filter((step) => step.id !== "see-open-door")
    : outcome.nextSteps;
  const nextInput =
    outcome.state === "NEEDS_INPUT" ? outcome.nextInput : undefined;
  const fallbackMessages = new Set<string>();
  const visibleMissingInputs =
    outcome.state === "NEEDS_INPUT"
      ? (nextInput ? [nextInput] : outcome.missingInputs).filter((input) => {
          if (showWorkAssessment && input.questionId === "sponsor_category")
            return false;
          if (input.questionId) return true;
          const message = localized(input.message, language);
          if (fallbackMessages.has(message)) return false;
          fallbackMessages.add(message);
          return true;
        })
      : [];
  const reviewReasons =
    outcome.state === "HUMAN_REVIEW_REQUIRED" ? outcome.reviewReasons : [];
  const systemReviewReasons = reviewReasons.filter((reason) =>
    SYSTEM_REVIEW_REASON_CODES.has(reason.code),
  );
  const caseReviewReasons = reviewReasons.filter(
    (reason) => !SYSTEM_REVIEW_REASON_CODES.has(reason.code),
  );
  // D23 "OPTION B-STUDIO": this hold is never introduced as needing a
  // person's judgment — it routes to a self-serve calculator. Scoped to the
  // case where this is the ONLY review reason: a case that ALSO carries a
  // different hold still needs the generic body and the normal groups for
  // that other reason. Delegates to `engine-adapter.ts`'s
  // `isSecondHomeStudioOnly` so this component and `VerdictReveal` (via
  // `OracleShell`) agree on the SAME outcome rather than two computations
  // drifting apart.
  const studioOnly = isSecondHomeStudioOnly(outcome);
  const carriesSecondHomeStudio = reviewReasons.some(
    (reason) => reason.code === SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
  );
  const [checkedDocs, setCheckedDocs] = useState<Set<string>>(new Set());
  const [shareState, setShareState] = useState<
    "idle" | "copied" | "shared" | "failed"
  >("idle");
  const study = getStudyPresentation(outcome, facts);
  const visitDays = /^\d+$/.test(facts.stay_days ?? "")
    ? Number(facts.stay_days)
    : 0;
  const simpleVisit =
    outcome.provenance === "ENGINE" &&
    outcome.conditions.length === 0 &&
    facts.category === "tourism" &&
    facts.in_indonesia === "no" &&
    facts.trip_scope === "single" &&
    facts.entry_pattern === "SINGLE" &&
    visitDays > 0 &&
    visitDays <= 60 &&
    study.candidates.length === 2 &&
    study.candidates.every(
      (candidate) =>
        candidate.legal.status === "SUPPORTED" &&
        candidate.operational.status !== "TEMPORARILY_UNAVAILABLE",
    );
  const social = socialActivityCheck(facts);
  const summary = buildShareSummary(
    language,
    outcome,
    study,
    social,
    showWorkAssessment,
  );

  const copySummary = async () => {
    try {
      await navigator.clipboard.writeText(summary);
      setShareState("copied");
    } catch {
      setShareState("failed");
    }
  };

  const shareSummary = async () => {
    try {
      if (navigator.share) {
        await navigator.share({
          title: translate(language, "outcome.share_title" as I18nKey),
          text: summary,
        });
        setShareState("shared");
        return;
      }
      await copySummary();
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      setShareState("failed");
    }
  };

  const toggleDoc = (key: string) => {
    setCheckedDocs((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const bridgeGuidance = facts.category === "other" &&
    facts.other_purpose === "permit_transition" && (
      <section
        aria-label={translate(
          language,
          "q.other_purpose.opt.permit_transition",
        )}
      >
        {bridgeCheck && (
          <p>
            {translate(
              language,
              channelConflict ? "bridge.channel_conflict" : bridgeCheck,
            )}
          </p>
        )}
        {noPathWithoutAlternative &&
          bridgeQuestion &&
          facts[bridgeQuestion] !== undefined &&
          onEditMissingInput && (
            <button
              type="button"
              className="oracle-confirmation__edit"
              onClick={() => onEditMissingInput(bridgeQuestion)}
            >
              {translate(language, "outcome.review_named_answer", {
                question: translate(
                  language,
                  questionPromptI18nKey(
                    QUESTIONS[bridgeQuestion],
                    facts,
                  ) as I18nKey,
                ),
              })}
            </button>
          )}
        <p>{translate(language, "bridge.documents")}</p>
        <ul className="oracle-source-list">
          <li>
            <a
              href="https://depok.imigrasi.go.id/direktorat-jenderal-imigrasi-berlakukan-bridging-visa/"
              target="_blank"
              rel="noopener noreferrer"
            >
              {translate(language, "bridge.source")}{" "}
              <ExternalLink aria-hidden="true" size={14} />
            </a>
          </li>
        </ul>
      </section>
    );

  const outcomeRootRef = useRef<HTMLDivElement>(null);
  function focusPath(target: "link" | "title", index: number) {
    const element = outcomeRootRef.current?.querySelector<HTMLElement>(
      `[data-path-${target}="${index}"]`,
    );
    element?.focus({ preventScroll: true });
    element?.scrollIntoView?.({ block: "start" });
  }

  // F1 fix (ORACLE-PROD-20260927 delta, gate finding 1): a closed
  // `<details>` hides its content through the browser's own UA "details
  // content" slot, not through each child's `display` — the print CSS
  // alone (`> *:not(summary) { display:block !important }`) can never
  // reveal it, confirmed empirically in Chromium (both screenshot and PDF
  // text). This listens for the REAL `window.print()` path (the "Print /
  // save as PDF" button below fires `beforeprint`/`afterprint` like any
  // browser print) and opens every closed disclosure inside THIS sheet
  // right before printing, closing again afterward — but only the ones it
  // opened itself, so a disclosure the visitor already had open stays
  // open. React never controls `open` here (no `open` prop on either
  // `<details>`), so mutating the DOM property directly is safe.
  useEffect(() => {
    const root = outcomeRootRef.current;
    if (!root) return;
    let openedByPrint: HTMLDetailsElement[] = [];

    const handleBeforePrint = () => {
      const details = root.querySelectorAll<HTMLDetailsElement>(
        "details.oracle-candidate__why, details.oracle-outcome__legal",
      );
      openedByPrint = [];
      details.forEach((node) => {
        if (!node.open) {
          node.open = true;
          openedByPrint.push(node);
        }
      });
    };
    const handleAfterPrint = () => {
      for (const node of openedByPrint) {
        if (node.isConnected) node.open = false;
      }
      openedByPrint = [];
    };

    window.addEventListener("beforeprint", handleBeforePrint);
    window.addEventListener("afterprint", handleAfterPrint);
    return () => {
      window.removeEventListener("beforeprint", handleBeforePrint);
      window.removeEventListener("afterprint", handleAfterPrint);
    };
  }, []);

  return (
    <div className="oracle-outcome" ref={outcomeRootRef}>
      {/* A HUMAN_REVIEW_REQUIRED state already gets its own honest,
          complete explanation below (outcome.human_review_body + the
          review reasons) regardless of provenance — a generic non-ENGINE
          origin notice on top of it would repeat "this is a hold, not a
          decision" next to a section explaining a decision genuinely was
          made and flagged for review. Skip it only for that state. */}
      {outcome.provenance !== "ENGINE" &&
        outcome.state !== "HUMAN_REVIEW_REQUIRED" && (
          <section
            className="oracle-origin-notice"
            data-provenance={outcome.provenance.toLowerCase()}
            role="status"
          >
            <ShieldCheck aria-hidden="true" size={20} />
            <div>
              <h2 className="oracle-outcome__section-title">
                {translate(
                  language,
                  `outcome.provenance.${outcome.provenance}.title` as I18nKey,
                )}
              </h2>
              <p>
                {translate(
                  language,
                  `outcome.provenance.${outcome.provenance}.body` as I18nKey,
                )}
              </p>
            </div>
          </section>
        )}

      {showWorkAssessment && (
        <section>
          {(!facts.sponsor_category || facts.sponsor_category === "unsure") && (
            <p>{translate(language, "q.sponsor_category.work")}</p>
          )}
          {onSelectCategory && (
            <button
              type="button"
              className="oracle-option-card oracle-submit"
              onClick={() => onSelectCategory("work")}
            >
              {translate(language, "q.category.opt.work")}
              <ArrowRight size={18} aria-hidden="true" />
            </button>
          )}
        </section>
      )}

      {outcome.state === "NO_SUPPORTED_PATH" && (
        <section>
          {noPathWithoutAlternative && bridgeGuidance}
          {noPathWithoutAlternative && social && (
            <SocialActivityReview language={language} check={social} />
          )}
          {noPathWithoutAlternative &&
            !bridgeGuidance &&
            !social &&
            outcome.noPathReasons.some(
              (reason) => reason.code === "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
            ) && <p>{translate(language, referralPreparation(facts))}</p>}
          {!showWorkAssessment && !noPathWithoutAlternative && (
            <p>{translate(language, "outcome.no_path_body")}</p>
          )}
          {/* ENDING-ROUND E5 (extended): `noPathReasons` is built by the SAME
              `reason()`/`reasonMessage()` pipeline as a candidate's support
              reasons (engine-adapter.ts) and falls back to the identical raw
              "Verified reason: CODE" text for an unmapped code — verified on
              screen (a live NO_SUPPORTED_PATH render showed "Verified
              reason: NO_SUPPORTED_PATH"). Same filter, same reason. */}
          <ReasonList
            language={language}
            reasons={outcome.noPathReasons}
            causeFacts={facts}
            onEditMissingInput={onEditMissingInput}
            variant="no_path"
          />
          {onCheckStay && (
            <button
              type="button"
              className="oracle-confirmation__edit oracle-no-print"
              onClick={onCheckStay}
            >
              {language === "en"
                ? "Check length of stay"
                : "Periksa lama tinggal"}
            </button>
          )}
          {social && !noPathWithoutAlternative && (
            <SocialActivityReview language={language} check={social} />
          )}
          {!showWorkAssessment && outcome.alternatives.length > 0 && (
            <>
              <h2 className="oracle-outcome__section-title">
                {translate(language, "outcome.alternatives_title")}
              </h2>
              <p>{translate(language, "outcome.alternatives_intro")}</p>
              <ul className="oracle-action-list oracle-no-print">
                {outcome.alternatives.map((alternative) => {
                  // The product code is the headline when the door names one:
                  // "Tourist Visit Visa (C1)" is the answer a dead end owes
                  // the visitor, and the tile name alone never was.
                  const title = alternative.productName
                    ? localized(alternative.productName, language)
                    : translate(
                        language,
                        `q.category.opt.${alternative.category}` as I18nKey,
                      );
                  const body = alternative.message
                    ? localized(alternative.message, language)
                    : undefined;
                  const key = `${alternative.category}:${alternative.productCode ?? ""}`;
                  // A door nothing answerable opens is a SENTENCE, never a
                  // button: the button would restart an interview that ends
                  // in exactly the same place.
                  // `oracle.css` is READ-ONLY by ruling, so the two-line
                  // shape (product name, then why that door is open) is set
                  // inline here rather than by a new class.
                  const lines = (
                    <span>
                      <strong>{title}</strong>
                      {body && (
                        <span
                          style={{ display: "block", marginTop: "0.35rem" }}
                        >
                          {body}
                        </span>
                      )}
                    </span>
                  );
                  if (alternative.actionable === false) {
                    return (
                      <li key={key} style={{ padding: "0.5rem 0" }}>
                        {lines}
                      </li>
                    );
                  }
                  return (
                    <li key={key}>
                      <button
                        type="button"
                        className="oracle-option-card"
                        onClick={() => onSelectCategory?.(alternative.category)}
                      >
                        {lines}
                        <ArrowRight aria-hidden="true" size={18} />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </section>
      )}

      {/* Slice A2 (PLAN VISA-ORACLE-DW-20260919 §1.6, R-SEQ): `notices[]`
          rendered with the verdict, never behind a disclosure glyph — one
          section shared by every state that can carry a condition, since
          the backend places no state constraint on this channel. */}
      {outcome.conditions.length > 0 && (
        // S6 (GATE-A2-REPORT-6849 LOW-4): `aria-labelledby` names this
        // region, matching the `oracle-supported-paths-title` pattern below
        // — `oracle-outcome__conditions` itself carries no CSS rule by
        // design (Track C owns `oracle.css`; this class is a query hook
        // for tests only).
        <section
          className="oracle-outcome__conditions"
          aria-labelledby="oracle-conditions-title"
        >
          <h2
            id="oracle-conditions-title"
            className="oracle-outcome__section-title"
          >
            {translate(language, "outcome.conditions.title")}
          </h2>
          <p>{translate(language, "outcome.conditions.intro")}</p>
          <ReasonList language={language} reasons={outcome.conditions} />
        </section>
      )}

      {rows.length > 0 && (
        <section className="oracle-print-only">
          <h2 className="oracle-outcome__section-title">
            {translate(language, "confirmation.your_answers")}
          </h2>
          <div className="oracle-confirmation__group">
            {rows.map((row) => (
              <div key={row.id} className="oracle-confirmation__row">
                <span className="oracle-confirmation__label">{row.label}</span>
                <span className="oracle-confirmation__value">{row.value}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {outcome.state === "NEEDS_INPUT" &&
        (!showWorkAssessment || visibleMissingInputs.length > 0) && (
          <section>
            <p>
              {translate(
                language,
                nextInput?.questionId
                  ? "outcome.next_detail"
                  : "outcome.needs_input_body",
              )}
            </p>
            <ul className="oracle-action-list">
              {visibleMissingInputs.map((input) => {
                const hint = evidenceHint(input.questionId, facts);
                return (
                  <li key={input.code}>
                    <span>
                      {hint
                        ? translate(language, hint)
                        : localized(input.message, language)}
                    </span>
                    {nextInput?.why && input === nextInput && !hint && (
                      <p>{localized(nextInput.why, language)}</p>
                    )}
                    {/* A never-asked question is ANSWERED, not edited: the
                    interview appends it and keeps everything already
                    given. An already-asked one keeps the pre-existing
                    Edit, which truncates back to it. Never both. */}
                    {input.questionId &&
                      !hint &&
                      (input.followUp
                        ? onAskMissingInput && (
                            <button
                              type="button"
                              className="oracle-confirmation__edit"
                              onClick={() =>
                                onAskMissingInput(input.questionId!)
                              }
                            >
                              {translate(
                                language,
                                "outcome.answer_missing_input",
                              )}
                            </button>
                          )
                        : onEditMissingInput && (
                            <button
                              type="button"
                              className="oracle-confirmation__edit"
                              onClick={() =>
                                onEditMissingInput(input.questionId!)
                              }
                            >
                              {translate(language, "confirmation.edit")}
                            </button>
                          ))}
                  </li>
                );
              })}
            </ul>
          </section>
        )}

      {outcome.state === "HUMAN_REVIEW_REQUIRED" && (
        <section>
          {/* D23 "OPTION B-STUDIO": SECOND_HOME_BELOW_THRESHOLD_STUDIO is
              never introduced as "a person will check" — it routes to a
              self-serve calculator, not a person. The generic body and the
              two ReviewReasonGroup headings ("What a person will check...")
              are both about a HUMAN reviewing, so both are skipped when this
              is the only review reason; the reason's own copy (from
              REVIEW_REASON_COPY) still renders via ReasonList below, plus an
              explicit link to the Studio. A case that ALSO carries a
              different hold keeps the generic body and normal groups, and
              still gets the Studio link. */}
          {studioOnly ? (
            <>
              <ReasonList
                language={language}
                reasons={caseReviewReasons}
                causeFacts={facts}
                onEditMissingInput={onEditMissingInput}
              />
              {/* `oracle.css` is READ-ONLY by ruling (see the comment on the
                  NO_SUPPORTED_PATH door-tile alternatives below) — this
                  reuses the SAME `.oracle-option-card` class those "door"
                  tiles use rather than a bare link in a paragraph: it is a
                  primary next-action tile (44px target, visible hover/focus
                  via the global `:focus-visible` rule), and the Studio link
                  is exactly that — a door onward, not a footnote. */}
              <a
                href={SECOND_HOME_STUDIO_URL}
                className="oracle-option-card"
                style={{ width: "fit-content", marginTop: "var(--space-4)" }}
              >
                {translate(language, "outcome.second_home_studio_link")}
                <ArrowRight aria-hidden="true" size={18} />
              </a>
            </>
          ) : (
            <>
              <p>{translate(language, "outcome.human_review_body")}</p>
              <ReviewReasonGroup
                language={language}
                titleKey={"outcome.review_group_case.title" as I18nKey}
                reasons={caseReviewReasons}
                facts={facts}
                onEditMissingInput={onEditMissingInput}
              />
              <ReviewReasonGroup
                language={language}
                titleKey={"outcome.review_group_system.title" as I18nKey}
                reasons={systemReviewReasons}
                facts={facts}
                onEditMissingInput={onEditMissingInput}
              />
              {carriesSecondHomeStudio && (
                <a
                  href={SECOND_HOME_STUDIO_URL}
                  className="oracle-option-card"
                  style={{
                    width: "fit-content",
                    marginTop: "var(--space-4)",
                  }}
                >
                  {translate(language, "outcome.second_home_studio_link")}
                  <ArrowRight aria-hidden="true" size={18} />
                </a>
              )}
            </>
          )}
        </section>
      )}

      {outcome.state === "TEMPORARILY_UNAVAILABLE" && (
        <section>
          <p>{localized(outcome.outage.message, language)}</p>
          <p className="oracle-question__hint">
            {translate(
              language,
              outcome.outage.retryable
                ? ("outcome.retryable" as I18nKey)
                : ("outcome.not_retryable" as I18nKey),
            )}
          </p>
        </section>
      )}

      {!noPathWithoutAlternative && bridgeGuidance}
      {study.familyCheck && (
        <p role="note" data-family-check="">
          {localized(study.familyCheck, language)}
        </p>
      )}
      <EducationDocumentReview language={language} presentation={study} />

      {social && outcome.state !== "NO_SUPPORTED_PATH" && (
        <SocialActivityReview language={language} check={social} />
      )}
      {outcome.state === "SUPPORTED_CANDIDATES" && !study.primary && (
        <section aria-labelledby="oracle-supported-paths-title">
          <h2
            id="oracle-supported-paths-title"
            className="oracle-outcome__section-title"
          >
            {translate(language, "outcome.supported_paths" as I18nKey)}
          </h2>
          {study.candidates.length > 1 && (
            <nav
              className="oracle-path-links oracle-no-print"
              aria-labelledby="oracle-supported-paths-title"
            >
              {study.candidates.map((candidate, index) => (
                <button
                  key={candidate.id}
                  type="button"
                  data-path-link={index}
                  aria-label={translate(language, "outcome.jump_to", {
                    code: candidate.code,
                  })}
                  onClick={() => focusPath("title", index)}
                >
                  {candidate.code} <ArrowDown size={16} aria-hidden="true" />
                </button>
              ))}
            </nav>
          )}
          {study.candidates.some((candidate) => candidate.code === "B1") &&
            study.candidates.some((candidate) => candidate.code === "C1") &&
            (simpleVisit ? (
              <p>
                <strong>
                  {translate(language, "outcome.visit_length", {
                    days: visitDays,
                  })}
                </strong>{" "}
                {translate(language, "outcome.short_comparison")}
              </p>
            ) : (
              <p>
                {translate(language, "outcome.b1_c1_comparison", {
                  duration: /^\d+$/.test(facts.stay_days ?? "")
                    ? translate(language, "outcome.visit_duration", {
                        days: facts.stay_days,
                      })
                    : "",
                })}
              </p>
            ))}
          <div className="oracle-candidate-list">
            {study.candidates.map((candidate, index) => (
              <CandidateCard
                key={candidate.id}
                language={language}
                candidate={candidate}
                index={index}
                total={study.candidates.length}
                checkedDocs={checkedDocs}
                onToggleDoc={toggleDoc}
                onReturnToPaths={() => focusPath("link", index)}
                facts={facts}
                onEditMissingInput={onEditMissingInput}
              />
            ))}
          </div>
        </section>
      )}

      {outcome.provenance === "ENGINE" &&
        outcome.state === "SUPPORTED_CANDIDATES" &&
        !outcome.candidates.some((candidate) => candidate.code === "D12") && (
          <D12VisitOption
            language={language}
            facts={facts}
            onSelectCategory={onSelectCategory}
          />
        )}

      {!study.primary && (
        <section>
          <h2 className="oracle-outcome__section-title">
            {translate(language, "outcome.next_steps_title")}
          </h2>
          <ol className="oracle-next-steps">
            {nextSteps.map((step, index) => (
              <li key={step.id}>
                <span className="oracle-next-steps__index oracle-tabular-nums">
                  {index + 1}
                </span>
                <span>
                  <strong>{localized(step.title, language)}</strong>
                  {step.body && <small>{localized(step.body, language)}</small>}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {handoffSlot && (
        <div className="oracle-handoff-slot oracle-no-print">{handoffSlot}</div>
      )}

      {/* The existing beforeprint handler opens this disclosure. Dates
          print even when the visitor has not expanded them on screen. */}
      {outcome.sources.length > 0 && (
        <SourceReferences
          key={outcome.assessment?.publicId ?? outcome.state}
          sources={outcome.sources}
          candidates={study.candidates}
          language={language}
        />
      )}

      <section className="oracle-receipt">
        <h2 className="oracle-outcome__section-title">
          {translate(language, "outcome.assumptions_receipt_title")}
        </h2>
        {outcome.assumptions.length === 0 ? (
          <p>{translate(language, "outcome.assumptions_receipt_empty")}</p>
        ) : (
          <ul>
            {outcome.assumptions.map((assumption) => (
              <li key={assumption.id}>
                {/* Never the raw `assumption.<id>` key: an unsure answer
                    whose question has no dedicated copy still gets the
                    generic sentence, with the question named in it. */}
                {assumption.message
                  ? localized(assumption.message, language)
                  : assumptionDisplay(language, assumption.questionId, facts)}
              </li>
            ))}
          </ul>
        )}
        {outcome.assessment && (
          <p className="oracle-print-only oracle-tabular-nums">
            {translate(
              language,
              (outcome.sources.length > 0
                ? "outcome.checked_on"
                : "outcome.checked_on_plain") as I18nKey,
              {
                date: formatAssessmentDate(
                  outcome.assessment.evaluatedAtIso,
                  language,
                ),
              },
            )}
          </p>
        )}
      </section>

      <section className="oracle-outcome-actions oracle-no-print">
        <button
          type="button"
          className="oracle-print-cta"
          onClick={() => window.print()}
        >
          <Printer aria-hidden="true" size={18} />
          {translate(language, "outcome.print_cta")}
        </button>
        <button
          type="button"
          className="oracle-copy-cta"
          onClick={() => void shareSummary()}
        >
          <Share2 aria-hidden="true" size={18} />
          {translate(language, "outcome.share_cta" as I18nKey)}
        </button>
        <button
          type="button"
          className="oracle-copy-cta"
          onClick={() => void copySummary()}
        >
          {shareState === "copied" ? (
            <Check aria-hidden="true" size={18} />
          ) : (
            <Copy aria-hidden="true" size={18} />
          )}
          {translate(language, "outcome.copy_cta")}
        </button>
        <span role="status" aria-live="polite" className="oracle-sr-only">
          {shareState === "copied"
            ? translate(language, "outcome.copy_confirmed")
            : shareState === "shared"
              ? translate(language, "outcome.share_confirmed" as I18nKey)
              : shareState === "failed"
                ? translate(language, "outcome.copy_failed")
                : ""}
        </span>
      </section>

      <section className="oracle-disclaimer">
        <p>{translate(language, "outcome.disclaimer.not_government")}</p>
        <p>{translate(language, "outcome.disclaimer.based_on_facts")}</p>
        <p>{translate(language, "outcome.disclaimer.not_approval")}</p>
        {/* D23 "OPTION B-STUDIO": the "always go to a human" line is false
            for the one hold that routes to a self-serve calculator instead —
            swapped for Studio-specific copy that names the same guarantee
            hold without ever mentioning a person or consultant. */}
        <p>
          {translate(
            language,
            studioOnly
              ? "outcome.disclaimer.second_home_studio"
              : "outcome.disclaimer.complex_to_human",
          )}
        </p>
      </section>
    </div>
  );
}
