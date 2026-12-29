import type { OutcomeViewModel } from "./outcome-view-model";
import { nextBaliMidnight } from "./tree";
import type { VisaOracleEvaluateResponse } from "./visa-oracle-contract";

/** Exclusive display deadline, after the engine adapter validates the assessment.
 * A local cap only shortens the life of a result. It cannot extend evidence. */
export function evaluationDeadline({
  decision,
  display,
  sources,
}: VisaOracleEvaluateResponse): number {
  const at = Date.parse(decision.evaluated_at);
  let limit = Math.min(at + 30 * 60_000, nextBaliMidnight(new Date(at)));
  if (
    !decision.candidates.length ||
    decision.candidates.some((c) => !c.source_refs.length)
  )
    return 0;
  const ids = new Set(decision.candidates.flatMap((c) => c.source_refs));
  for (const { availability } of display.candidates) {
    for (const axis of [
      availability.operational_availability,
      availability.bali_zero_service_availability,
    ]) {
      if (axis.status !== "UNKNOWN")
        for (const id of axis.source_refs) ids.add(id);
    }
  }
  for (const id of ids) {
    const source = sources.find((s) => s.source_record_id === id);
    if (!source || source.freshness.status !== "CURRENT") return 0;
    const { max_age_seconds: age, reason_code } = source.freshness;
    if (reason_code === "SOURCE_FRESHNESS_NOT_TIME_BOUNDED") {
      // A signed until-superseded policy has no age cutoff. The legal
      // period and every local display limit still apply.
      if (age != null) return 0;
    } else {
      if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 1)
        return 0;
      limit = Math.min(
        limit,
        Date.parse(source.freshness.verified_at) + age * 1000,
      );
    }
    if (source.legal_period_to != null)
      limit = Math.min(limit, Date.parse(source.legal_period_to));
  }
  for (const quote of decision.quotes) {
    if (quote.valid_until != null)
      limit = Math.min(limit, Date.parse(quote.valid_until));
  }
  return Number.isFinite(limit) ? limit : 0;
}

// Only a public positive assessment carries a time-limited recommendation.
export function isCurrentAssessment(out: OutcomeViewModel, now: number) {
  if (out.provenance !== "ENGINE" || out.state !== "SUPPORTED_CANDIDATES")
    return true;
  return (
    !!out.assessment.ruleset &&
    Number.isFinite(out.assessment.displayUntilMs) &&
    Date.parse(out.assessment.evaluatedAtIso) <= now + 60_000 &&
    now < (out.assessment.displayUntilMs ?? 0)
  );
}
