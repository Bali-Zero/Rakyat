import { describe, expect, it } from "vitest";
import {
  accountingMessage,
  GENERIC_ERROR,
} from "../_components/accountingMessages";
import inventory from "./serverTexts.fixture.json";

// Every message template raised by the accounting router, services and parsers
// (ids and amounts replaced by 7), extracted from the backend sources. No client data.
const TEXTS = inventory as string[];

const INTERNAL =
  /\d|_|\/|reconciliation_log|bank_transactions|weekly_cashout|SHEET|_ENV|bank transaction|practice \w|invoice \d/;

describe("the accounting server texts", () => {
  it("covers every text the backend sources can send (parity is proved in serverTexts.parity.test.ts)", () => {
    expect(TEXTS.length).toBeGreaterThanOrEqual(151);
  });

  it.each(TEXTS)("%s has a mapped plain sentence", (text) => {
    const sentence = accountingMessage(new Error(text));
    expect(sentence).not.toBe(GENERIC_ERROR);
    expect(sentence).not.toMatch(INTERNAL);
  });
});

describe("an unknown text is always the generic sentence", () => {
  it.each([
    "<html><body>Service unavailable",
    "relation invoices does not exist",
    "missing TZ environment setting",
    "Traceback (most recent call last):\n  File app, in handler\n    raise Boom\nBoom: nope",
    "Failed to fetch",
    "bank transaction 7 exploded",
    "relation reconciliation_log is missing",
    "see /var/log/app for details",
    "the file is locked by someone else",
    "",
  ])("%j", (text) => {
    expect(accountingMessage(new Error(text))).toBe(GENERIC_ERROR);
  });

  it.each([null, undefined, "string", {}, 5])("a non-error %j", (err) => {
    expect(accountingMessage(err)).toBe(GENERIC_ERROR);
  });
});

describe("the codes of the backend", () => {
  it.each([
    "invoice_changed",
    "started_case",
    "started_case_moved_on",
    "undo_not_recordable",
    "nothing_to_undo",
    "newer_entry_first",
    "link_reopened_since",
    "not_confirmed",
    "not_found",
    "practice_not_found",
    "not_undoable_here",
    "nested_transaction",
    "bad_request",
    "not_unmatched",
    "case_moved_on",
  ])("%s is mapped, whatever the text", (code) => {
    const sentence = accountingMessage(
      Object.assign(new Error("raw text 7"), { code }),
    );
    expect(sentence).not.toBe(GENERIC_ERROR);
    expect(sentence).not.toMatch(INTERNAL);
  });

  it("started_case says what to do", () => {
    expect(
      accountingMessage(
        Object.assign(new Error("x"), { code: "started_case" }),
      ),
    ).toBe(
      "This payment started the case and the team is working on it, so it can't be undone here. Ask Zero.",
    );
  });
});
