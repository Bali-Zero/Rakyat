"use client";

import { useEffect, useRef } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { CheckCircle2, CircleAlert, HelpCircle, Info } from "lucide-react";
import type { Language } from "../_lib/flow";
import type {
  LegalSupportStatus,
  OutcomeState,
  OutcomeViewModel,
} from "../_lib/outcome-view-model";
import { translate, BODY_FIRST, type I18nKey } from "../_lib/i18n";

export interface VerdictRevealProps {
  language: Language;
  state: OutcomeState;
  provenance: OutcomeViewModel["provenance"];
  /** Only meaningful for SUPPORTED_CANDIDATES — the strongest candidate's
   * legal support status. Operational and Bali Zero service availability
   * remain separate in OutcomeSheet. */
  legalStatus?: LegalSupportStatus;
  /**
   * D23 "OPTION B-STUDIO": true when `engine-adapter.ts`'s
   * `isSecondHomeStudioOnly(outcome)` is true — the Studio review code is the
   * ONLY review reason. Only meaningful alongside `state ===
   * "HUMAN_REVIEW_REQUIRED"`; selects the Studio-specific headline/
   * description instead of the generic human-review copy, which must never
   * appear anywhere on a Studio-only outcome.
   */
  isSecondHomeStudioOnly?: boolean;
  /**
   * True when `isNoPathWithoutDoors(outcome)` is true — a NO_SUPPORTED_PATH
   * that carries no alternative. Selects the headline/description that
   * promise no "what instead" and no open door.
   */
  isNoPathWithoutDoors?: boolean;
  locallyPaidVisit?: boolean;
}

const STATE_ICON: Record<OutcomeState, typeof CheckCircle2> = {
  SUPPORTED_CANDIDATES: CheckCircle2,
  HUMAN_REVIEW_REQUIRED: HelpCircle,
  NO_SUPPORTED_PATH: CircleAlert,
  TEMPORARILY_UNAVAILABLE: Info,
  NEEDS_INPUT: Info,
};

// Finding #14 (adversarial review 2026-07-17): exported so OutcomeSheet's
// comparison-table eligibility chips use the SAME icon set as the hero
// verdict chip above them — previously OutcomeSheet rendered eligibility
// as color+text only in that table, a spec hard-constraint-4 violation
// (never color-alone) that this module already solved once, locally.
export const LEGAL_STATUS_ICON: Record<
  LegalSupportStatus,
  typeof CheckCircle2
> = {
  SUPPORTED: CheckCircle2,
  CONDITIONAL: HelpCircle,
  NOT_SUPPORTED: CircleAlert,
  UNKNOWN: HelpCircle,
};

/** A restrained state reveal. Motion never carries decision meaning and is
 * removed entirely for people who prefer reduced motion. */
export function VerdictReveal({
  language,
  state,
  provenance,
  legalStatus,
  isSecondHomeStudioOnly,
  isNoPathWithoutDoors,
  locallyPaidVisit,
}: VerdictRevealProps) {
  const reducedMotion = useReducedMotion();
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, [state]);

  const StateIcon = STATE_ICON[state] ?? Info;
  const workHandoff =
    locallyPaidVisit &&
    (state === "NEEDS_INPUT" || state === "NO_SUPPORTED_PATH");
  const bodyFirst = BODY_FIRST[language];
  // The state is what the server actually decided and is always the more
  // specific, honest signal — including for a non-ENGINE provenance that
  // still carries a genuine state (e.g. a degraded CLIENT_GUARD outcome
  // that honestly reports HUMAN_REVIEW_REQUIRED rather than pretending no
  // evaluation happened). Generic provenance copy is reserved for the one
  // case where state itself carries no information: TEMPORARILY_UNAVAILABLE
  // from a non-ENGINE origin (network failure, shadow mode, preview, or a
  // client-side hold that never reached a real state at all).
  const useProvenanceCopy =
    provenance !== "ENGINE" && state === "TEMPORARILY_UNAVAILABLE";
  // D23 "OPTION B-STUDIO": takes priority over the generic HUMAN_REVIEW_
  // REQUIRED copy — that copy says "needs a human, not an algorithm", which
  // this ONE review reason must never say anywhere on the page.
  const useSecondHomeStudioCopy =
    !useProvenanceCopy &&
    state === "HUMAN_REVIEW_REQUIRED" &&
    isSecondHomeStudioOnly === true;
  const useNoDoorCopy =
    !useProvenanceCopy &&
    state === "NO_SUPPORTED_PATH" &&
    isNoPathWithoutDoors === true;
  const headlineKey = useProvenanceCopy
    ? (`verdict.provenance_headline.${provenance}` as I18nKey)
    : useSecondHomeStudioCopy
      ? ("verdict.headline.SECOND_HOME_STUDIO" as I18nKey)
      : useNoDoorCopy
        ? ("verdict.headline.NO_SUPPORTED_PATH_NO_DOOR" as I18nKey)
        : (`verdict.headline.${state}` as I18nKey);
  const descriptionKey = useProvenanceCopy
    ? (`verdict.provenance_description.${provenance}` as I18nKey)
    : useSecondHomeStudioCopy
      ? ("verdict.state_description.SECOND_HOME_STUDIO" as I18nKey)
      : useNoDoorCopy
        ? ("verdict.state_description.NO_SUPPORTED_PATH_NO_DOOR" as I18nKey)
        : (`verdict.state_description.${state}` as I18nKey);

  const heading = (
    <h1
      className="oracle-headline"
      style={{
        marginTop: bodyFirst ? "var(--space-2)" : "var(--space-3)",
        display: "flex",
        alignItems: "center",
        gap: "var(--space-2)",
      }}
      tabIndex={-1}
      ref={headingRef}
    >
      <StateIcon aria-hidden="true" size={28} />
      {translate(
        language,
        workHandoff ? "verdict.headline.LOCAL_PAY" : headlineKey,
      )}
    </h1>
  );
  const body = (
    <p
      className="oracle-subhead"
      style={{ marginTop: bodyFirst ? "var(--space-3)" : "var(--space-2)" }}
    >
      {translate(
        language,
        workHandoff ? "verdict.state_description.LOCAL_PAY" : descriptionKey,
      )}
    </p>
  );

  return (
    <motion.div
      className="oracle-verdict-card"
      initial={reducedMotion ? undefined : { y: 6 }}
      animate={reducedMotion ? undefined : { y: 0 }}
      transition={{
        duration: reducedMotion ? 0 : 0.2,
        ease: [0.4, 0, 0.2, 1],
      }}
    >
      {legalStatus && (
        <span
          className="oracle-verdict-chip"
          data-state={legalStatus.toLowerCase()}
        >
          {(() => {
            const Icon = LEGAL_STATUS_ICON[legalStatus];
            return <Icon aria-hidden="true" size={16} />;
          })()}
          {translate(language, `outcome.status.${legalStatus}` as I18nKey)}
        </span>
      )}
      {/* Finding #16: design doc §3's ID register is body-first — swap
          render order per language rather than hardcoding EN's
          headline-then-body convention. */}
      {bodyFirst ? (
        <>
          {body}
          {heading}
        </>
      ) : (
        <>
          {heading}
          {body}
        </>
      )}
    </motion.div>
  );
}
