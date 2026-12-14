/**
 * Client-side bound for a partner's default commission value, mirroring the
 * backend check (`_commission_violation` in
 * apps/backend-rag/backend/app/routers/partners.py): a percentage is 0..100, a
 * flat amount is non-negative. The flat bound is stricter than the backend on
 * purpose: the column (NUMERIC(14,4)) would accept fractions, but an IDR
 * amount is a whole number.
 *
 * Returns the field error to show, or null when the value is valid.
 */
export function commissionValueError(
  type: "percentage" | "flat",
  raw: string,
): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return "Commission value is required";
  const value = Number(trimmed);
  if (!Number.isFinite(value)) return "Commission value must be a number";
  if (value < 0) return "Commission value must not be negative";
  if (type === "percentage") {
    if (value > 100) return "Commission rate must be between 0 and 100";
  } else if (!Number.isInteger(value)) {
    return "Commission amount must be a whole number of IDR";
  }
  return null;
}
