import {
  QUOTED_PRICE_REQUIRED_TEXT_ID,
  managedStageReason,
  needsQuotedPriceBefore,
} from "@/lib/api/crm/state-machine";

export const PRACTICE_STEPS = [
  { key: "inquiry", label: "Inquiry" },
  { key: "waiting_documents", label: "Documents" },
  { key: "sending_invoice", label: "Invoice" },
  { key: "on_process", label: "Processing" },
  { key: "completed", label: "Done" },
] as const;

export type PracticeStepKey = (typeof PRACTICE_STEPS)[number]["key"];

export interface PracticeStepState {
  key: PracticeStepKey;
  label: string;
  state: "past" | "now" | "next";
  jumping: boolean;
  disabled: boolean;
  title: string;
}

// Same mapping as the old stepper: legacy statuses belong to the stage they
// were folded into. Any other status (cancelled is the one in use) is -1.
const STATUS_TO_STEP = new Map<string, PracticeStepKey>(
  Object.entries({
    inquiry: "inquiry",
    waiting_documents: "waiting_documents",
    sending_invoice: "sending_invoice",
    waiting_payment: "sending_invoice",
    quotation_sent: "sending_invoice",
    on_process: "on_process",
    in_progress: "on_process",
    submitted_to_gov: "on_process",
    approved: "on_process",
    completed: "completed",
  } as Record<string, PracticeStepKey>),
);

export function currentStepIndex(status: string | null | undefined): number {
  const key = status ? STATUS_TO_STEP.get(status) : undefined;
  return PRACTICE_STEPS.findIndex((step) => step.key === key);
}

export function practiceStepStates({
  status,
  quotedPrice,
  canEdit,
  jumpingTo,
}: {
  status: string;
  quotedPrice: unknown;
  canEdit: boolean;
  jumpingTo: string | null;
}): PracticeStepState[] {
  const current = currentStepIndex(status);
  return PRACTICE_STEPS.map((step, index) => {
    const isCurrent = index === current;
    const needsPrice = needsQuotedPriceBefore(step.key, quotedPrice, status);
    const managed = managedStageReason(step.key);
    return {
      key: step.key,
      label: step.label,
      state:
        current === -1
          ? "next"
          : index < current
            ? "past"
            : isCurrent
              ? "now"
              : "next",
      jumping: jumpingTo === step.key,
      disabled:
        !canEdit || isCurrent || !!jumpingTo || needsPrice || Boolean(managed),
      title: isCurrent
        ? `Current: ${step.label}`
        : needsPrice
          ? `${step.label} — ${QUOTED_PRICE_REQUIRED_TEXT_ID}`
          : (managed ?? `Jump to: ${step.label}`),
    };
  });
}
