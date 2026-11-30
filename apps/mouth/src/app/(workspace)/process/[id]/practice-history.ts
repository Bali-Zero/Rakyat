import type { PracticeStatusChange } from "@/lib/api/crm/crm.types";
import { PRACTICE_STEPS, currentStepIndex } from "./practice-steps";

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export function statusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  const step = PRACTICE_STEPS.find((candidate) => candidate.key === status);
  if (step) return step.label;
  if (status === "cancelled") return "Cancelled";
  const text = status.replaceAll("_", " ");
  return `${text[0].toUpperCase()}${text.slice(1)}`;
}

export function historyLine(entry: PracticeStatusChange): {
  date: string;
  text: string;
  by: string | null;
  iso: string | null;
} {
  const timestamp = new Date(entry.at);
  const parses = !Number.isNaN(timestamp.getTime());
  const date = parses
    ? `${timestamp.getDate()} ${MONTHS[timestamp.getMonth()]}${
        timestamp.getFullYear() === new Date().getFullYear()
          ? ""
          : ` ${timestamp.getFullYear()}`
      }`
    : "—";
  const from = statusLabel(entry.from);
  const to = statusLabel(entry.to);

  return {
    date,
    text:
      entry.from === null || entry.from === entry.to ? to : `${from} → ${to}`,
    by: entry.by?.trim() || null,
    iso: parses ? entry.at : null,
  };
}

export function paymentPill(
  status: string | null | undefined,
  paymentStatus: string | null | undefined,
  history?: PracticeStatusChange[],
): { tone: "done" | "warn" | "need" | "wait"; label: string } {
  if (paymentStatus === "paid") return { tone: "done", label: "Paid" };
  if (paymentStatus === "partial")
    return { tone: "warn", label: "Partly paid" };

  const current = currentStepIndex(status);
  const hasReachedInvoice = history?.some(
    (entry) =>
      currentStepIndex(entry.from) >= 2 || currentStepIndex(entry.to) >= 2,
  );
  if ((current === 0 || current === 1) && !hasReachedInvoice) {
    return { tone: "wait", label: "Not invoiced yet" };
  }
  if (current >= 0) return { tone: "need", label: "Awaiting payment" };
  return { tone: "wait", label: "Unpaid" };
}

export function expiryNote(
  expiryDate: string | null | undefined,
  now: number,
  longSpan: (days: number) => string,
): string | null {
  if (!expiryDate) return null;
  const expiry = Date.parse(expiryDate);
  if (Number.isNaN(expiry)) return null;

  const days = Math.ceil((expiry - now) / 86_400_000);
  if (days < 0) return `Expired ${Math.abs(days)}d ago`;
  if (days === 0) return "Expires today";
  if (days <= 365) return `${days}d left`;
  return `${longSpan(days)} left`;
}
