import latestEditorialJson from "@/content/daily-editorial/latest.json";

export type EditorialMood = "alert" | "opportunity" | "structural" | "pulse";

export interface EditorialTakeaway {
  label: string;
  detail: string;
}

export interface EditorialSource {
  title: string;
  category: string;
  slug: string;
  url: string;
}

export interface EditorialCover {
  src: string;
  alt: string;
  caption: string;
  credit: string;
}

export interface DailyEditorial {
  date: string;
  slug: string;
  eyebrow: string;
  title: string;
  deck: string;
  mood: EditorialMood;
  mood_label: string;
  mood_note: string;
  byline: string;
  reading_time_min: number;
  paragraphs: string[];
  takeaways: EditorialTakeaway[];
  sources: EditorialSource[];
  cover: EditorialCover;
  generated_by: {
    curator: string;
    writer: string;
  };
}

export interface EditorialMoodTheme {
  mood: EditorialMood;
  label: string;
  accentLight: string;
  accentDark: string;
  surfaceTintLight: string;
  surfaceTintDark: string;
  badgeBgLight: string;
  badgeInkLight: string;
  badgeBgDark: string;
  badgeInkDark: string;
  borderLight: string;
  borderDark: string;
  primaryInkLight: string;
  primaryInkDark: string;
}

/**
 * Pinned R19 mood tokens. No color-mix(), no danger red tokens on Kita,
 * and WCAG AA contrast (>= 4.5:1) verified across both light paper and Kita dark surface.
 */
export const DAILY_EDITORIAL_MOODS: Record<EditorialMood, EditorialMoodTheme> =
  {
    alert: {
      mood: "alert",
      label: "Compliance Alert",
      accentLight: "#A44B36",
      accentDark: "#E29578",
      surfaceTintLight: "#FBF3EE",
      surfaceTintDark: "#241916",
      badgeBgLight: "#F3E1D8",
      badgeInkLight: "#7D3221",
      badgeBgDark: "#3B221B",
      badgeInkDark: "#F4BBA5",
      borderLight: "#DFC3B5",
      borderDark: "#5A362B",
      primaryInkLight: "#FFFFFF",
      primaryInkDark: "#121A22",
    },
    opportunity: {
      mood: "opportunity",
      label: "Window Open",
      accentLight: "#215A46",
      accentDark: "#7CC7AA",
      surfaceTintLight: "#EFF6F3",
      surfaceTintDark: "#14221D",
      badgeBgLight: "#DCECE5",
      badgeInkLight: "#164232",
      badgeBgDark: "#1E382E",
      badgeInkDark: "#9CE0C5",
      borderLight: "#BDD8CD",
      borderDark: "#2D5244",
      primaryInkLight: "#FFFFFF",
      primaryInkDark: "#121A22",
    },
    structural: {
      mood: "structural",
      label: "Structural Shift",
      accentLight: "#233D52",
      accentDark: "#90B4D4",
      surfaceTintLight: "#F0F3F6",
      surfaceTintDark: "#151E27",
      badgeBgLight: "#DFE7EE",
      badgeInkLight: "#1A2E3E",
      badgeBgDark: "#213140",
      badgeInkDark: "#B4D0E8",
      borderLight: "#C3D0DC",
      borderDark: "#31495E",
      primaryInkLight: "#FFFFFF",
      primaryInkDark: "#121A22",
    },
    pulse: {
      mood: "pulse",
      label: "Market Pulse",
      accentLight: "#8A5A19",
      accentDark: "#E0B36B",
      surfaceTintLight: "#FAF5EB",
      surfaceTintDark: "#221D14",
      badgeBgLight: "#F0E4CC",
      badgeInkLight: "#613D0D",
      badgeBgDark: "#362B19",
      badgeInkDark: "#F0CC8E",
      borderLight: "#DFCCA9",
      borderDark: "#534226",
      primaryInkLight: "#FFFFFF",
      primaryInkDark: "#121A22",
    },
  };

export function getMoodTheme(mood: EditorialMood): EditorialMoodTheme {
  return DAILY_EDITORIAL_MOODS[mood] ?? DAILY_EDITORIAL_MOODS.structural;
}

export function getLatestDailyEditorial(): DailyEditorial {
  return latestEditorialJson as DailyEditorial;
}

export function formatEditorialDate(isoDate: string): string {
  const parsed = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return parsed.toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

const MAX_EDITORIAL_ALT_LEN = 110;

/**
 * Normalizes editorial cover alt text and clamps it to `maxLen` on a word
 * boundary so future daily briefs stay within crawler alt-length budgets.
 */
export function formatEditorialAlt(
  alt: string,
  maxLen = MAX_EDITORIAL_ALT_LEN,
): string {
  if (maxLen <= 0) return "";
  const normalized = alt.replace(/\s+/g, " ").trim();
  if (normalized.length <= maxLen) return normalized;
  if (maxLen === 1) return normalized.slice(0, 1);
  const sliced = normalized.slice(0, maxLen - 1).trimEnd();
  const lastSpace = sliced.lastIndexOf(" ");
  const base =
    lastSpace >= Math.floor(maxLen * 0.5) ? sliced.slice(0, lastSpace) : sliced;
  const trimmed = base.replace(/[.,;:\-\s]+$/, "");
  return trimmed.length > 0 ? `${trimmed}.` : normalized.slice(0, maxLen);
}
