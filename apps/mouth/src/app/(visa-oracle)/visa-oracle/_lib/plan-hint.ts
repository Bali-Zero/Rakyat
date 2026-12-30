import type { Language } from "./flow";
import { QUESTIONS } from "./tree";

// Restricted grammar for optional suggestions. It has no visa, price or rule
// knowledge. Do not retain, log, transmit or echo the visitor's sentence.
export type PlanHint = {
  location?: "yes" | "no";
  category?: "tourism" | "study" | "work";
  days?: string;
  tax?: true;
};

export function planDays(days: string, language: Language): string {
  return days + (language === "id" ? " hari" : days === "1" ? " day" : " days");
}

export function suggestPlan(input: string): PlanHint {
  if (input.length > 140) return {};
  let line = input
    .toLowerCase()
    .trim()
    .replaceAll("’", "'")
    .replace(/\s+/g, " ")
    .replace(/[.!]$/, "");
  if (
    /^(tax|tax advice|i need tax advice|pajak|konsultasi pajak|saya butuh bantuan pajak)$/.test(
      line,
    )
  )
    return { tax: true };
  const hint: PlanHint = {};
  const location = line.match(
    /^(?:i(?:'m| am) (?:currently |still )?(in (?:bali|indonesia)|outside indonesia)(?: right now| now)?|saya (?:sekarang |sedang )?(di (?:bali|indonesia)|di luar indonesia)(?: sekarang)?)(?:$|, | and | dan )/,
  );
  // Being outside Bali does not tell us whether someone is in Indonesia.
  if (location) {
    hint.location =
      location[1] === "outside indonesia" || location[2] === "di luar indonesia"
        ? "no"
        : "yes";
    line = line.slice(location[0].length);
    if (!line) return hint;
  }
  if (
    /^(?:(?:i want to |i plan to )?work in (?:bali|indonesia)|(?:saya mau |saya ingin )?bekerja di (?:bali|indonesia))$/.test(
      line,
    )
  )
    return { ...hint, category: "work" };
  if (
    /^(?:(?:i want to |i plan to )?study in (?:bali|indonesia)|(?:saya mau |saya ingin )?belajar di (?:bali|indonesia))$/.test(
      line,
    )
  )
    return { ...hint, category: "study" };
  const holiday = line.match(
    /^(?:(?:i(?:'m| am) planning )?(?:a )?(?:holiday|vacation|tourism)(?: in (?:bali|indonesia))?(?: for ([1-9]\d{0,4}) days?)?|(?:saya mau |saya ingin )?(?:liburan|berwisata)(?: (?:di|ke) (?:bali|indonesia))?(?: (?:selama )?([1-9]\d{0,4}) hari)?|(?:a )?([1-9]\d{0,4})[- ]day (?:holiday|vacation)(?: in (?:bali|indonesia))?)$/,
  );
  if (!holiday) return {};
  const days = holiday[1] || holiday[2] || holiday[3];
  if (days && Number(days) > QUESTIONS.stay_days.numberInput!.max) return {};
  return days
    ? { ...hint, category: "tourism", days }
    : { ...hint, category: "tourism" };
}
