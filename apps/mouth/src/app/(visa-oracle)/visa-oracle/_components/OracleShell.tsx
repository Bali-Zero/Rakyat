"use client";

import {
  useCallback,
  useEffect,
  useId,
  type SyntheticEvent,
  useMemo,
  useRef,
  useState,
} from "react";
import { flushSync } from "react-dom";
import { MessageCircle, Pause, Play, Route } from "lucide-react";
import { useReducedMotion } from "framer-motion";
import {
  isMinor,
  restoreInterviewSnapshot,
  retirementAgeNoticeDate,
  useOracleFlow,
  type BlockedAnswer,
  type FlowState,
  type InterviewSnapshot,
  type Language,
} from "../_lib/flow";
import { oracleInternalHref } from "../_lib/oracle-locale";
import {
  CATEGORY_KEYS,
  QUESTIONS,
  baliCalendarDate,
  getLane,
  transitionalPermitCheck,
  transitionalPermitQuestion,
} from "../_lib/tree";
import { translate, type I18nKey } from "../_lib/i18n";
import { prepareEvaluationRequest } from "../_lib/evaluation-request";
import {
  evaluateVisaOracle,
  isVisaOracleRetryableHttpStatus,
  VisaOracleClientError,
} from "../_lib/evaluation-client";
import {
  browserEvaluationIdentityStorage,
  clearEvaluationIdentities,
  createMemoryEvaluationIdentityStorage,
  draftIdentityStorage,
  shortenSavedIdentities,
  type EvaluationIdentityStorage,
} from "../_lib/evaluation-identity-store";
import { EvaluationRunCache } from "../_lib/evaluation-run-cache";
import {
  buildEngineOutcome,
  buildInternalPreviewOutcome,
  isNoPathWithoutDoors,
  shouldOfferStayCorrection,
  shouldOfferWorkAssessment,
  isSecondHomeStudioOnly,
} from "../_lib/engine-adapter";
import { VisaOracleResponseError } from "../_lib/engine-response";
import { LivingLoop, LivingPrefetch } from "@/components/living/LivingLoop";
import { livingAsset } from "@/lib/living/manifest";
import { buildPreviewOutcome } from "../_lib/preview-adapter";
import {
  buildClientGuardOutcome,
  pendingEligibilityPolicy,
  buildDegradedHumanReviewOutcome,
  buildNetworkFailureOutcome,
  buildShadowOutcome,
} from "../_lib/outcome-fallbacks";
import {
  VISA_ORACLE_RESUME_TTL_MS,
  clearInterviewResume,
  loadInterviewResumeWithExpiry,
  saveInterviewResume,
  scheduleInterviewResumeCleanup,
} from "../_lib/resume-store";
import {
  emitVisaOracleTelemetry,
  nonReversibleHash,
  resolveFrontendVersion,
  type VisaOracleTelemetryState,
} from "../_lib/telemetry";
import { GOLD_ORACLE_PACK_HASH } from "../_lib/gold-oracle-baseline";
import {
  resolveVisaOracleMode,
  type VisaOracleMode,
} from "../_lib/runtime-mode";
import { shadowParityVerdict } from "../_lib/shadow-parity";
import type { OutcomeViewModel } from "../_lib/outcome-view-model";
import type { VisaOracleEvaluateResponse } from "../_lib/visa-oracle-contract";
import {
  ATLAS_ASSET_BASE,
  atlasCopy,
  isAtlasCategoryKey,
  projectAtlasScene,
} from "../_lib/atlas-scenes";
import { AtlasEntry } from "./AtlasEntry";
import { planDays, type PlanHint } from "../_lib/plan-hint";
import { QuestionScreen } from "./QuestionScreen";
import { ConfirmationCard } from "./ConfirmationCard";
import {
  beginAttempt,
  markAttempt,
  receiveAttempt,
  bindDisplay,
  displayTime,
  differentPacks,
  liveOrigin,
  type RuleOrigin,
  useDisplayExpiry,
} from "../_lib/public-display";
import { verifiedVisit, singleVisit } from "../_lib/visit-diff";
import { VisitMap } from "./VisitMap";
import visitStyles from "./VisitMap.module.css";
import { VerdictReveal } from "./VerdictReveal";
import { OutcomeSheet } from "./OutcomeSheet";
import { getStudyPresentation } from "./EducationDocumentReview";
import { ConsentHandoff, type ConsentHandoffProps } from "./ConsentHandoff";
import {
  sendReferralMetric,
  type ReferralReason,
} from "../_lib/referral-metrics";
import { ThemeToggle, type OracleTheme } from "./ThemeToggle";
import { OracleGuide } from "./OracleGuide";
import { LanguageToggle } from "./LanguageToggle";
import { useOracleVisitLocale } from "./useOracleVisitLocale";
import { AtlasBranchCaption, AtlasGlyph, OracleScenery } from "./OracleScenery";
import { AtlasRoute, type AtlasRouteHandle } from "./AtlasRoute";

/**
 * Shown whenever a real engine decision is rendered from a non-authoritative
 * (SHADOW/`CURATED`) response. Intentionally English-only and unlocalised:
 * it addresses the internal Bali Zero tester, never a client.
 */
const INTERNAL_PREVIEW_NOTICE =
  "INTERNAL PREVIEW — engine output shown for testing. Not an authoritative answer and not cleared for a client.";

type SaveNotice = "interrupted" | "expired";

const SESSION_COPY = {
  en: {
    consultant: "Talk to a consultant",
    first: "First question for a new interview",
    loading:
      "Loading the interview. We’ll check for a saved session in this tab.",
    reload: "Reload interview",
    evaluating: "Checking the verified Visa Oracle engine…",
    resume:
      "Optional: save the full interview, including sensitive immigration, nationality and family answers, in this browser session for up to 2 hours. It expires while this tab stays open and can be cleared at any time.",
    resumeOptIn: "Save my interview on this device for 2 hours",
    until: "Saved until",
    clear: "Clear saved interview",
    interrupted: "Saving stopped.",
    expired: "Your saved interview expired.",
    continueHere: "Continue here without reloading this tab.",
    retry: "Retry verified evaluation",
  },
  id: {
    consultant: "Bicara dengan konsultan",
    first: "Pertanyaan pertama untuk wawancara baru",
    loading:
      "Memuat wawancara. Kami akan memeriksa apakah ada sesi tersimpan di tab ini.",
    reload: "Muat ulang wawancara",
    evaluating: "Memeriksa mesin Visa Oracle terverifikasi…",
    resume:
      "Opsional: simpan wawancara lengkap, termasuk jawaban sensitif tentang imigrasi, kewarganegaraan, dan keluarga, dalam sesi browser ini hingga 2 jam. Data kedaluwarsa saat tab ini tetap terbuka dan dapat dihapus kapan saja.",
    resumeOptIn: "Simpan wawancara saya di perangkat ini selama 2 jam",
    until: "Tersimpan hingga",
    clear: "Hapus wawancara tersimpan",
    interrupted: "Penyimpanan berhenti.",
    expired: "Wawancara yang tersimpan sudah kedaluwarsa.",
    continueHere: "Lanjutkan di tab ini tanpa memuat ulang.",
    retry: "Coba lagi evaluasi terverifikasi",
  },
} as const;

function ConsultantContact(props: ConsentHandoffProps) {
  const [open, setOpen] = useState(props.context === "ASSESSMENT");
  const toggleRef = useRef<HTMLButtonElement>(null);

  return (
    <div
      className="oracle-consultant oracle-no-print"
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.preventDefault();
          setOpen(false);
          toggleRef.current?.focus();
        }
      }}
    >
      <button
        ref={toggleRef}
        id="oracle-consultant-toggle"
        type="button"
        className="oracle-question__back oracle-consultant__toggle"
        title={SESSION_COPY[props.language].consultant}
        aria-expanded={open}
        aria-controls="oracle-consultant-panel"
        onClick={() => setOpen((value) => !value)}
      >
        <MessageCircle aria-hidden="true" size={18} />
        <span>{SESSION_COPY[props.language].consultant}</span>
      </button>
      <div
        id="oracle-consultant-panel"
        className="oracle-handoff-slot oracle-consultant__panel"
        role="region"
        aria-labelledby="oracle-consultant-toggle"
        hidden={!open}
      >
        <ConsentHandoff {...props} />
      </div>
    </div>
  );
}

function referralReason(
  outcome: OutcomeViewModel,
  facts: Parameters<typeof transitionalPermitCheck>[0],
): ReferralReason | null {
  if (outcome.provenance !== "ENGINE") return null;
  if (outcome.state === "HUMAN_REVIEW_REQUIRED") return "human_review";
  if (outcome.state !== "NO_SUPPORTED_PATH" || !isNoPathWithoutDoors(outcome))
    return null;
  const bridgeCheck =
    facts.category === "other" && facts.other_purpose === "permit_transition"
      ? transitionalPermitCheck(
          facts,
          new Date(outcome.assessment.effectiveAtIso),
        )
      : null;
  if (
    transitionalPermitQuestion(bridgeCheck, facts) === "application_channel" &&
    facts.application_channel === "ONSHORE_CONVERSION"
  ) {
    return "filing_channel";
  }
  if (
    outcome.noPathReasons.some(
      (reason) => reason.code === "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
    )
  ) {
    return "activity_boundary";
  }
  return "other_no_path";
}

// On reload the browser may restore the old scroll position *after*
// hydration, as pageshow finishes. Only correct a displaced opening link.
// Any later input belongs to the reader, even if focus hasn't moved.
function watchGuideRestoration(guide: HTMLAnchorElement) {
  if (document.readyState === "complete") return;
  const controller = new AbortController();
  const options = { signal: controller.signal, capture: true, once: true };
  let timer: number | undefined;
  const stop = () => {
    controller.abort();
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timer = undefined;
    }
  };

  for (const event of [
    "keydown",
    "pointerdown",
    "touchstart",
    "wheel",
    "pagehide",
  ]) {
    window.addEventListener(event, stop, options);
  }
  guide.addEventListener("blur", stop, options);
  window.addEventListener(
    "pageshow",
    (event) => {
      if (event.persisted) return stop();
      // Run after restoration even if the browser has suspended painting.
      timer = window.setTimeout(() => {
        stop();
        if (document.activeElement !== guide) return;
        const bounds = guide.getBoundingClientRect();
        if (bounds.top < 0 || bounds.bottom > window.innerHeight) {
          guide.scrollIntoView({ block: "center", behavior: "instant" });
        }
      }, 0);
    },
    options,
  );
  return stop;
}

type OpeningFocus = "interview" | "guide" | null;

interface HydratedShell {
  focusFromOpening: OpeningFocus;
  snapshot: InterviewSnapshot | null;
  restoredAt: Date;
  resumeExpiresAtIso: string | null;
}

function sameEvaluationDay(a: Date, b: Date) {
  const first = baliCalendarDate(a);
  return first !== null && first.getTime() === baliCalendarDate(b)?.getTime();
}

function validateStoredSnapshot(
  value: unknown,
  restoredAt: Date,
): InterviewSnapshot | null {
  return restoreInterviewSnapshot(value, "en", restoredAt) === null
    ? null
    : (value as InterviewSnapshot);
}

export interface OracleShellProps {
  /**
   * True only when the server has verified the signed `vo_internal` cookie
   * (see `_lib/internal-access.ts`). Decided on the server and passed down —
   * never probed from the client — so there is no window in which an unlocked
   * tester renders (and caches) the public, decision-hidden outcome.
   * Defaults to the public experience.
   */
  internalMode?: boolean;
  /** From the visit-scoped `?lang=id` query only — never stored server-side. */
  initialLanguage?: Language;
}

/** Zantara reflecting while the verdict is computed (Linea 7, spec §2.1.1 Z2). */
const ORACLE_Z2 = livingAsset("oracle-z2");

/** Hydrate sessionStorage after mount so server and first client render match. */
export function OracleShell({
  internalMode = false,
  initialLanguage = "en",
}: OracleShellProps = {}) {
  const opening = useRef<HTMLDivElement>(null);
  const guideLink = useRef<HTMLAnchorElement>(null);
  const [hydrated, setHydrated] = useState<HydratedShell | null>(null);

  useEffect(() => {
    const restoredAt = new Date();
    const restored = loadInterviewResumeWithExpiry((value) =>
      validateStoredSnapshot(value, restoredAt),
    );
    if (restored === null) clearEvaluationIdentities();
    const active = document.activeElement;
    setHydrated({
      focusFromOpening:
        active && active === guideLink.current
          ? "guide"
          : opening.current?.contains(active)
            ? "interview"
            : null,
      snapshot: restored?.snapshot ?? null,
      restoredAt,
      resumeExpiresAtIso: restored?.expiresAtIso ?? null,
    });
  }, []);

  if (hydrated === null) {
    const copy = SESSION_COPY[initialLanguage];
    const other = initialLanguage === "en" ? "id" : "en";
    return (
      <div
        className="oracle-root oracle-atlas"
        data-oracle-theme="light"
        data-funnel="visa"
        lang={initialLanguage}
        data-scene="entry"
        data-scene-layout="stage"
      >
        <h1 className="oracle-headline oracle-atlas-entry__title">
          Visa <em>Oracle</em>
        </h1>
        <div ref={opening} className="oracle-loading">
          <p className="oracle-opening-label">{copy.first}</p>
          <h2>{translate(initialLanguage, "q.in_indonesia")}</h2>
          <p>{translate(initialLanguage, "why.in_indonesia")}</p>
          <p role="status" aria-live="polite">
            {copy.loading}
          </p>
          {/* Native links still work when scripts are enabled but never arrive. */}
          <div className="oracle-opening-actions">
            <a href={oracleInternalHref("/visa-oracle", initialLanguage)}>
              {copy.reload}
            </a>
            <a lang={other} href={oracleInternalHref("/visa-oracle", other)}>
              {other === "id" ? "Bahasa Indonesia" : "English"}
            </a>
          </div>
        </div>
        <OracleGuide language={initialLanguage} taxLinkRef={guideLink} />
      </div>
    );
  }

  return (
    <OracleShellRuntime
      focusFromOpening={hydrated.focusFromOpening}
      initialSnapshot={hydrated.snapshot}
      restoreToday={hydrated.restoredAt}
      initialResumeExpiresAtIso={hydrated.resumeExpiresAtIso}
      internalMode={internalMode}
      initialLanguage={initialLanguage}
    />
  );
}

interface OracleShellRuntimeProps {
  focusFromOpening: OpeningFocus;
  initialSnapshot: InterviewSnapshot | null;
  restoreToday: Date;
  initialResumeExpiresAtIso: string | null;
  internalMode: boolean;
  initialLanguage: Language;
}

/**
 * The server unambiguously asserted `decision.state: "HUMAN_REVIEW_REQUIRED"`
 * with `outage: null` — either because we hold the fully validated response
 * (an adapter-level invariant rejected some other field) or because a
 * best-effort peek of the raw payload read it directly (strict parsing
 * rejected the payload before we could fully trust it). Either way, an
 * evaluation genuinely happened and must never be reported as "no
 * evaluation was submitted".
 */
function isKnownHumanReviewDecision(
  knownDecision: { state: string; outageIsNull: boolean } | undefined,
): boolean {
  return (
    knownDecision?.state === "HUMAN_REVIEW_REQUIRED" &&
    knownDecision.outageIsNull === true
  );
}

function fallbackForError(
  error: unknown,
  assumptions: OutcomeViewModel["assumptions"],
  knownDecision?: { state: string; outageIsNull: boolean },
): OutcomeViewModel {
  const resolvedKnownDecision =
    knownDecision ??
    (error instanceof VisaOracleClientError && error.knownDecisionState
      ? {
          state: error.knownDecisionState,
          outageIsNull: error.knownOutageIsNull === true,
        }
      : undefined);
  const degradedHumanReview = isKnownHumanReviewDecision(resolvedKnownDecision);

  if (error instanceof VisaOracleClientError) {
    const clientGuard =
      error.code === "INVALID_REQUEST" ||
      error.code === "MALFORMED_RESPONSE" ||
      (error.code === "HTTP_ERROR" &&
        error.status !== undefined &&
        error.status >= 400 &&
        error.status < 500 &&
        !isVisaOracleRetryableHttpStatus(error.status));
    if (clientGuard) {
      if (degradedHumanReview) {
        return buildDegradedHumanReviewOutcome({ assumptions });
      }
      return buildClientGuardOutcome({
        code:
          error.code === "HTTP_ERROR"
            ? `ENGINE_HTTP_${error.status ?? "ERROR"}`
            : error.code,
        assumptions,
      });
    }
    return buildNetworkFailureOutcome({
      code: error.code,
      assumptions,
      retryable: true,
    });
  }
  if (error instanceof VisaOracleResponseError) {
    if (degradedHumanReview) {
      return buildDegradedHumanReviewOutcome({ assumptions });
    }
    // NON_ENGINE_MODE is not a guard failure and must not borrow the
    // guard's copy. It means the server answered normally with
    // `mode: "CURATED"` -- an evaluation genuinely happened, was sealed
    // and was persisted -- and `requireEngineResponse` declined to render
    // it as authority because public enforcement is off. Saying "No
    // evaluation was submitted" to that visitor states the opposite of
    // what occurred, and blames their interview for a server-side
    // configuration they cannot see or influence.
    //
    // This is the rule `buildDegradedHumanReviewOutcome`'s own comment in
    // outcome-fallbacks.ts already states: the "no evaluation was
    // submitted" claim "must stay reserved for
    // TEMPORARILY_UNAVAILABLE/network/parse failures" -- cases where the
    // evaluation really did not happen. NON_ENGINE_MODE is not one of
    // them; MALFORMED_RESPONSE and RESPONSE_INVARIANT are, because there
    // the payload could not be trusted at all.
    //
    // The public rendering boundary is untouched: buildShadowOutcome
    // returns TEMPORARILY_UNAVAILABLE with no candidates, exactly as the
    // guard outcome did. A CURATED decision still never becomes visible
    // authority. Only the sentence the visitor reads changes, from a
    // false one to a true one -- and to the same sentence the explicit
    // SHADOW branch below already shows for this identical situation.
    if (error.code === "NON_ENGINE_MODE") {
      return buildShadowOutcome({
        code: "SHADOW_VERIFICATION_ONLY",
        assumptions,
      });
    }
    return buildClientGuardOutcome({ code: error.code, assumptions });
  }
  return buildClientGuardOutcome({
    code: "CLIENT_INTEGRATION_GUARD",
    assumptions,
  });
}

function telemetryForFallback(
  outcome: OutcomeViewModel,
  correlationHash: string | undefined,
): void {
  if (outcome.provenance === "CLIENT_GUARD") {
    emitVisaOracleTelemetry({
      event: "visa_oracle_v2_client_guard",
      state: outcome.state,
      correlationHash,
    });
  } else if (outcome.provenance === "NETWORK_FAILURE") {
    emitVisaOracleTelemetry({
      event: "visa_oracle_v2_network_failure",
      state: outcome.state,
      correlationHash,
    });
  }
}

function OracleShellRuntime({
  focusFromOpening,
  initialSnapshot,
  restoreToday,
  initialResumeExpiresAtIso,
  internalMode,
  initialLanguage,
}: OracleShellRuntimeProps) {
  const [plan, setPlan] = useState<PlanHint>({});
  const [theme, setTheme] = useState<OracleTheme>("light");
  const [accepted, setAccepted] = useState<ReturnType<
    typeof markAttempt
  > | null>(null);
  const [retriedAt, setRetriedAt] = useState<Date | null>(null);
  const [outcome, setOutcome] = useState<OutcomeViewModel | null>(null);
  const [origin, setOrigin] = useState<RuleOrigin | null>(null);
  const [visitNow, setVisitNow] = useState(0);
  const [notice, setNotice] = useState<"expired" | "unknown" | "undo" | null>(
    null,
  );
  // One revision in memory. It deliberately never enters resume or telemetry.
  const [trial, setTrial] = useState<{
    original: FlowState;
    capturedAt: number;
    outcome: OutcomeViewModel | null;
  } | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const [retryNonce, setRetryNonce] = useState(0);
  const [resumeUntil, setResumeUntil] = useState(initialResumeExpiresAtIso);
  const [saveNotice, setSaveNotice] = useState<SaveNotice | null>(null);
  const deadlineRef = useRef(
    initialResumeExpiresAtIso === null
      ? null
      : Date.parse(initialResumeExpiresAtIso),
  );
  const [resumeEnabled, setResumeEnabled] = useState(initialSnapshot !== null);
  const resumeEnabledRef = useRef(initialSnapshot !== null);
  const cancelResumeCleanupRef = useRef<(() => void) | null>(null);
  const activeControllerRef = useRef<AbortController | null>(null);
  const activeReleaseRef = useRef<(() => void) | null>(null);
  const evaluationGenerationRef = useRef(0);
  const evaluationCacheRef = useRef(
    new EvaluationRunCache<OutcomeViewModel | null | undefined>(),
  );
  const lastEvaluationKeyRef = useRef<string | null>(null);
  const outcomeKeys = useRef(new WeakMap<OutcomeViewModel, string>());
  const referralRef = useRef<{
    attempt: number;
    reason: ReferralReason;
    referralKey: string;
    channelCorrected: boolean;
    lastSupportedKey?: string;
    whatsappDelivery?: Promise<boolean>;
  } | null>(null);
  const memoryIdentityStorageRef = useRef<EvaluationIdentityStorage | null>(
    null,
  );
  if (memoryIdentityStorageRef.current === null) {
    memoryIdentityStorageRef.current = createMemoryEvaluationIdentityStorage();
  }
  const memoryIdentityStorage = memoryIdentityStorageRef.current;
  const mode = useMemo<VisaOracleMode>(() => resolveVisaOracleMode(), []);
  const reducedMotion = useReducedMotion();

  // Presentational-only state (BUILD-SPEC §6): never read by the reducer,
  // evaluation effect or any consent/telemetry logic below — scenery and its
  // controls never decide or gate anything the interview does.
  const [previewCategory, setPreviewCategory] = useState<string | null>(null);
  // FIX-ROUND-2 K2: the projection that actually swaps `OracleScenery`'s
  // asset (and therefore fires an image request) is debounced 150ms behind
  // the raw hover/focus signal above, so five rapid tile previews resolve
  // into at most one asset request/projection instead of one per tile.
  const [debouncedPreviewCategory, setDebouncedPreviewCategory] = useState<
    string | null
  >(null);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedPreviewCategory(previewCategory);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [previewCategory]);
  const [motionPaused, setMotionPaused] = useState(false);
  const motion = !reducedMotion && !motionPaused;
  const routeDialogRef = useRef<AtlasRouteHandle>(null);
  const resumeDescriptionId = useId();
  const resumeCheckboxId = useId();
  const interviewRef = useRef<HTMLElement>(null);
  const guideLink = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (
      focusFromOpening === "interview" &&
      document.activeElement === document.body
    ) {
      interviewRef.current?.focus({ preventScroll: true });
    }
  }, [focusFromOpening]);

  const clearAllEvaluationIdentities = useCallback(() => {
    clearEvaluationIdentities(memoryIdentityStorage);
    clearEvaluationIdentities();
  }, [memoryIdentityStorage]);

  // A failed save, including a failed immediate read-back, must be visible.
  // Clearing, starting over and reaching a final answer stop saving by design.
  const stopSaving = useCallback(
    (reason: SaveNotice | null) => {
      // A synchronous cleanup can also reach the caller's failure path.
      // Only the first automatic stop knows why this opt-in ended.
      if (reason === null || resumeEnabledRef.current) setSaveNotice(reason);
      cancelResumeCleanupRef.current = null;
      clearAllEvaluationIdentities();
      resumeEnabledRef.current = false;
      setResumeEnabled(false);
      deadlineRef.current = null;
      setResumeUntil(null);
    },
    [clearAllEvaluationIdentities],
  );

  const scheduleResumeCleanup = useCallback(
    (expiresAtIso: string) => {
      cancelResumeCleanupRef.current?.();
      const cancel = scheduleInterviewResumeCleanup(expiresAtIso, {
        onExpired: stopSaving,
      });
      // Expiry can run synchronously on an invalid read or at the boundary.
      // Expiry resets both the original deadline and the opt-in.
      if (resumeEnabledRef.current) {
        cancelResumeCleanupRef.current = cancel;
        shortenSavedIdentities(Date.parse(expiresAtIso));
      } else cancel();
    },
    [stopSaving],
  );

  const disableResumePersistence = useCallback(
    (reason: SaveNotice | null = null) => {
      cancelResumeCleanupRef.current?.();
      clearInterviewResume();
      const end = deadlineRef.current;
      stopSaving(
        reason && end !== null && Date.now() >= end ? "expired" : reason,
      );
    },
    [stopSaving],
  );

  // Timers can be late in a background tab. Once a draft exists, check its
  // stored deadline before updating it or using its request identifiers.
  // Never extend a shorter lifetime, including one observed before a retry.
  const canPersistResume = useCallback(() => {
    if (!resumeEnabledRef.current) return false;
    if (deadlineRef.current === null) return true; // First opt-in.
    const now = new Date();
    let reason: SaveNotice = "interrupted";
    const saved = loadInterviewResumeWithExpiry(
      (value) => validateStoredSnapshot(value, now),
      {
        now,
        onExpired: () => {
          reason = "expired";
        },
      },
    );
    if (saved !== null) {
      const end = Date.parse(saved.expiresAtIso);
      if (end < deadlineRef.current) {
        deadlineRef.current = end;
        setResumeUntil(saved.expiresAtIso);
        scheduleResumeCleanup(saved.expiresAtIso);
      }
      if (
        resumeEnabledRef.current &&
        end > now.getTime() &&
        deadlineRef.current > now.getTime()
      )
        return true;
    }
    disableResumePersistence(reason);
    return false;
  }, [disableResumePersistence, scheduleResumeCleanup]);

  useEffect(() => {
    const recheck = () => {
      if (deadlineRef.current !== null) canPersistResume();
    };
    window.addEventListener("focus", recheck);
    window.addEventListener("pageshow", recheck);
    document.addEventListener("visibilitychange", recheck);
    return () => {
      window.removeEventListener("focus", recheck);
      window.removeEventListener("pageshow", recheck);
      document.removeEventListener("visibilitychange", recheck);
    };
  }, [canPersistResume]);

  const flow = useOracleFlow({
    initialLanguage,
    initialSnapshot: initialSnapshot ?? undefined,
    restoreToday,
  });
  const {
    state,
    current,
    assumptions,
    interviewBranchesRemaining,
    canGoBack,
    answer,
    skip,
    advance,
    back: goBack,
    edit,
    reviseStay,
    undoRevision,
    askFollowUp,
    selectCategory,
    reviewAnswers,
    restart,
    setLanguage,
    getSnapshot,
  } = flow;

  // Hydration isn't a save. Even when React repeats effects, only a new
  // interview state may write. The first save fixes the deadline for all
  // subsequent answers, confirmations and automatic returns to review.
  const previousSnapshot = useRef(getSnapshot);
  useEffect(() => {
    if (previousSnapshot.current === getSnapshot) return;
    previousSnapshot.current = getSnapshot;
    if (!canPersistResume()) return;
    const snapshot = getSnapshot();
    const now = new Date();
    const end =
      deadlineRef.current ??
      Date.parse(snapshot.updatedAtIso) + VISA_ORACLE_RESUME_TTL_MS;
    if (!saveInterviewResume(snapshot, { now, ttlMs: end - now.getTime() })) {
      disableResumePersistence("interrupted");
      return;
    }
    const iso = new Date(end).toISOString();
    deadlineRef.current = end;
    setResumeUntil(iso);
    scheduleResumeCleanup(iso);
  }, [
    getSnapshot,
    canPersistResume,
    disableResumePersistence,
    scheduleResumeCleanup,
  ]);

  const language = state.language;
  const frozenToday = useMemo(
    () =>
      current.kind === "verdict" && state.confirmedAt !== undefined
        ? (retriedAt ?? new Date(state.confirmedAt))
        : null,
    [current.kind, retriedAt, state.confirmedAt],
  );
  useOracleVisitLocale(language, setLanguage);
  const sessionCopy = SESSION_COPY[language];

  const scene = useMemo(
    () =>
      projectAtlasScene(
        current,
        state.facts,
        current.kind === "question" && current.questionId === "category"
          ? debouncedPreviewCategory
          : null,
      ),
    [current, state.facts, debouncedPreviewCategory],
  );

  // One question/step key (BUILD-SPEC §6): reset the watershed hover
  // preview and scroll to the top of the new screen. `document.
  // documentElement.scrollTop` (not `window.scrollTo`) because jsdom has no
  // layout and `window.scrollTo` is pure noise there (invariant §0.3 tests).
  const stepKey =
    current.kind + (current.kind === "question" ? current.questionId : "");
  const openingGuideStep = useRef(
    focusFromOpening === "guide" ? stepKey : null,
  );
  const automaticReview =
    current.kind === "confirmation" &&
    (notice === "expired" || notice === "unknown");
  useEffect(() => {
    setPreviewCategory(null);
    setDebouncedPreviewCategory(null);
    const guide = guideLink.current;
    const active = document.activeElement;
    // Once the user leaves this step, returning to it is ordinary navigation.
    if (openingGuideStep.current !== stepKey) openingGuideStep.current = null;
    const fromGuide =
      openingGuideStep.current === stepKey &&
      (active === document.body ||
        active === guide ||
        (active?.matches('h1[tabindex="-1"]') &&
          interviewRef.current?.contains(active)));
    if (guide && (fromGuide || (automaticReview && active === guide))) {
      // The guide moves with the height of the interview above it.
      if (active !== guide) guide.focus({ preventScroll: true });
      guide.scrollIntoView?.({ block: "center", behavior: "instant" });
      if (fromGuide) return watchGuideRestoration(guide);
      return;
    }
    // Some browsers can activate Back without moving focus to the button.
    if (guide && active === guide)
      interviewRef.current?.focus({ preventScroll: true });
    document.documentElement.scrollTop = 0;
  }, [stepKey, automaticReview]);

  // "Your route" only once the interview has something to recap — mirrors
  // AtlasRoute's own ledger membership test (a question actually recorded a
  // fact, not merely visited in history).
  const hasAnsweredQuestion = useMemo(
    () =>
      state.history.some(
        (node) =>
          node.kind === "question" &&
          state.facts[node.questionId] !== undefined,
      ),
    [state.history, state.facts],
  );

  useEffect(() => {
    if (initialResumeExpiresAtIso !== null) {
      scheduleResumeCleanup(initialResumeExpiresAtIso);
    }
    return () => cancelResumeCleanupRef.current?.();
  }, [initialResumeExpiresAtIso, scheduleResumeCleanup]);

  const cancelEvaluation = useCallback(() => {
    evaluationGenerationRef.current += 1;
    activeControllerRef.current?.abort();
    activeControllerRef.current = null;
    activeReleaseRef.current?.();
    activeReleaseRef.current = null;
  }, []);

  const leaveOutcome = useCallback(() => {
    cancelEvaluation();
    const key = lastEvaluationKeyRef.current;
    if (key) evaluationCacheRef.current.invalidate(key);
    lastEvaluationKeyRef.current = null;
    clearAllEvaluationIdentities();
    setEvaluating(false);
    setOutcome(null);
    setRetriedAt(null);
    setAccepted(null);
  }, [cancelEvaluation, clearAllEvaluationIdentities]);

  const hint =
    current.kind === "question" &&
    !state.facts[current.questionId] &&
    (current.questionId === "category" && plan.category
      ? translate(language, `q.category.opt.${plan.category}`)
      : current.questionId === "stay_days" &&
          plan.days &&
          state.facts.category === plan.category &&
          state.facts.trip_scope === "single"
        ? planDays(plan.days, language)
        : undefined);

  const clearSavedInterview = useCallback(() => {
    disableResumePersistence();
    interviewRef.current?.focus({ preventScroll: true });
  }, [disableResumePersistence]);

  const handleResumeOptIn = useCallback(
    (enabled: boolean) => {
      if (!enabled) {
        disableResumePersistence();
        return;
      }
      setSaveNotice(null);
      resumeEnabledRef.current = true;
      setResumeEnabled(true);
    },
    [disableResumePersistence],
  );

  const hasVisitStay =
    !internalMode &&
    singleVisit(state.facts) &&
    state.history.some(
      (n) => n.kind === "question" && n.questionId === "stay_days",
    );
  // A local limit explains only the declared length. Keep the interview for
  // Undo, never this negative result as a basis for a price comparison.
  const checkStay =
    hasVisitStay &&
    outcome != null &&
    shouldOfferStayCorrection(outcome, state.facts);

  const handleEdit = useCallback(
    (questionId: string) => {
      const now = Date.now();
      setOrigin(
        questionId === "stay_days" && checkStay ? liveOrigin(outcome) : null,
      );
      setTrial(
        questionId === "stay_days" &&
          hasVisitStay &&
          outcome &&
          (checkStay || (verifiedVisit(outcome) && displayTime(outcome) > 0))
          ? {
              original: state,
              capturedAt: now,
              outcome: checkStay ? null : outcome,
            }
          : null,
      );
      leaveOutcome();
      setNotice(null);
      edit(questionId);
    },
    [edit, leaveOutcome, outcome, state, hasVisitStay, checkStay],
  );

  const back = useCallback(() => {
    leaveOutcome();
    goBack();
  }, [goBack, leaveOutcome]);

  /**
   * NEEDS_INPUT follow-up (2026-09-06): the engine named a fact whose
   * question this interview never asked. Append it for a fresh review.
   * `leaveOutcome` drops the prior decision and identity.
   * Deliberately NOT `handleEdit`: `EDIT` on an absent target resets the
   * entire interview (flow.ts's `EDIT` case), which would throw away every
   * answer in order to collect one.
   */
  const handleAskFollowUp = useCallback(
    (questionId: string) => {
      leaveOutcome();
      setOrigin(null);
      setTrial(null);
      askFollowUp(questionId);
    },
    [askFollowUp, leaveOutcome],
  );

  const handleSelectCategory = useCallback(
    (category: string) => {
      leaveOutcome();
      setNotice(null);
      setOrigin(null);
      setTrial(null);
      selectCategory(category);
    },
    [leaveOutcome, selectCategory],
  );

  const handleReviewAnswers = useCallback(() => {
    leaveOutcome();
    setOrigin(null);
    setTrial(null);
    reviewAnswers();
  }, [leaveOutcome, reviewAnswers]);

  const withholdResult = useCallback(
    (reason: "expired" | "unknown") => {
      setNotice(reason);
      setOrigin(null);
      leaveOutcome();
      setTrial((prior) => prior && { ...prior, outcome: null });
      reviewAnswers();
    },
    [leaveOutcome, reviewAnswers],
  );
  const expireVisit = useCallback(
    () => withholdResult("expired"),
    [withholdResult],
  );

  // An old comparison can expire before the latest result. Undo restores
  // answers for review, never the old decision.
  const forgetComparison = useCallback(() => {
    setTrial((prior) => prior && { ...prior, outcome: null });
    setOrigin(null);
  }, []);
  const earlier = trial?.outcome ?? origin;
  useDisplayExpiry(earlier, forgetComparison);
  const pending =
    !internalMode &&
    mode === "ENGINE" &&
    current.kind === "verdict" &&
    !outcome;
  useDisplayExpiry(
    internalMode ? null : pending ? accepted : outcome,
    expireVisit,
    pending,
  );

  const beforeUse = (event: SyntheticEvent) => {
    if (!outcome || internalMode) return;
    if (
      event.type === "click" &&
      event.target instanceof Element &&
      event.target.closest("[data-review-undo]")
    )
      return;
    if (!displayTime(outcome)) flushSync(expireVisit);
    else if (earlier && !displayTime(earlier)) {
      flushSync(forgetComparison);
      if (!["copy", "dragstart", "contextmenu"].includes(event.type)) return;
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };

  const handleRestart = useCallback(() => {
    setNotice(null);
    leaveOutcome();
    disableResumePersistence();
    setOrigin(null);
    setTrial(null);
    evaluationCacheRef.current.clear();
    referralRef.current = null;
    lastEvaluationKeyRef.current = null;
    restart();
    setPlan({});
  }, [disableResumePersistence, leaveOutcome, restart]);

  useEffect(() => {
    if (
      current.kind !== "verdict" ||
      evaluating ||
      !outcome ||
      (!internalMode && !displayTime(outcome))
    )
      return;
    const outcomeKey = outcomeKeys.current.get(outcome);
    if (!outcomeKey) return;

    const referral = referralRef.current;
    if (referral?.attempt !== state.attempt) {
      const reason = referralReason(outcome, state.facts);
      if (!reason) return;
      referralRef.current = {
        attempt: state.attempt,
        reason,
        referralKey: outcomeKey,
        channelCorrected: false,
      };
      sendReferralMetric({
        event: "displayed",
        reason,
        referralKey: outcomeKey,
      });
      return;
    }
    if (
      outcome.state === "SUPPORTED_CANDIDATES" &&
      referral.lastSupportedKey !== outcomeKey &&
      referral.referralKey !== outcomeKey
    ) {
      // Only the backend knows whether this result predates the referral.
      // A replayed older result must leave a newer evaluation eligible.
      referral.lastSupportedKey = outcomeKey;
      sendReferralMetric({
        event: "supported",
        reason: referral.reason,
        referralKey: referral.referralKey,
        outcomeKey,
      });
    }
  }, [
    current.kind,
    evaluating,
    internalMode,
    outcome,
    state.attempt,
    state.facts,
  ]);

  useEffect(() => {
    const referral = referralRef.current;
    if (
      referral?.attempt === state.attempt &&
      referral.reason === "filing_channel" &&
      !referral.channelCorrected &&
      state.facts.application_channel === "STATUS_BRIDGING"
    ) {
      referral.channelCorrected = true;
      sendReferralMetric({
        event: "channel_corrected",
        reason: referral.reason,
        referralKey: referral.referralKey,
      });
    }
  }, [state.attempt, state.facts.application_channel]);

  const trackReferralWhatsappOpen = useCallback(() => {
    const referral = referralRef.current;
    if (!referral || referral.attempt !== state.attempt) return;
    referral.whatsappDelivery ??= sendReferralMetric({
      event: "whatsapp_opened",
      reason: referral.reason,
      referralKey: referral.referralKey,
    });
    return referral.whatsappDelivery;
  }, [state.attempt]);

  const revealVerdict = useCallback(() => {
    setNotice(null);
    const generation = ++evaluationGenerationRef.current;
    const at = new Date();
    const clock = markAttempt(at);
    const confirm = () => {
      // Editing or backing out while a view transition waits invalidates
      // the click. Only this callback may enter the evaluation screen.
      if (generation !== evaluationGenerationRef.current) return;
      setOutcome(null);
      setAccepted((first) => first ?? clock);
      advance(at);
    };
    const startViewTransition = (
      document as Document & {
        startViewTransition?: (callback: () => void) => unknown;
      }
    ).startViewTransition;
    // F3 fix (ORACLE-PROD-20260927 delta, gate finding 3): this used to
    // gate only on the OS's own `reducedMotion` signal, so pressing the
    // in-app Pause control (`motionPaused`) left the verdict transition
    // running anyway. `motion` is the SAME effective flag the rest of the
    // shell already reads (`!reducedMotion && !motionPaused`) — gating on
    // it here keeps Pause and the OS setting equally authoritative.
    if (!motion || !startViewTransition) {
      confirm();
      return;
    }
    startViewTransition.call(document, () => {
      flushSync(confirm);
    });
  }, [advance, motion]);

  useEffect(() => {
    if (current.kind !== "verdict" || frozenToday === null) {
      if (accepted) setAccepted(null);
      return;
    }

    const generation = evaluationGenerationRef.current + 1;
    evaluationGenerationRef.current = generation;
    const controller = new AbortController();
    activeControllerRef.current?.abort();
    activeControllerRef.current = controller;
    setEvaluating(true);
    setOutcome(null);

    if (mode === "OFF") {
      setOutcome(
        buildClientGuardOutcome({
          code: "ENGINE_MODE_OFF",
          assumptions,
        }),
      );
      setEvaluating(false);
      return () => controller.abort();
    }
    if (mode === "PREVIEW") {
      setOutcome(buildPreviewOutcome(state.facts, frozenToday));
      setEvaluating(false);
      return () => controller.abort();
    }

    let cacheKey: string | null = null;
    let releaseLease: (() => void) | null = null;
    const run = async () => {
      try {
        const session = resumeEnabledRef.current
          ? browserEvaluationIdentityStorage()
          : null;
        const browserIdentityStorage = session
          ? draftIdentityStorage(session, () => deadlineRef.current)
          : null;
        const canUseStorage = () =>
          !controller.signal.aborted &&
          generation === evaluationGenerationRef.current &&
          (!browserIdentityStorage || canPersistResume());
        const options = {
          facts: state.facts,
          attempt: state.attempt,
          now: frozenToday,
          storage: browserIdentityStorage ?? memoryIdentityStorage,
          canUseStorage,
        };
        let prepared = await prepareEvaluationRequest(options);
        if (controller.signal.aborted) return;
        // The durable identity also stores the original collected_at.
        // A confirmed draft crossing Bali midnight needs today's evaluation,
        // even when its answers still describe the same request.
        const currentDay = () =>
          sameEvaluationDay(
            new Date(prepared.identity.createdAtIso),
            frozenToday,
          );
        if (!currentDay()) {
          if (canUseStorage()) clearEvaluationIdentities(options.storage);
          prepared = await prepareEvaluationRequest(options);
          if (controller.signal.aborted) return;
          if (!currentDay()) {
            throw new Error("Cannot renew evaluation date");
          }
        }
        let telemetryCorrelationHash: string | undefined;
        try {
          telemetryCorrelationHash = await nonReversibleHash(
            prepared.identity.assessmentId,
          );
        } catch {
          // A missing correlator is safer than hashing structured applicant data.
        }
        if (controller.signal.aborted) return;
        // `internalMode` is part of the key: the same interview renders a
        // different outcome for an unlocked tester, so a cached public result
        // must never be replayed into the internal preview (or vice versa).
        cacheKey = `${mode}:${internalMode ? "internal" : "public"}:${state.attempt}:${prepared.evaluationHash}`;
        lastEvaluationKeyRef.current = cacheKey;
        const lease = evaluationCacheRef.current.acquire(
          cacheKey,
          async (requestSignal) => {
            // Hoisted so the catch block below can read the already-validated
            // decision.state/outage when a LATER step (buildEngineOutcome)
            // throws — needed to tell "no evaluation was submitted" apart
            // from "an evaluation was submitted and flagged for human
            // review, but we couldn't render every detail safely".
            let response: VisaOracleEvaluateResponse | undefined;
            const start = beginAttempt(
              prepared.identity.createdAtIso,
              accepted,
            );
            const guarded = !internalMode && mode === "ENGINE";
            const expired = () => guarded && !accepted?.left(start.sent);
            try {
              response = await evaluateVisaOracle({
                fetchImpl: guarded
                  ? async (url, init) => {
                      if (expired()) throw new VisaOracleClientError("ABORTED");
                      return fetch(url, init);
                    }
                  : undefined,
                request: prepared.request,
                idempotencyKey: prepared.identity.idempotencyKey,
                signal: requestSignal,
              });
              if (expired()) return null;
              const receipt = receiveAttempt(start);
              // Internal (PIN-unlocked) tester: show the REAL engine decision
              // even while the backend answers SHADOW/`mode:"CURATED"`, which
              // already carries the full decision. Checked BEFORE the
              // frontend's own SHADOW branch, which would otherwise swallow
              // the decision the tester unlocked specifically to see. The
              // public paths below are deliberately left untouched — their
              // fail-closed behaviour on a mode mismatch is an invariant, not
              // an accident, and is pinned by OracleShell.test.tsx.
              if (internalMode) {
                const previewOutcome = buildInternalPreviewOutcome(response, {
                  assumptions,
                  facts: state.facts,
                  interviewBranchesRemaining,
                  editableQuestionIds: state.history.flatMap((node) =>
                    node.kind === "question" ? [node.questionId] : [],
                  ),
                });
                emitVisaOracleTelemetry({
                  event: "visa_oracle_v2_engine_result",
                  state: previewOutcome.state,
                  correlationHash: telemetryCorrelationHash,
                });
                return previewOutcome;
              }

              if (mode === "SHADOW") {
                const preview = buildPreviewOutcome(state.facts, frozenToday);
                const parity = shadowParityVerdict(response, preview);
                if (parity !== "no_baseline") {
                  emitVisaOracleTelemetry({
                    event:
                      parity === "match"
                        ? "visa_oracle_v2_parity_match"
                        : "visa_oracle_v2_parity_mismatch",
                    state: response.decision.state,
                    correlationHash: telemetryCorrelationHash,
                    packHash: GOLD_ORACLE_PACK_HASH,
                    frontendVersion: resolveFrontendVersion(),
                  });
                }
                return buildShadowOutcome({
                  code: "SHADOW_VERIFICATION_ONLY",
                  assumptions,
                });
              }

              const update = pendingEligibilityPolicy(
                response,
                assumptions,
                state.facts,
              );
              if (update) {
                telemetryForFallback(update, telemetryCorrelationHash);
                return update;
              }
              const selected = buildEngineOutcome(response, {
                assumptions,
                facts: state.facts,
                interviewBranchesRemaining,
                editableQuestionIds: state.history.flatMap((node) =>
                  node.kind === "question" ? [node.questionId] : [],
                ),
              });
              const engineOutcome = bindDisplay(response, selected, receipt);
              if (!engineOutcome || !displayTime(engineOutcome))
                return engineOutcome;
              emitVisaOracleTelemetry({
                event: "visa_oracle_v2_engine_result",
                state: engineOutcome.state,
                correlationHash: telemetryCorrelationHash,
              });
              outcomeKeys.current.set(
                engineOutcome,
                prepared.identity.idempotencyKey,
              );
              return engineOutcome;
            } catch (error) {
              if (expired()) return null;
              if (
                requestSignal.aborted ||
                (error instanceof VisaOracleClientError &&
                  error.code === "ABORTED")
              ) {
                throw error;
              }
              if (mode === "SHADOW") {
                return buildShadowOutcome({
                  code: "SHADOW_VERIFICATION_UNAVAILABLE",
                  assumptions,
                });
              }
              const knownDecision =
                response !== undefined
                  ? {
                      state: response.decision.state,
                      outageIsNull: response.decision.outage === null,
                    }
                  : undefined;
              const fallback = fallbackForError(
                error,
                assumptions,
                knownDecision,
              );
              telemetryForFallback(fallback, telemetryCorrelationHash);
              return fallback;
            }
          },
        );
        releaseLease = lease.release;
        activeReleaseRef.current = releaseLease;

        const nextOutcome = await lease.promise;
        if (
          controller.signal.aborted ||
          evaluationGenerationRef.current !== generation
        ) {
          return;
        }
        if (nextOutcome === null) {
          expireVisit();
          return;
        }
        if (!nextOutcome) {
          withholdResult("unknown");
          return;
        }
        const received = Date.now();
        if (!internalMode && !displayTime(nextOutcome)) {
          expireVisit();
          return;
        }
        setVisitNow(received);
        setOutcome(nextOutcome);
        setEvaluating(false);
      } catch (error) {
        if (
          controller.signal.aborted ||
          evaluationGenerationRef.current !== generation ||
          (error instanceof VisaOracleClientError && error.code === "ABORTED")
        ) {
          return;
        }
        const fallback = fallbackForError(error, assumptions);
        setOutcome(fallback);
        setEvaluating(false);
      }
    };
    void run();

    return () => {
      controller.abort();
      releaseLease?.();
      if (activeReleaseRef.current === releaseLease) {
        activeReleaseRef.current = null;
      }
      if (activeControllerRef.current === controller) {
        activeControllerRef.current = null;
      }
    };
  }, [
    assumptions,
    canPersistResume,
    current.kind,
    expireVisit,
    withholdResult,
    frozenToday,
    internalMode,
    interviewBranchesRemaining,
    mode,
    memoryIdentityStorage,
    retryNonce,
    accepted,
    state.attempt,
    state.facts,
    state.history,
  ]);

  useEffect(() => {
    if (!outcome) return;
    const retryable =
      outcome.state === "TEMPORARILY_UNAVAILABLE" && outcome.outage.retryable;
    if (retryable) return;
    disableResumePersistence();
  }, [disableResumePersistence, outcome]);

  useEffect(
    () => () => {
      activeControllerRef.current?.abort();
    },
    [],
  );

  const retryEvaluation = useCallback(() => {
    const now = new Date();
    if (!frozenToday || !sameEvaluationDay(frozenToday, now)) {
      handleReviewAnswers();
      return;
    }
    const key = lastEvaluationKeyRef.current;
    if (key) evaluationCacheRef.current.invalidate(key);
    // An explicit product retry is a new evaluation, not an HTTP replay of a
    // cached TEMP response. Automatic transport retries stay inside the client
    // and preserve their original body/key.
    clearAllEvaluationIdentities();
    setOutcome(null);
    setRetriedAt(now);
    setAccepted(markAttempt(now));
    setRetryNonce((value) => value + 1);
  }, [clearAllEvaluationIdentities, frozenToday, handleReviewAnswers]);

  const lane = useMemo(() => getLane(state.facts), [state.facts]);
  // Leaving a verdict or starting/retrying evaluation clears outcome before contact renders.
  const studyPresentation = outcome
    ? getStudyPresentation(outcome, state.facts)
    : null;
  const outcomeAssessmentReference =
    outcome?.provenance === "ENGINE" ? outcome.assessment.publicId : undefined;
  const guardianConsentRequired = isMinor(
    state.facts.birth_date,
    outcome?.provenance === "ENGINE"
      ? new Date(outcome.assessment.effectiveAtIso)
      : restoreToday,
  );

  const isStageQuestion =
    current.kind === "question" &&
    (current.questionId === "in_indonesia" ||
      current.questionId === "holds_stay_permit");
  const eyebrowText =
    current.kind === "question" && state.pendingFollowUp === current.questionId
      ? atlasCopy(language, "scene.follow_up")
      : scene.labelKey
        ? atlasCopy(language, scene.labelKey)
        : "";

  return (
    <div
      className="oracle-root oracle-atlas"
      data-oracle-theme={theme}
      data-funnel="visa"
      lang={language}
      data-internal-preview={internalMode ? "true" : undefined}
      data-scene={scene.id}
      data-scene-layout={scene.layout}
      data-motion={motion ? "on" : "paused"}
    >
      <div className="oracle-shell">
        {internalMode && (
          // Anyone shown a real engine decision must be told, on the same
          // screen, that it is an internal preview and not an answer that has
          // been cleared for a client.
          <p
            className="oracle-question__hint"
            role="status"
            style={{ fontWeight: 600 }}
          >
            {INTERNAL_PREVIEW_NOTICE}
          </p>
        )}
        <header className="oracle-topbar oracle-atlas-header">
          <div className="oracle-atlas-brand">
            <img src={`${ATLAS_ASSET_BASE}logo.webp`} alt="" />
            <b>BALI ZERO</b>
          </div>
          {/* ENDING-ROUND scope extension: the `title` tooltip exposed
              "Only deterministic engine outcomes may appear as supported
              paths" — engine-jargon, on a badge whose own visible text
              ("Visa decision support") is unchanged. The i18n key stays
              (BUILD-SPEC keys-stay contract); only this attribute goes. */}
          <span className="oracle-badge">
            {translate(language, "prototype.badge")}
          </span>
          <div className="oracle-atlas-header__wordmark" aria-hidden="true">
            Visa <em>Oracle</em>
          </div>
          <div className="oracle-topbar__actions">
            {current.kind !== "framing" && hasAnsweredQuestion && (
              <button
                type="button"
                className="oracle-question__back"
                title={atlasCopy(language, "tools.route")}
                onClick={(event) =>
                  routeDialogRef.current?.open(event.currentTarget)
                }
              >
                <Route size={18} aria-hidden="true" />
                <span>{atlasCopy(language, "tools.route")}</span>
              </button>
            )}
            {/* FIX-ROUND-2 S2: when the OS already asks for reduced motion,
                motion is already off — a Pause/Resume toggle over it is a
                no-op control. Otherwise the label itself communicates state
                (Pause motion ⇄ Resume motion), so no `aria-pressed`. */}
            {!reducedMotion && (
              <button
                type="button"
                className="oracle-question__back"
                title={atlasCopy(
                  language,
                  motionPaused ? "tools.resume" : "tools.pause",
                )}
                onClick={() => setMotionPaused((value) => !value)}
              >
                {motionPaused ? (
                  <Play size={17} aria-hidden="true" />
                ) : (
                  <Pause size={17} aria-hidden="true" />
                )}
                <span>
                  {atlasCopy(
                    language,
                    motionPaused ? "tools.resume" : "tools.pause",
                  )}
                </span>
              </button>
            )}
            <LanguageToggle language={language} onChange={setLanguage} />
            <ThemeToggle
              language={language}
              theme={theme}
              onChange={setTheme}
            />
          </div>
          {/* Only the open panel overlays the scene. Results have their own
              inline assessment contact below. */}
          {!outcome && (
            <div className="oracle-atlas-consult-float">
              <ConsultantContact
                key="consultation"
                language={language}
                guardianConsentRequired={guardianConsentRequired}
                context="CONSULTATION"
              />
            </div>
          )}
          {resumeUntil && (
            <div className="oracle-saved-interview">
              <time dateTime={resumeUntil}>
                {sessionCopy.until}{" "}
                {new Date(resumeUntil).toTimeString().slice(0, 8)}
              </time>
              <button
                type="button"
                className="oracle-question__back oracle-clear-save"
                onClick={clearSavedInterview}
              >
                {sessionCopy.clear}
              </button>
            </div>
          )}
          {saveNotice && (
            <p
              role={saveNotice === "expired" ? "status" : "alert"}
              className="oracle-save-notice"
            >
              <strong>{sessionCopy[saveNotice]}</strong>{" "}
              {sessionCopy.continueHere}
            </p>
          )}
        </header>

        <main
          ref={interviewRef}
          tabIndex={-1}
          className="oracle-main oracle-atlas-main"
        >
          <OracleScenery scene={scene} motion={motion} language={language} />

          <div
            className="oracle-main__content"
            onClickCapture={beforeUse}
            onAuxClickCapture={beforeUse}
            onSubmitCapture={beforeUse}
            onContextMenuCapture={beforeUse}
            onCopyCapture={beforeUse}
            onDragStartCapture={beforeUse}
          >
            {notice === "undo" && (
              <p role="status">
                {language === "en"
                  ? "We couldn’t restore your previous stay. Check your current answers before confirming."
                  : "Durasi sebelumnya tidak dapat dipulihkan. Periksa jawaban Anda sebelum mengonfirmasi."}
              </p>
            )}
            {trial && (
              <div className={visitStyles.undo}>
                {current.kind !== "verdict" && (
                  <span>
                    {language === "en"
                      ? "Check the remaining answers, then confirm to get a new result."
                      : "Periksa jawaban yang tersisa, lalu konfirmasikan untuk mendapat hasil baru."}
                  </span>
                )}
                <button
                  type="button"
                  data-review-undo=""
                  onClick={() => {
                    if (!undoRevision(trial.original, trial.capturedAt)) {
                      // Preserve the current answers. A verdict must return
                      // to confirmation if a clock change blocks replay.
                      setNotice("undo");
                      handleReviewAnswers();
                      return;
                    }
                    // A completed check supersedes the earlier one. While
                    // waiting or on failure, keep only the last live stamp.
                    const last =
                      outcome && outcome.state !== "TEMPORARILY_UNAVAILABLE"
                        ? liveOrigin(outcome)
                        : trial.outcome
                          ? liveOrigin(trial.outcome)
                          : origin;
                    setNotice(null);
                    leaveOutcome();
                    setOrigin(last);
                    setTrial(null);
                  }}
                >
                  {language === "en"
                    ? "Undo stay change"
                    : "Urungkan perubahan durasi"}
                </button>
              </div>
            )}
            {current.kind === "framing" && (
              <AtlasEntry
                language={language}
                start={(location, hint) => {
                  if (!resumeEnabled) setSaveNotice(null);
                  setPlan({ category: hint.category, days: hint.days });
                  advance();
                  if (location === "unsure") skip("in_indonesia");
                  else if (location) answer("in_indonesia", location);
                }}
              >
                {/* FIX-ROUND-2 S3: the checkbox's accessible name is ONLY
                    the short opt-in text — the full resume sentence is a
                    separate, always-visible description (`aria-describedby`)
                    rather than folded into the label, which used to make the
                    accessible name the whole paragraph. */}
                <div className="oracle-atlas-save">
                  <input
                    id={resumeCheckboxId}
                    type="checkbox"
                    checked={resumeEnabled}
                    aria-describedby={resumeDescriptionId}
                    onChange={(event) =>
                      handleResumeOptIn(event.currentTarget.checked)
                    }
                  />
                  <span>
                    <label htmlFor={resumeCheckboxId}>
                      {sessionCopy.resumeOptIn}
                    </label>
                    <small id={resumeDescriptionId}>{sessionCopy.resume}</small>
                  </span>
                </div>
              </AtlasEntry>
            )}

            {current.kind === "question" && isStageQuestion && (
              <div className="oracle-atlas-stage-wordmark" aria-hidden="true">
                Visa <em>Oracle</em>
              </div>
            )}

            {current.kind === "question" && (
              <QuestionScreen
                key={current.questionId}
                eyebrow={isStageQuestion ? undefined : eyebrowText}
                language={language}
                question={QUESTIONS[current.questionId]}
                suggestion={hint || undefined}
                onAnswer={(value) =>
                  trial && current.questionId === "stay_days"
                    ? reviseStay(value, trial.original)
                    : answer(current.questionId, value)
                }
                secondaryActionsLabelI18nKey={
                  current.questionId === "retirement_age_notice"
                    ? "q.retirement_age_notice.other_routes"
                    : undefined
                }
                secondaryActions={
                  current.questionId === "retirement_age_notice"
                    ? [
                        {
                          key: "second_home",
                          labelI18nKey:
                            "q.retirement_age_notice.opt.second_home",
                          onSelect: () => handleSelectCategory("second_home"),
                        },
                        {
                          key: "change",
                          labelI18nKey: "q.retirement_age_notice.opt.change",
                          onSelect: () => handleEdit("birth_date"),
                        },
                      ]
                    : state.blockedAnswer?.questionId === current.questionId &&
                        state.blockedAnswer.conflictsWithQuestionId ===
                          "sponsor_category"
                      ? [
                          {
                            key: "edit_sponsor",
                            labelI18nKey:
                              "q.investment_sponsoring_company_confirmed.edit_sponsor",
                            onSelect: () => handleEdit("sponsor_category"),
                          },
                        ]
                      : undefined
                }
                promptVars={
                  current.questionId === "retirement_age_notice"
                    ? { date: retirementAgeNoticeDate(state.facts, language) }
                    : undefined
                }
                onSkip={() => skip(current.questionId)}
                onBack={() => {
                  setOrigin(null);
                  setTrial(null);
                  back();
                }}
                canGoBack={canGoBack}
                presentation={
                  current.questionId === "in_indonesia"
                    ? "world"
                    : current.questionId === "holds_stay_permit"
                      ? "permit"
                      : current.questionId === "category"
                        ? "watershed"
                        : "default"
                }
                onPreviewOption={
                  current.questionId === "category"
                    ? setPreviewCategory
                    : undefined
                }
                noticeI18nKey={noticeFor(current.questionId, lane)}
                conflictI18nKey={conflictNoticeFor(
                  current.questionId,
                  state.blockedAnswer,
                )}
                currentAnswer={state.facts[current.questionId]}
                facts={state.facts}
              />
            )}

            {current.kind === "confirmation" && (
              <>
                <p className="oracle-atlas-eyebrow">{eyebrowText}</p>
                <div className="oracle-atlas-ribbon" aria-hidden="true">
                  <span />
                  <AtlasGlyph category={state.facts.category ?? "other"} />
                  <span />
                </div>
                {notice === "unknown" && (
                  <p role="status">
                    {language === "en"
                      ? "We can’t verify how long this result is valid. Review your answers before checking again."
                      : "Masa berlaku hasil ini belum dapat dipastikan. Periksa jawaban Anda sebelum memeriksa kembali."}
                  </p>
                )}
                {notice === "expired" && (
                  <p role="status">
                    {language === "en"
                      ? "Your result expired. Check your answers and confirm again."
                      : "Hasil Anda sudah kedaluwarsa. Periksa jawaban dan konfirmasikan kembali."}
                  </p>
                )}
                <ConfirmationCard
                  preserveFocusOn={automaticReview ? guideLink : undefined}
                  language={language}
                  facts={state.facts}
                  assumptions={assumptions}
                  interviewBranchesRemaining={interviewBranchesRemaining}
                  onBack={() => {
                    setNotice(null);
                    setOrigin(null);
                    setTrial(null);
                    back();
                  }}
                  onEdit={handleEdit}
                  onConfirm={revealVerdict}
                />
                {/* Z2 downloads now, while the network is idle, so it never
                    competes with the evaluation request on the next screen. */}
                <LivingPrefetch asset={ORACLE_Z2} enabled={motion} />
              </>
            )}

            {current.kind === "verdict" && (
              <>
                <p className="oracle-atlas-eyebrow">{eyebrowText}</p>
                {evaluating || outcome === null ? (
                  <div
                    className="oracle-verdict-card"
                    role="status"
                    aria-live="polite"
                  >
                    <p className="oracle-subhead">{sessionCopy.evaluating}</p>
                    {/* Zantara "reflecting" (Z2) replaces the spinner: one
                        motion per viewport. Poster only under reduced motion,
                        Save-Data, a slow network or the in-app Pause. */}
                    <LivingLoop
                      asset={ORACLE_Z2}
                      paused={!motion}
                      className="oracle-living-z2"
                      fallback={
                        <span
                          className="oracle-atlas-orbit"
                          aria-hidden="true"
                        />
                      }
                    />
                  </div>
                ) : (
                  <>
                    {!studyPresentation?.primary && (
                      <VerdictReveal
                        language={language}
                        state={outcome.state}
                        provenance={outcome.provenance}
                        legalStatus={
                          studyPresentation?.candidates[0]?.legal.status
                        }
                        isSecondHomeStudioOnly={isSecondHomeStudioOnly(outcome)}
                        isNoPathWithoutDoors={isNoPathWithoutDoors(outcome)}
                        workHandoff={shouldOfferWorkAssessment(
                          outcome,
                          state.facts,
                        )}
                      />
                    )}
                    {!internalMode && (
                      <VisitMap
                        outcome={outcome}
                        facts={state.facts}
                        language={language}
                        now={visitNow}
                        edit={handleEdit}
                        packChanged={differentPacks(earlier, outcome)}
                        previous={
                          trial?.outcome
                            ? {
                                outcome: trial.outcome,
                                facts: trial.original.facts,
                              }
                            : undefined
                        }
                      />
                    )}
                    <OutcomeSheet
                      language={language}
                      outcome={outcome}
                      facts={state.facts}
                      onSelectCategory={handleSelectCategory}
                      onCheckStay={
                        checkStay ? () => handleEdit("stay_days") : undefined
                      }
                      onEditMissingInput={handleEdit}
                      onAskMissingInput={handleAskFollowUp}
                    />
                    <ConsultantContact
                      key="assessment"
                      onWhatsAppOpen={trackReferralWhatsappOpen}
                      language={language}
                      guardianConsentRequired={guardianConsentRequired}
                      context="ASSESSMENT"
                      state={outcome.state as VisaOracleTelemetryState}
                      assessmentReference={outcomeAssessmentReference}
                      facts={state.facts}
                    />
                    <div className="oracle-no-print oracle-atlas-actions">
                      {outcome.state === "TEMPORARILY_UNAVAILABLE" &&
                        outcome.outage.retryable && (
                          <button
                            type="button"
                            className="oracle-option-card"
                            onClick={retryEvaluation}
                          >
                            {sessionCopy.retry}
                          </button>
                        )}
                      <button
                        type="button"
                        className="oracle-question__back"
                        onClick={handleReviewAnswers}
                      >
                        {translate(language, "verdict.edit_answers" as I18nKey)}
                      </button>
                      <button
                        type="button"
                        className="oracle-question__back"
                        onClick={handleRestart}
                      >
                        {translate(language, "restart.button")}
                      </button>
                    </div>
                    <details className="oracle-atlas-alternatives oracle-no-print">
                      <summary>{atlasCopy(language, "tools.explore")}</summary>
                      <div>
                        {CATEGORY_KEYS.filter(
                          (category) => category !== state.facts.category,
                        ).map((category) => (
                          <button
                            type="button"
                            key={category}
                            onClick={() => handleSelectCategory(category)}
                          >
                            {translate(
                              language,
                              `q.category.opt.${category}` as I18nKey,
                            )}
                            <span aria-hidden="true"> ↗</span>
                          </button>
                        ))}
                      </div>
                    </details>
                  </>
                )}
              </>
            )}
          </div>

          {/* FIX-ROUND-2 A7: a direct child of `<main>`, not of
              `.oracle-main__content` — that column is `position:relative`
              in the landscape layout, so the caption's `right`/`top`
              percentages used to resolve against its ~610px width instead
              of the full-width stage/scene box. */}
          {current.kind === "question" &&
            !isStageQuestion &&
            (current.questionId === "category" ? (
              <AtlasBranchCaption
                category={previewCategory}
                language={language}
                hub
              />
            ) : (
              isAtlasCategoryKey(state.facts.category) && (
                <AtlasBranchCaption
                  category={state.facts.category}
                  language={language}
                />
              )
            ))}
        </main>

        <footer className="oracle-footer">
          <p>{translate(language, "footer.disclaimer")}</p>
          <a href={oracleInternalHref("/visa-oracle/privacy", language)}>
            {translate(language, "footer.privacy")}
          </a>
        </footer>

        <AtlasRoute
          ref={routeDialogRef}
          language={language}
          history={state.history}
          facts={state.facts}
          onEdit={handleEdit}
          onSelectCategory={handleSelectCategory}
        />
      </div>
      <OracleGuide language={language} taxLinkRef={guideLink} />
    </div>
  );
}

function noticeFor(
  questionId: string,
  lane: ReturnType<typeof getLane>,
): I18nKey | undefined {
  if (questionId === "category" && lane)
    return `lane.${lane}.notice` as I18nKey;
  if (
    questionId === "review_gate" &&
    (lane === "expired" || lane === "urgent")
  ) {
    return `lane.${lane}.notice` as I18nKey;
  }
  return undefined;
}

/** Surfaces `FlowState.blockedAnswer` on the exact question screen it
 * blocked — `q.<questionId>.conflict` follows the same `q.<id>.hint` /
 * `q.<id>.why` naming convention every other question-scoped key uses. */
function conflictNoticeFor(
  questionId: string,
  blockedAnswer: BlockedAnswer | null,
): I18nKey | undefined {
  if (blockedAnswer?.questionId !== questionId) return undefined;
  return `q.${questionId}.conflict` as I18nKey;
}
