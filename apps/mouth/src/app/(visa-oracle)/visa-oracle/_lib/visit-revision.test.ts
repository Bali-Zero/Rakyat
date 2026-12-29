import { describe, expect, it } from "vitest";
import {
  initialFlowState,
  flowReducer,
  createInterviewSnapshot,
  restoreInterviewSnapshot,
} from "./flow";

const today = new Date("2026-12-29T04:00:00Z");
function earlierVisit(birth = "1990-01-01") {
  let s = flowReducer(initialFlowState("en", 3), { type: "ADVANCE" });
  for (const [questionId, value] of [
    ["in_indonesia", "no"],
    ["holds_stay_permit", "no"],
    ["nationalities", "IT"],
    ["birth_date", birth],
    ...(birth === "2008-12-30" ? [["guardian_consent", "yes"]] : []),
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
  return flowReducer(s, { type: "ADVANCE", today });
}

describe("Atlas revisions", () => {
  it.each(["yes", "unsure"])(
    "revalidates only the live supplement (%s) before undo",
    (value) => {
      const first = earlierVisit();
      const asked = flowReducer(first, {
        type: "ASK_FOLLOW_UP",
        questionId: "family_sponsor_confirmed",
      });
      const answer = flowReducer(asked, {
        type: "ANSWER",
        questionId: "family_sponsor_confirmed",
        value,
        today,
      });
      const live = flowReducer(answer, { type: "ADVANCE", today });
      expect(live.confirmedAt).toBe(today.getTime());
      const edit = flowReducer(live, { type: "EDIT", questionId: "stay_days" });
      const undo = (previous: typeof live, capturedAt = today.getTime()) =>
        flowReducer(
          { ...edit, language: "id" },
          { type: "UNDO_REVISION", previous, capturedAt, today },
        );
      const valid = undo(live);
      expect(valid.facts).toEqual(live.facts);
      expect(valid.language).toBe("id");
      expect(valid.confirmedAt).toBeUndefined();
      expect(valid.history).toEqual(answer.history);
      expect(undo({ ...live, confirmedAt: undefined }).facts).toEqual(
        first.facts,
      );
      expect(
        undo({
          ...live,
          facts: { ...live.facts, family_sponsor_confirmed: "forged" },
        }).facts,
      ).toEqual(first.facts);
      expect(undo(live, Number.NaN).facts).toEqual(edit.facts);
      const cold = restoreInterviewSnapshot(
        createInterviewSnapshot(live, today),
        "en",
        today,
      );
      expect(cold?.facts).toEqual(first.facts);
    },
  );
  it("stops at a new Bali date frontier on undo", () => {
    const now = new Date("2026-12-29T15:59:59Z");
    const previous = earlierVisit("2008-12-30");
    const edit = flowReducer(previous, {
      type: "EDIT",
      questionId: "stay_days",
    });
    const reopened = flowReducer(edit, {
      type: "UNDO_REVISION",
      previous,
      capturedAt: now.getTime(),
      today: new Date("2026-12-29T16:00:00Z"),
    });
    expect(reopened.history[reopened.history.length - 1]).toEqual({
      kind: "question",
      questionId: "category",
    });
    expect(reopened.facts.guardian_consent).toBeUndefined();
    expect(reopened.facts.stay_days).toBeUndefined();
    expect(reopened.confirmedAt).toBeUndefined();
  });

  it("refuses to rewrite the capture time if the clock rolls back", () => {
    const first = earlierVisit();
    const edit = flowReducer(first, { type: "EDIT", questionId: "stay_days" });
    const undo = flowReducer(edit, {
      type: "UNDO_REVISION",
      previous: first,
      capturedAt: today.getTime(),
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
      {
        type: "UNDO_REVISION",
        previous: first,
        capturedAt: today.getTime(),
        today,
      },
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
    expect(
      flowReducer(again, {
        type: "UNDO_REVISION",
        previous: first,
        capturedAt: today.getTime(),
        today,
      }),
    ).toBe(again);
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
