export const PROCESS_COCKPIT_MODES = [
  "off",
  "preview",
  "admin",
  "all",
] as const;

export type ProcessCockpitMode = (typeof PROCESS_COCKPIT_MODES)[number];

const PROCESS_COCKPIT_MODE_SET = new Set<string>(PROCESS_COCKPIT_MODES);

export function processCockpitMode(
  raw: string | undefined = process.env.NEXT_PUBLIC_PROCESS_COCKPIT,
): ProcessCockpitMode {
  const normalized = raw?.trim().toLowerCase();
  return normalized && PROCESS_COCKPIT_MODE_SET.has(normalized)
    ? (normalized as ProcessCockpitMode)
    : "off";
}

export function showProcessCockpit(
  mode: ProcessCockpitMode,
  { isAdmin, preview }: { isAdmin: boolean; preview: boolean },
): boolean {
  if (mode === "all") return true;
  if (mode === "admin") return isAdmin;
  return mode === "preview" && isAdmin && preview;
}
