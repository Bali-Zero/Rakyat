import type { Language } from "./flow";
import { isCurrentAssessment } from "./evaluation-expiry";
import type { OracleFacts } from "./tree";
import type {
  OutcomeViewModel,
  OutcomeCandidate,
  SupportedCandidatesOutcome,
} from "./outcome-view-model";
import { translate } from "./i18n";
import { stayCopy } from "./stay-details";

type Verified = SupportedCandidatesOutcome & { provenance: "ENGINE" };
type Row = { label: string; before: string; after: string };
export type Comparison = "expired" | "rules" | "facts" | "unavailable" | Row[];

export function verifiedVisit(out: OutcomeViewModel): out is Verified {
  return (
    out.state === "SUPPORTED_CANDIDATES" &&
    out.provenance === "ENGINE" &&
    out.candidates.length > 0 &&
    out.candidates.every((c) => !!c.initialStay)
  );
}

// A single permit quote does not price an entire multi-entry itinerary.
export function singleVisit(facts: OracleFacts) {
  return (
    facts.trip_scope === "single" &&
    facts.entry_pattern === "SINGLE" &&
    /^[1-9]\d*$/.test(facts.stay_days ?? "") &&
    Number.isSafeInteger(Number(facts.stay_days))
  );
}

export function visitHeadline(
  c: OutcomeCandidate,
  lang: Language,
  days: number,
) {
  const name = c.code;
  const period =
    days + (lang === "id" ? " hari" : days === 1 ? " day" : " days");
  switch (c.initialStay?.coverage) {
    case "initial":
      return lang === "id"
        ? name + " dapat mencakup " + period + "."
        : name + " can cover " + period + ".";
    case "extension":
      return lang === "id"
        ? name + " perlu diperpanjang untuk masa tinggal ini."
        : name + " needs an extension for this stay.";
    default:
      return lang === "id"
        ? "Periksa apakah " + name + " mencakup seluruh masa tinggal."
        : "Check whether " + name + " covers the full stay.";
  }
}

export function visitExpires(out: OutcomeViewModel) {
  return verifiedVisit(out) ? (out.assessment.displayUntilMs ?? 0) : 0;
}

export function visitTotal(c: OutcomeCandidate, lang: Language) {
  if (c.price.status !== "AVAILABLE" || c.initialStay?.coverage !== "initial")
    return lang === "id" ? "Minta penawaran" : "Quote needed";
  if (c.price.amount === 0) return translate(lang, "outcome.price_free");
  return (
    (lang === "id" ? "Rp" : "IDR ") +
    String(c.price.amount).replace(
      /\B(?=(\d{3})+(?!\d))/g,
      lang === "id" ? "." : ",",
    )
  );
}
export function compareVisits(
  old: OutcomeViewModel,
  next: OutcomeViewModel,
  previous: OracleFacts,
  facts: OracleFacts,
  lang: Language,
  now: number,
): Comparison {
  if (!verifiedVisit(old) || !verifiedVisit(next)) return "unavailable";
  const a = old.assessment.ruleset,
    b = next.assessment.ruleset;
  if (
    !a?.digest ||
    a.digest !== b?.digest ||
    a.id !== b.id ||
    a.version !== b.version ||
    a.sequence !== b.sequence
  )
    return "rules";
  if (
    !Number.isFinite(now) ||
    !isCurrentAssessment(old, now) ||
    !isCurrentAssessment(next, now)
  )
    return "expired";
  if (
    Object.keys({ ...previous, ...facts }).some(
      (key) => key !== "stay_days" && previous[key] !== facts[key],
    )
  )
    return "facts";
  if (!singleVisit(facts) || !singleVisit(previous)) return "unavailable";
  const t = (en: string, id: string) => (lang === "id" ? id : en);
  const rows: Row[] = [];
  function add(label: string, before: string, after: string) {
    if (before !== after) rows.push({ label, before, after });
  }
  const codes = (o: Verified) => o.candidates.map((c) => c.code).join(", ");
  add(t("Options", "Opsi"), codes(old), codes(next));
  const stay = (c: OutcomeCandidate) => {
    const copy = stayCopy(lang, c.initialStay)!;
    const d = c.initialStay!.days;
    return c.initialStay!.coverage === "extension"
      ? t(
          "Beyond " + d + " days, an extension requires approval.",
          "Setelah " + d + " hari, perpanjangan memerlukan persetujuan.",
        )
      : [copy.initial, copy.condition].filter(Boolean).join(" ");
  };
  const docs = (c: OutcomeCandidate) =>
    c.documents
      .map(
        (d) =>
          d.label[lang] +
          (d.status === "REQUIRED"
            ? t(" (required)", " (wajib)")
            : d.status === "CONDITIONAL"
              ? t(" (conditional)", " (bersyarat)")
              : t(" (check)", " (periksa)")),
      )
      .sort()
      .join(" · ") || t("None listed", "Tidak tercantum");
  for (const c of next.candidates) {
    const before = old.candidates.find((x) => x.code === c.code);
    if (!before) continue;
    const prefix = c.code + " · ";
    add(prefix + t("Stay", "Masa tinggal"), stay(before), stay(c));
    add(
      prefix + t("Full stay", "Seluruh masa tinggal"),
      visitTotal(before, lang),
      visitTotal(c, lang),
    );
    add(prefix + t("Documents", "Dokumen"), docs(before), docs(c));
  }
  return rows;
}
