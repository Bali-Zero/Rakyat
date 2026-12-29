import { describe, expect, it } from "vitest";
import { initialFlowState, flowReducer, createInterviewSnapshot } from "./flow";

const today = new Date("2026-12-29T04:00:00Z");
function earlierVisit() {
  let s = flowReducer(initialFlowState("en", 3), { type: "ADVANCE" });
  for (const [questionId, value] of [
    ["in_indonesia", "no"],
    ["holds_stay_permit", "no"],
    ["nationalities", "IT"],
    ["birth_date", "1990-01-01"],
    ["category", "tourism"],
    ["trip_scope", "single"],
    ["stay_days", "21"],
    ["entry_pattern", "SINGLE"],
    ["review_gate", "none"],
  ]) {
    expect(s.history[s.history.length - 1]).toEqual({
      kind: "question",
      questionId,
    });
    s = flowReducer(s, { type: "ANSWER", questionId, value, today });
  }
  expect(s.history[s.history.length - 1]?.kind).toBe("confirmation");
  return flowReducer(s, { type: "ADVANCE" });
}

describe("Atlas revisions", () => {
  it("refuses to rewrite the capture time if the clock rolls back", () => {
    const first = earlierVisit();
    const previous = createInterviewSnapshot(first, today);
    const edit = flowReducer(first, { type: "EDIT", questionId: "stay_days" });
    const undo = flowReducer(edit, {
      type: "UNDO_REVISION",
      previous,
      today: new Date(today.getTime() - 1),
    });
    expect(undo).toBe(edit);
  });
  it("keeps a compatible entry pattern but asks for declarations again", () => {
    const first = earlierVisit();
    const previous = createInterviewSnapshot(first, today);
    const edit = flowReducer(first, { type: "EDIT", questionId: "stay_days" });
    const changed = flowReducer(edit, {
      type: "REVISE_STAY",
      value: "45",
      previous,
      today,
    });
    expect(changed.history[changed.history.length - 1]).toEqual({
      kind: "question",
      questionId: "review_gate",
    });
    expect(changed.facts).toEqual({
      ...first.facts,
      stay_days: "45",
      review_gate: undefined,
    });
    expect(changed.facts).not.toHaveProperty("review_gate");
    expect(previous.facts.stay_days).toBe("21");
    const confirmed = flowReducer(changed, {
      type: "ANSWER",
      questionId: "review_gate",
      value: "none",
      today,
    });
    expect(confirmed.history[confirmed.history.length - 1]?.kind).toBe(
      "confirmation",
    );
    const undo = flowReducer(
      { ...confirmed, language: "id" },
      { type: "UNDO_REVISION", previous, today },
    );
    expect(undo.language).toBe("id");
    expect(undo.attempt).toBe(3);
    expect(undo.facts).toEqual(first.facts);
    expect(undo.history[undo.history.length - 1]?.kind).toBe("confirmation");
  });
  it("cannot revive a different attempt or skip another question", () => {
    const first = earlierVisit();
    const previous = createInterviewSnapshot(first, today);
    const again = flowReducer(first, { type: "RESTART" });
    expect(flowReducer(again, { type: "UNDO_REVISION", previous, today })).toBe(
      again,
    );
    const edit = flowReducer(first, { type: "EDIT", questionId: "category" });
    expect(
      flowReducer(edit, { type: "REVISE_STAY", value: "45", previous, today }),
    ).toBe(edit);
  });
  it.each(["unsure", "TAMPERED"])("never silently carries %s", (entry) => {
    const first = earlierVisit();
    const snapshot = createInterviewSnapshot(first, today);
    const previous = {
      ...snapshot,
      facts: { ...snapshot.facts, entry_pattern: entry },
    };
    const edit = flowReducer(first, { type: "EDIT", questionId: "stay_days" });
    const updated = flowReducer(edit, {
      type: "REVISE_STAY",
      value: "45",
      previous,
      today,
    });
    expect(updated.history[updated.history.length - 1]).toEqual({
      kind: "question",
      questionId: "entry_pattern",
    });
    expect(updated.facts.entry_pattern).toBeUndefined();
  });
});
