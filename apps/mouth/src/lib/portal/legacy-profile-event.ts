/**
 * Profile notifications written before DAI-217 (#960, 27 Nov 2026) read
 * "Your profile has been updated: status, visa expiry." — raw field keys
 * with "_" turned into spaces. Those rows stay in portal_messages for good,
 * so the portal reads them here instead of touching the stored text.
 *
 * Only field NAMES are recovered: the old text never carried values, and none
 * is invented. Labels mirror `_FIELD_LABELS` in the backend
 * `portal_notification_service.py`. Any other text is returned untouched.
 */

const FIELD_LABELS: Record<string, string> = {
  status: "Status",
  "passport number": "Passport number",
  "passport expiry": "Passport expiry",
  "visa type": "Visa type",
  "visa expiry": "Visa expiry",
  address: "Address",
  city: "City",
  province: "Province",
  "date of birth": "Date of birth",
};

export const PROFILE_UPDATED_LABEL = "Profile updated";

// The timeline cuts content at 100 characters and appends "...".
const LEGACY = /^Your profile has been updated: (.+?)(\.\.\.|\.)$/;

/** Field labels of a legacy profile notification, or null if it is not one. */
export function legacyProfileFields(content: string): string[] | null {
  const match = LEGACY.exec(content.trim());
  if (!match) return null;
  const truncated = match[2] === "...";
  const keys = match[1].split(",").map((k) => k.trim().toLowerCase());
  // A cut-off list ends in a partial key: drop it rather than guess.
  if (truncated) keys.pop();
  const labels = keys
    .map((k) => FIELD_LABELS[k])
    .filter((l): l is string => Boolean(l));
  return labels;
}

/** "Profile updated: Status, Visa expiry." for a legacy row; else unchanged. */
export function readableSystemContent(content: string): string {
  const fields = legacyProfileFields(content);
  if (fields === null) return content;
  return fields.length > 0
    ? `${PROFILE_UPDATED_LABEL}: ${fields.join(", ")}.`
    : `${PROFILE_UPDATED_LABEL}.`;
}
