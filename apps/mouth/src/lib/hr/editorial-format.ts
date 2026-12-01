import type {
  EditorialDecision,
  EditorialEntry,
  EditorialKind,
  EditorialOrigin,
  EditorialRun,
} from "@/lib/api/hr/editorial";
import { bonusDayLabel, bonusMonthLabel } from "@/lib/hr/bonus-run-format";

/** First month a published piece can earn a bonus through this page. */
export const EDITORIAL_FIRST_MONTH = "2026-11";
export const EDITORIAL_FIRST_DAY = `${EDITORIAL_FIRST_MONTH}-01`;

export const KIND_LABEL: Record<EditorialKind, string> = {
  article: "Article",
  carousel: "Carousel",
};

export const ORIGIN_LABEL: Record<EditorialOrigin, string> = {
  manual: "Manual",
  excel_bulk: "Excel",
  news_room: "News Room",
  wr2: "WR2",
};

export const DECISION_LABEL: Record<EditorialDecision, string> = {
  approved: "Approved",
  good: "Good",
  excellent: "Excellent",
  rejected: "Rejected",
};

/** Labels of the ledger's editorial codes, which are not practice types. */
const LEDGER_CODE_LABEL: Record<string, string> = {
  editorial_article: "Editorial Article",
  editorial_carousel: "Editorial Carousel",
};

export function editorialCodeLabel(code: string | null | undefined) {
  return code ? (LEDGER_CODE_LABEL[code] ?? null) : null;
}

/** Same bounds as the server: whole rupiah. */
export const EDITORIAL_MAX_IDR = 100_000_000;

/** 100000 -> "100.000" */
export function groupedIdr(amount: number): string {
  return String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/** Plain digits or dot-grouped thousands within bounds; anything else is null, never guessed. */
export function parseIdr(text: string): number | null {
  const value = text.trim();
  if (!/^(\d+|\d{1,3}(\.\d{3})+)$/.test(value)) return null;
  const amount = Number(value.replace(/\./g, ""));
  return amount >= 1 && amount <= EDITORIAL_MAX_IDR ? amount : null;
}

/** 50000 -> "50k", 7500 -> "7,500" */
export function shortIdr(amount: number): string {
  return amount % 1000 === 0
    ? `${(amount / 1000).toLocaleString("en-US")}k`
    : amount.toLocaleString("en-US");
}

/** Months from the first editorial month to the month of `today` (YYYY-MM-DD), newest first. */
export function editorialMonths(today: string): string[] {
  const months: string[] = [];
  let [year, month] = EDITORIAL_FIRST_MONTH.split("-").map(Number);
  const last =
    today.slice(0, 7) > EDITORIAL_FIRST_MONTH
      ? today.slice(0, 7)
      : EDITORIAL_FIRST_MONTH;
  for (;;) {
    const key = `${year}-${String(month).padStart(2, "0")}`;
    if (key > last) return months;
    months.unshift(key);
    month += 1;
    if (month > 12) {
      month = 1;
      year += 1;
    }
  }
}

export function editorialMonthLabel(month: string, short = false): string {
  return bonusMonthLabel(`${month}-01`, short);
}

/** "2026-11-29" -> "29/11/2026", as written. */
export function editorialDate(iso: string): string {
  const [year, month, day] = iso.slice(0, 10).split("-");
  return `${day}/${month}/${year}`;
}

export function runLabel(run: EditorialRun): string {
  return run.closed
    ? "CLOSED"
    : `OPEN · Closes ${bonusDayLabel(run.approval_opens_on)}`;
}

export interface StatusView {
  label: string;
  /** A CSS colour expression made of R19 tokens. */
  tone: string;
}

export function entryStatusView(
  entry: Pick<EditorialEntry, "status" | "decision" | "ledger_id">,
): StatusView {
  const ref = entry.ledger_id != null ? ` · #${entry.ledger_id}` : "";
  switch (entry.status) {
    case "pending":
      return { label: "Pending", tone: "var(--state-warning)" };
    case "approved": {
      const decision = entry.decision
        ? DECISION_LABEL[entry.decision]
        : "Approved";
      return {
        label: `${decision}${ref}`,
        tone:
          entry.decision === "approved"
            ? "var(--state-info)"
            : "var(--state-success)",
      };
    }
    case "paid":
      return { label: `Paid${ref}`, tone: "var(--state-success)" };
    case "reversed":
      return { label: `Reversed${ref}`, tone: "var(--state-danger)" };
    case "cancelled":
      return { label: `Cancelled${ref}`, tone: "var(--bz-text-2)" };
    case "rejected":
      return { label: `Rejected${ref}`, tone: "var(--bz-text-2)" };
  }
}

/** The amount to show for a row, and whether the ledger has since voided it. */
export function entryBonus(
  entry: Pick<EditorialEntry, "status" | "approved_idr">,
): { amount: number; voided: boolean } | null {
  if (entry.approved_idr == null || entry.status === "pending") return null;
  return {
    amount: entry.approved_idr,
    voided: entry.status !== "approved" && entry.status !== "paid",
  };
}

export const UNKNOWN_MEMBER = "Unknown member";

/** A member's name, or an English fallback: the backend's name can be null. */
export function memberLabel(name: string | null | undefined): string {
  return name?.trim() ? name : UNKNOWN_MEMBER;
}
