import { describe, expect, it } from "vitest";
import {
  accountingMessage,
  GENERIC_ERROR,
} from "../_components/accountingMessages";

const withCode = (code: string, message = "raw backend text 42") =>
  Object.assign(new Error(message), { code });

describe("accountingMessage", () => {
  it.each([
    ["not_confirmed", "is not confirmed"],
    ["nothing_to_undo", "nothing to undo"],
    ["newer_entry_first", "Undo the newer change first"],
    ["link_reopened_since", "reopened after this payment"],
    ["case_moved_on", "has moved on"],
    ["undo_not_recordable", "before undo was available"],
    ["not_unmatched", "already handled"],
  ])("maps the code %s to a sentence with the next step", (code, part) => {
    const text = accountingMessage(withCode(code));
    expect(text).toContain(part);
    expect(text).not.toContain("raw backend text");
  });

  it("prefers the code over the legacy text", () => {
    expect(
      accountingMessage(
        withCode("nothing_to_undo", "bank transaction 7 is not confirmed"),
      ),
    ).toContain("nothing to undo");
  });

  it.each([
    "bank transaction 7 is not confirmed",
    "bank transaction 7 has no confirmation to undo",
    "bank transaction 7 was confirmed before today: it cannot be undone",
    "bank transaction 7 was confirmed before its undo could be recorded: it cannot be undone",
    "practice 9 has changed since this confirmation: undo the newer one first",
    "practice 9 had a link reopened after this confirmation: it cannot be undone",
    "practice 9 has moved on since this confirmation started it",
    "bank transaction 7 is not unmatched",
    "bank transaction 7 would exceed the amount of invoice 3",
    "justified before today: it cannot be undone",
    "this debit is already justified: undo it first",
  ])("maps today's text %j without an id", (text) => {
    const sentence = accountingMessage(new Error(text));
    expect(sentence).not.toBe(GENERIC_ERROR);
    expect(sentence).not.toMatch(/\d/);
    expect(sentence).not.toMatch(/bank transaction|practice|invoice \d/i);
  });

  it("keeps the cash receipt sentences that are already plain", () => {
    const text = "Select an issuing company.";
    expect(accountingMessage(new Error(text))).toBe(text);
  });

  it.each([
    new Error("boom: relation reconciliation_log"),
    "string",
    null,
    undefined,
    {},
  ])("an unknown error is the generic sentence: %j", (err) => {
    expect(accountingMessage(err)).toBe(
      "Something went wrong. Reload the page and try again; if it happens again, tell Zero.",
    );
  });
});
