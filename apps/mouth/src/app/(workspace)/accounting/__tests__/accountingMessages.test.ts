import { describe, expect, it } from "vitest";
import {
  accountingMessage,
  CASH_EMAIL_NOTE,
  CONFIRM_EMAIL_NOTE,
  GENERIC_ERROR,
  IGNORE_NOTE,
  INVOICE_CHANGED_NOTICE,
  isInvoiceChanged,
  LINK_NOTE,
  NO_EMAIL_NOTE,
  PART_PAYMENT_EMAIL_NOTE,
  setAsideNote,
  TRANSFER_REOPENED,
  UNDO_FAILED,
} from "../_components/accountingMessages";

// Real texts of the accounting routers and services (placeholders for ids and amounts).
const KNOWN_SERVER_TEXTS = [
  "bank transaction 7 not found",
  "bank transaction 7 is not a credit",
  "bank transaction 7 is not unmatched",
  "bank transaction 7 has only 100 left to apply, not 200",
  "bank transaction 7 reached an account no issuing company owns",
  "invoice 3 was issued by another company than the owner of the account bank transaction 7 reached",
  "practice 9 not found",
  "invoice 3 not found",
  "invoice 3 does not belong to practice 9",
  "invoice 3 has no usable amount",
  "practice 9 has no invoice for bank transaction 7 to settle",
  "practice 9 has no recorded payment",
  "new_status must be one of ('paid',), got 'x'",
  "Cash is already recorded. This payment exceeds the remaining balance.",
  "The invoice is already paid: this payment would exceed its amount.",
  "bank transaction 7 would exceed the amount of invoice 3",
  "bank transaction 7 is not manual or ignored",
  "bank transaction 7 has confirmations: undo its confirmations first",
  "bank transaction 7 is not confirmed",
  "bank transaction 7 has no confirmation to undo",
  "bank transaction 7 was confirmed before today: it cannot be undone",
  "bank transaction 7 was confirmed before its undo could be recorded: it cannot be undone",
  "practice 9 has changed since this confirmation: undo the newer one first",
  "practice 9 had a link reopened after this confirmation: it cannot be undone",
  "practice 9 has moved on since this confirmation started it",
  "reason must be 3 to 200 printable characters",
  "only incoming (credit) transactions are matched",
  "reconciliation action could not be completed",
  "Accounting access denied",
  "category must be one of: pnbp_case, other",
  "lines are only for a cash withdrawal",
  "category other needs a note",
  "a cash withdrawal needs a recipient, a note and at least one line",
  "a line category must be one of: a, b",
  "every line needs a note",
  "every line amount must be above zero",
  "no such debit",
  "a cash withdrawal is justified as a cash withdrawal: recipient, note and lines",
  "a transfer fee follows its transfer: justify the transfer",
  "this debit is already justified: undo it first",
  "the lines must sum to the withdrawal: 5 IDR missing",
  "a case id does not exist",
  "this debit has no justification to undo",
  "justified before today: it cannot be undone",
  "no debit to justify",
  "a debit is listed twice",
  "at most 500 debits in one go",
  "only PNBP debits are justified in one go",
  "a PNBP debit without an e-billing code is justified by hand",
  "a tax or customs billing code is not a PNBP: it is justified by hand",
  "an e-billing code on more than one debit is justified by hand",
  "a debit is already justified: reload the list",
  "this batch has nothing to undo",
  "state must be one of ('all',)",
  "company_key must identify one bank account",
  "Select an issuing company.",
  "Enter a positive amount and a receipt date no later than today.",
  "This receipt reference was already used for a different payment.",
  "There is no outstanding invoice for this company. Refresh the invoice list.",
  "The invoice balance requires review before recording whole rupiah.",
  "The amount exceeds the current invoice balance. Refresh the invoice list.",
  "only .pdf cashout worksheets are accepted",
  "only .csv or .pdf bank statements are accepted",
  "empty file",
  "file too large (max 2 MB)",
  "no cashout rows found in the PDF (parsed 0 client rows)",
  "cannot date the rows (is this really a cashout worksheet PDF?)",
  "bank statement could not be stored",
  "statement already stored; nothing was imported",
  "statement disagrees with rows already stored (3 new row(s) fall inside the settled period of a stored statement)",
  "statement has no transactions",
  "statement does not start from its printed opening balance",
  "file line 4: row has 3 cells, needs at least 5",
  "file is not a readable PDF",
  "file is not valid UTF-8 text",
  "Permata transaction history does not agree with its printed totals or closing balance",
  "no 'Post Date' header row found: not a CIMB statement export",
  "unknown bank_code 'x'; known: ['cimb_niaga']",
  "SHEET_ID_ENV is not configured. Zero must create the Google Sheet, share it with the service-account email as Editor, and set SHEET_ID_ENV.",
  "Google Sheets write failed. Verify the sheet is shared with the service account and the tab Cashout exists (override with TAB_ENV). (boom)",
];

const withCode = (code: string, message = "raw backend text 42") =>
  Object.assign(new Error(message), { code });

describe("accountingMessage", () => {
  it("says in plain words that a tax or customs payment is not swept with the PNBP", () => {
    expect(
      accountingMessage(
        new Error("a tax or customs billing code is not a PNBP: it is justified by hand"),
      ),
    ).toBe(
      "A tax or customs payment is not a PNBP, so it can't be justified together. Justify it by hand instead.",
    );
  });

  it.each([
    withCode("invoice_changed"),
    new Error("The invoice balance changed since you opened the list."),
  ])("explains the changed invoice and how to review it again", (err) => {
    expect(accountingMessage(err)).toBe(
      "Another payment or a correction changed this invoice after you opened the list. Reload the page to see the current balance and decide again.",
    );
  });

  it("tells the refusal of a changed invoice by its code or by today's text, and nothing else", () => {
    expect(isInvoiceChanged(withCode("invoice_changed"))).toBe(true);
    expect(
      isInvoiceChanged(
        new Error("The invoice balance changed since you opened the list."),
      ),
    ).toBe(true);
    expect(isInvoiceChanged(withCode("not_unmatched"))).toBe(false);
    expect(
      isInvoiceChanged(new Error("bank transaction 7 is not unmatched")),
    ).toBe(false);
    expect(isInvoiceChanged(null)).toBe(false);
    expect(isInvoiceChanged("invoice_changed")).toBe(false);
    // another code decides before the text, as it does for the sentence
    expect(
      isInvoiceChanged(
        withCode(
          "not_unmatched",
          "The invoice balance changed since you opened the list.",
        ),
      ),
    ).toBe(false);
  });

  it("the notice kept while the invoices are read again asks for no reload and promises no fresh list", () => {
    expect(INVOICE_CHANGED_NOTICE).toBe(
      "Another payment or a correction changed this invoice after you opened it, so nothing was recorded. Look at the invoices again and decide.",
    );
    expect(INVOICE_CHANGED_NOTICE).not.toMatch(/reload|up to date|refreshed|current/i);
  });

  it.each([
    "constructor",
    "toString",
    "__proto__",
    "hasOwnProperty",
    "valueOf",
  ])(
    "an inherited property name as a code (%s) is the generic sentence",
    (code) => {
      expect(accountingMessage(withCode(code))).toBe(GENERIC_ERROR);
    },
  );

  it("uses the caller's fallback only for an unknown error", () => {
    expect(accountingMessage(new Error("???"), "Mine.")).toBe("Mine.");
    expect(
      accountingMessage(new Error("Google Sheets write failed"), "Mine."),
    ).not.toBe("Mine.");
  });

  it.each(KNOWN_SERVER_TEXTS)(
    "the known server text %j has a plain sentence",
    (text) => {
      const sentence = accountingMessage(new Error(text));
      expect(sentence).not.toBe(GENERIC_ERROR);
      expect(sentence).not.toMatch(/\d/);
      expect(sentence).not.toMatch(
        /bank transaction|practice \w|invoice \d|_ID|_TAB|_ENV|reconciliation_log|bank_code/i,
      );
    },
  );

  it.each([
    ["not_confirmed", "is not confirmed"],
    ["nothing_to_undo", "nothing to undo"],
    ["newer_entry_first", "Undo the newer change first"],
    ["link_reopened_since", "reopened after this payment"],
    ["case_moved_on", "has moved on"],
    ["undo_not_recordable", "before undo was available"],
    ["not_unmatched", "already handled"],
    ["link_asks_emails", "Reload the page to say whether to send"],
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

  it("a reordered-statement refusal is not told as already uploaded", () => {
    const sentence = accountingMessage(
      new Error(
        "this statement lists a day's transactions in a different order than the statement already stored; nothing was imported",
      ),
    );
    expect(sentence).toBe(
      "This statement lists a day in a different order than the one already uploaded, so nothing was imported. Upload the bank's original PDF for the whole period, or ask Zero.",
    );
    expect(accountingMessage(new Error("statement already stored"))).toBe(
      "This statement was already stored, so nothing was imported.",
    );
  });

  it("a 401 is a session sentence before any text pattern", () => {
    const err = Object.assign(new Error("Could not validate credentials"), {
      statusCode: 401,
    });
    expect(accountingMessage(err)).toBe("Your session expired. Sign in again.");
    expect(
      accountingMessage(new Error("Could not validate credentials")),
    ).toContain("Google Sheets");
    const other = Object.assign(new Error("Could not validate credentials"), {
      statusCode: 403,
    });
    expect(accountingMessage(other)).not.toContain("session expired");
  });

  it("an unset bank format is said so; an invoice without an amount keeps its own sentence", () => {
    expect(
      accountingMessage(new Error("BankConfig has no usable amount mode")),
    ).toBe("This bank statement format isn't set up yet. Ask Zero.");
    expect(accountingMessage(new Error("invoice 3 has no usable amount"))).toBe(
      "That invoice has no usable amount. Ask Zero.",
    );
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

describe("email lines promise only what the listener sends", () => {
  it("never promises the client an email without an address on file", () => {
    for (const note of [CONFIRM_EMAIL_NOTE, CASH_EMAIL_NOTE]) {
      expect(note).toMatch(
        /client if they have an email address on file and the case is not hidden from them/,
      );
      expect(note).not.toMatch(/The client and the team get/);
    }
    expect(PART_PAYMENT_EMAIL_NOTE).not.toMatch(/the client gets/i);
  });

  it("states the cash email as a rule on completing the invoice, not as a promise", () => {
    expect(CASH_EMAIL_NOTE).toMatch(/^If this cash completes the invoice/);
    expect(CASH_EMAIL_NOTE).toMatch(/A part payment sends no email\.$/);
  });

  it("keeps the old-payment No note to the email fact", () => {
    expect(NO_EMAIL_NOTE).toBe("No email will be sent.");
    expect(PART_PAYMENT_EMAIL_NOTE).toMatch(/^No email yet/);
  });
});

describe("the way back is named as the page names it", () => {
  const HAS_CONFIRMATIONS = "bank transaction 7 has confirmations: undo its confirmations first";

  it("an ignore and a link are undone from Linked and ignored", () => {
    expect(IGNORE_NOTE).toMatch(/You can undo it from Done today\.$/);
    expect(LINK_NOTE).toContain("You can undo the link from Done today;");
  });

  it("the link note does not promise that its Undo takes back a case that started", () => {
    expect(LINK_NOTE).toMatch(/a case that has started stays started\.$/);
  });

  it("a set-aside transfer is undone from the agent's tab, named by its label", () => {
    const note = setAsideNote("Example Desk");
    expect(note).toMatch(/You can undo it from the Example Desk tab\.$/);
    expect(note).not.toContain("Linked and ignored");
  });

  it("a transfer with confirmations says to undo those first, then try again", () => {
    expect(accountingMessage(new Error(HAS_CONFIRMATIONS))).toBe(
      "Payments were confirmed on this transfer. Undo those first, then try again. They are in Done today: today's under Today, an earlier day's under its day.",
    );
  });

  it("an earlier day's confirmation is sent to Done today, under its day", () => {
    const sentence = accountingMessage(new Error(HAS_CONFIRMATIONS));
    expect(sentence).toContain("an earlier day's under its day");
    expect(sentence).not.toContain("can't be undone here");
    expect(sentence).not.toContain("Ask Zero");
  });

  // Every refusal the service's undo_confirmation can give, by code (reconcile_service.py):
  // each reads as its own plain sentence, never the generic one, and shows no id or code.
  it.each([
    "not_found",
    "not_confirmed",
    "nothing_to_undo",
    "newer_entry_first",
    "link_reopened_since",
    "started_case",
    "started_case_moved_on",
    "undo_not_recordable",
    "not_undoable_here",
    "practice_not_found",
    "bad_request",
    "nested_transaction",
  ])("the undo refusal %s has its own plain sentence", (code) => {
    const sentence = accountingMessage(Object.assign(new Error("x"), { code }));
    expect(sentence).not.toBe(GENERIC_ERROR);
    expect(sentence).not.toContain(code);
    expect(sentence).not.toMatch(/\d{3,}/);
  });

  it("no sentence asks for a control the page no longer has", () => {
    const sentences = [
      IGNORE_NOTE,
      LINK_NOTE,
      setAsideNote("Example Desk"),
      TRANSFER_REOPENED,
      UNDO_FAILED,
      accountingMessage(new Error(HAS_CONFIRMATIONS)),
    ];
    for (const sentence of sentences) expect(sentence).not.toMatch(/put (it )?back|reopen (it|later)/i);
  });
});

describe("set aside refusals", () => {
  const sentence =
    "This transfer can't be set aside: only an incoming transfer that is still open or ignored can.";

  it("maps the code not_set_asideable", () => {
    expect(
      accountingMessage(Object.assign(new Error("raw 7"), { code: "not_set_asideable" })),
    ).toBe(sentence);
  });

  it("maps the backend text of a transfer that is neither open nor ignored, before the ignore sentence", () => {
    expect(
      accountingMessage(new Error("bank transaction 7 is not unmatched or ignored")),
    ).toBe(sentence);
    expect(accountingMessage(new Error("bank transaction 7 is not unmatched"))).not.toBe(sentence);
  });
});
