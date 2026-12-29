"use client";

import { useEffect, useId, useState } from "react";
import { HelpCircle } from "lucide-react";
import type { Language } from "../_lib/flow";
import type { QuestionDecisionMapping } from "../_lib/tree";
import { translate, type I18nKey } from "../_lib/i18n";

export interface WhyWeAskProps {
  language: Language;
  i18nKey: I18nKey;
  decisionMapping: QuestionDecisionMapping;
  variant?: "disclosure" | "inline";
}

/**
 * The "gov-demo armor" (design doc §3): a disclosure glyph on every
 * sensitive question. Until a claim-level source ledger is frozen, it shows
 * the exact engine fact boundary (or clearly labels human-only context)
 * instead of presenting a historical regulation as proof of a live claim.
 */
export function WhyWeAsk({
  language,
  i18nKey,
  decisionMapping,
  variant = "disclosure",
}: WhyWeAskProps) {
  const [phase, setPhase] = useState<"closed" | "open" | "closing">("closed");
  const open = phase === "open";
  const panelId = useId();
  useEffect(() => {
    if (phase !== "closing") return;
    // A preference change or interrupted transition can cancel transitionend.
    const timer = setTimeout(
      () => setPhase((value) => (value === "closing" ? "closed" : value)),
      260,
    );
    return () => clearTimeout(timer);
  }, [phase]);
  const label = translate(language, "whyweask.trigger");
  const spokenLabel = translate(language, "whyweask.trigger.aria");
  // Fall back to the button text when a translation rephrases the voice command.
  const ariaLabel = spokenLabel.startsWith(label) ? spokenLabel : undefined;

  return (
    <div
      className={`oracle-whyweask${variant === "inline" ? " oracle-whyweask--inline" : ""}`}
    >
      {variant === "disclosure" && (
        <button
          type="button"
          className="oracle-whyweask__trigger"
          aria-expanded={open}
          aria-controls={panelId}
          aria-label={ariaLabel}
          onClick={(event) => {
            const motion = event.currentTarget.closest(
              '.oracle-root[data-motion="on"]',
            );
            setPhase(!open ? "open" : motion ? "closing" : "closed");
          }}
        >
          <HelpCircle aria-hidden="true" size={16} />
          {label}
        </button>
      )}
      {variant === "inline" ? (
        // D11: the technical "Decision input: <fact path>" / "Human context
        // only — not transmitted as an engine fact." line is
        // implementation-internal metadata with no place on the public
        // surface. `decisionMapping` stays a required prop (some future
        // caller may want it again) but is no longer read here.
        <div className="oracle-whyweask__panel">
          <p style={{ margin: 0 }}>{translate(language, i18nKey)}</p>
        </div>
      ) : (
        phase !== "closed" && (
          <div
            className="oracle-disclosure-motion"
            data-phase={phase}
            aria-hidden={open ? undefined : true}
            onTransitionEnd={(event) => {
              if (
                phase === "closing" &&
                event.target === event.currentTarget &&
                event.propertyName === "grid-template-rows"
              )
                setPhase("closed");
            }}
          >
            <div className="oracle-disclosure-clip">
              <div id={panelId} className="oracle-whyweask__panel">
                <p style={{ margin: 0 }}>{translate(language, i18nKey)}</p>
              </div>
            </div>
          </div>
        )
      )}
    </div>
  );
}
