import { describe, expect, it } from "vitest";
import {
  accountingMessage,
  GENERIC_ERROR,
  safePassThrough,
} from "../_components/accountingMessages";
import inventory from "./serverTexts.fixture.json";

// Every message template raised by the accounting router, services and parsers
// (ids and amounts replaced by 7), extracted from the backend sources with
// the same scan the review used. No client data.
const TEXTS = inventory as string[];

const LEAKS =
  /\d|_|\/|\b[A-Z]{3,}\b|reconciliation_log|bank_transactions|weekly_cashout|practices|invoices|SHEET|_ENV|bank transaction|practice \w/;

describe("the accounting server texts", () => {
  it("the inventory is not empty", () => {
    expect(TEXTS.length).toBeGreaterThan(100);
  });

  it.each(TEXTS)("%s", (text) => {
    const sentence = accountingMessage(new Error(text));
    // never a digit, id, env name or table name
    expect(sentence).not.toMatch(
      /\d|_|reconciliation_log|bank_transactions|weekly_cashout/,
    );
    expect(sentence).not.toMatch(/bank transaction|practice \w|invoice \d/i);
    // a text that carries nothing internal never ends up generic
    if (!LEAKS.test(text)) expect(sentence).not.toBe(GENERIC_ERROR);
  });
});

describe("the safe pass-through", () => {
  it("shows an unknown plain sentence with its capital and the follow-up", () => {
    expect(
      accountingMessage(new Error("the file is locked by someone else")),
    ).toBe(
      "The file is locked by someone else. If it happens again, tell Zero.",
    );
    expect(safePassThrough("Already done.")).toBe(
      "Already done. If it happens again, tell Zero.",
    );
  });

  it.each([
    "bank transaction 7 exploded",
    "relation reconciliation_log is missing",
    "see /var/log/app for details",
    "SQLSTATE failure in the driver",
    "x".repeat(200),
    "???",
    "",
  ])("anything that could carry internals is generic: %j", (text) => {
    expect(accountingMessage(new Error(text))).toBe(GENERIC_ERROR);
  });
});
