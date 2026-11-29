import { describe, expect, it } from "vitest";
import {
  QUOTED_PRICE_REQUIRED_TEXT_ID,
  managedStageReason,
} from "@/lib/api/crm/state-machine";
import {
  PRACTICE_STEPS,
  currentStepIndex,
  practiceStepStates,
} from "./practice-steps";

const KEYS = [
  "inquiry",
  "waiting_documents",
  "sending_invoice",
  "on_process",
  "completed",
];

const CASES: Array<[string, number]> = [
  ["inquiry", 0],
  ["waiting_documents", 1],
  ["sending_invoice", 2],
  ["on_process", 3],
  ["completed", 4],
  ["cancelled", -1],
  ["waiting_payment", 2],
  ["quotation_sent", 2],
  ["in_progress", 3],
  ["submitted_to_gov", 3],
  ["approved", 3],
  ["some_unknown_word", -1],
  ["constructor", -1],
];

describe("PRACTICE_STEPS", () => {
  it("lists the five stages in order with their labels", () => {
    expect(PRACTICE_STEPS.map((s) => [s.key, s.label])).toEqual([
      ["inquiry", "Inquiry"],
      ["waiting_documents", "Documents"],
      ["sending_invoice", "Invoice"],
      ["on_process", "Processing"],
      ["completed", "Done"],
    ]);
  });
});

describe("currentStepIndex", () => {
  it.each(CASES)("%s is at index %i", (status, index) => {
    expect(currentStepIndex(status)).toBe(index);
  });

  it("is -1 for an empty status", () => {
    expect(currentStepIndex(null)).toBe(-1);
    expect(currentStepIndex(undefined)).toBe(-1);
    expect(currentStepIndex("")).toBe(-1);
  });
});

describe("practiceStepStates", () => {
  const run = (
    status: string,
    over: Partial<Parameters<typeof practiceStepStates>[0]> = {},
  ) =>
    practiceStepStates({
      status,
      quotedPrice: 1000,
      canEdit: true,
      jumpingTo: null,
      ...over,
    });

  it.each(CASES)("%s: past, now and next states", (status, index) => {
    const states = run(status).map((s) => s.state);
    expect(states).toEqual(
      KEYS.map((_, i) =>
        index === -1
          ? "next"
          : i < index
            ? "past"
            : i === index
              ? "now"
              : "next",
      ),
    );
  });

  it.each(CASES)("%s: keys and labels follow the stages", (status) => {
    expect(run(status).map((s) => [s.key, s.label])).toEqual(
      PRACTICE_STEPS.map((s) => [s.key, s.label]),
    );
  });

  it.each(CASES)(
    "%s: disabled and title as the old stepper",
    (status, index) => {
      for (const canEdit of [true, false]) {
        for (const quotedPrice of [1000, null, 0]) {
          for (const jumpingTo of [null, "on_process"]) {
            const steps = run(status, { canEdit, quotedPrice, jumpingTo });
            steps.forEach((step, i) => {
              const isCurrent = i === index;
              const managed = managedStageReason(step.key);
              const needsPrice =
                step.key === "sending_invoice" &&
                !(index === 2) &&
                !(typeof quotedPrice === "number" && quotedPrice > 0);
              expect(step.disabled).toBe(
                !canEdit ||
                  isCurrent ||
                  jumpingTo !== null ||
                  needsPrice ||
                  Boolean(managed),
              );
              expect(step.title).toBe(
                isCurrent
                  ? `Current: ${step.label}`
                  : needsPrice
                    ? `${step.label} — ${QUOTED_PRICE_REQUIRED_TEXT_ID}`
                    : (managed ?? `Jump to: ${step.label}`),
              );
              expect(step.jumping).toBe(jumpingTo === step.key);
            });
          }
        }
      }
    },
  );

  it("lets an editor jump back to Documents from Invoice", () => {
    const docs = run("sending_invoice")[1];
    expect(docs.disabled).toBe(false);
    expect(docs.title).toBe("Jump to: Documents");
  });

  it("blocks Invoice without a quoted price, with the reason in the title", () => {
    const invoice = run("waiting_documents", { quotedPrice: null })[2];
    expect(invoice.disabled).toBe(true);
    expect(invoice.title).toBe(`Invoice — ${QUOTED_PRICE_REQUIRED_TEXT_ID}`);
  });

  it("does not block a practice already in Invoice for a missing price", () => {
    const states = run("sending_invoice", { quotedPrice: null });
    expect(states[2].title).toBe("Current: Invoice");
    expect(states[1].disabled).toBe(false);
  });

  it("disables the stages managed by Accounting, with their reason", () => {
    const states = run("sending_invoice");
    expect(states[3].disabled).toBe(true);
    expect(states[3].title).toBe("Started by Accounting after full settlement");
    expect(states[4].title).toBe("Complete from Final delivery");
  });

  it("marks only the stage being jumped to as jumping", () => {
    const states = run("inquiry", { jumpingTo: "waiting_documents" });
    expect(states.map((s) => s.jumping)).toEqual([
      false,
      true,
      false,
      false,
      false,
    ]);
    expect(states.every((s) => s.disabled)).toBe(true);
  });
});
