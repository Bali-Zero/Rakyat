/** The practice type whose practices carry no service card (V8b). */
export const CUSTOM_PRACTICE_TYPE_CODE = "other_custom";

export function isCustomPractice(practice: {
  practice_type_code?: string | null;
}): boolean {
  return practice.practice_type_code === CUSTOM_PRACTICE_TYPE_CODE;
}

/**
 * "Custom · <title>" for a Custom practice that has a service name; null for
 * every other practice (a title on another type is not shown here), so each
 * header keeps its own fallback. Plain text only: render it as a React child.
 */
export function practiceHeading(practice: {
  practice_type_code?: string | null;
  practice_type_name?: string | null;
  title?: string | null;
}): string | null {
  if (!isCustomPractice(practice)) return null;
  const title = practice.title?.trim();
  if (!title) return null;
  const name = practice.practice_type_name?.trim() || "Custom";
  return `${name} · ${title}`;
}
