/**
 * Whole-number syntax of the interview's number questions (rupiah, dollars,
 * days, months: all have step 1). A text input with a numeric keyboard keeps
 * non-digits visible so that browsers cannot silently change the amount
 * before validation. Only ASCII digits are accepted. Anything else (a decimal, an exponent, a sign, blanks) is refused
 * BEFORE conversion, because `Number("9999999999.9999999")` rounds to
 * 10000000000 and would turn an invalid figure into a valid one.
 */
export function parseWholeNumberInput(
  raw: string,
  min: number,
  max: number,
): number | null {
  if (!/^\d+$/.test(raw)) return null;
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < min || value > max) return null;
  return value;
}
