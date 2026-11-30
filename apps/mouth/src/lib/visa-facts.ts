import type { PracticeFacts } from "@/lib/types/practice-summary";

export type VisaFactName =
  "stay" | "allowed" | "not_allowed" | "usual_time" | "sponsor";

export interface VisaFactCell {
  name: VisaFactName;
  eyebrow: string;
  main: string;
  detail: string | null;
}

function plural(value: number, unit: "day" | "month" | "year") {
  return `${value} ${unit}${value === 1 ? "" : "s"}`;
}

function joinOptions(options: PracticeFacts["stay"]["options"]) {
  const values = options.map((option) => plural(option.value, option.unit));
  if (values.length === 0) return null;
  if (values.length === 1) return values[0];
  if (values.length === 2) return `${values[0]} or ${values[1]}`;
  return `${values.slice(0, -1).join(", ")} or ${values[values.length - 1]}`;
}

function sponsorDetail(sponsor: PracticeFacts["sponsor"]) {
  if (sponsor === "required") return "Sponsor required.";
  if (sponsor === "not_required") return "No sponsor needed.";
  if (sponsor === "conditional") return "Sponsor: depends on the case.";
  return null;
}

function sponsorMain(sponsor: PracticeFacts["sponsor"]) {
  if (sponsor === "required") return "Required";
  if (sponsor === "not_required") return "Not needed";
  if (sponsor === "conditional") return "Depends on the case";
  return null;
}

function stayCell(facts: PracticeFacts): VisaFactCell | null {
  const initialDays = facts.stay.initial_days;
  const main =
    initialDays !== null
      ? `${plural(initialDays, "day")}${facts.entry === "multiple" ? " per entry" : ""}`
      : joinOptions(facts.stay.options);
  if (!main) return null;

  let detail: string | null = null;
  if (facts.stay.extendable === false) {
    detail = "Not extendable.";
  } else if (facts.stay.extendable === true) {
    if (
      facts.stay.max_total_days !== null &&
      (initialDays === null || facts.stay.max_total_days > initialDays)
    ) {
      detail = `Extendable, up to ${plural(facts.stay.max_total_days, "day")} ${main.endsWith(" per entry") ? "per entry" : "in total"}.`;
    } else if (facts.stay.max_total_months !== null) {
      const months = facts.stay.max_total_months;
      detail = `Extendable, up to ${months % 12 === 0 ? plural(months / 12, "year") : plural(months, "month")} in total.`;
    } else if (facts.stay.max_total_days === null) {
      detail = "Extendable.";
    }
  }

  return { name: "stay", eyebrow: "Stay", main, detail };
}

export function visaFactsEyebrow(facts: PracticeFacts) {
  return facts.stage === "extension"
    ? `The visa being extended, from the ${facts.code} card`
    : `This visa, from the ${facts.code} card`;
}

function activityCell(
  name: "allowed" | "not_allowed",
  eyebrow: string,
  text: PracticeFacts["allowed"],
): VisaFactCell | null {
  if (!text) return null;
  return { name, eyebrow, main: text.main, detail: text.detail ?? null };
}

function activityCells(facts: PracticeFacts): VisaFactCell[] {
  return [
    activityCell("allowed", "Allowed", facts.allowed),
    activityCell("not_allowed", "Not allowed", facts.not_allowed),
  ].filter((cell): cell is VisaFactCell => cell !== null);
}

export function visaFactsSource(facts: PracticeFacts) {
  if (activityCells(facts).length > 0) {
    return `Source: visa card ${facts.code}, verified. Allowed and Not allowed are Bali Zero's English summary of the official texts on the card, not their wording.`;
  }
  return `Source: visa card ${facts.code}, verified. The card is the only place these facts are written.`;
}

export function visaFactCells(facts: PracticeFacts): VisaFactCell[] {
  const stay = stayCell(facts);
  const cells: VisaFactCell[] = [
    ...(stay ? [stay] : []),
    ...activityCells(facts),
  ];
  if (facts.stage !== "new") return cells;

  if (facts.usual_time !== null) {
    cells.push({
      name: "usual_time",
      eyebrow: "Usual time",
      main: facts.usual_time,
      detail: sponsorDetail(facts.sponsor),
    });
  } else {
    // A value outside the three the server sends is not guessed: no cell.
    const main = sponsorMain(facts.sponsor);
    if (main !== null) {
      cells.push({ name: "sponsor", eyebrow: "Sponsor", main, detail: null });
    }
  }
  return cells;
}
