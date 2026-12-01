/**
 * What the accounting screens tell the accountant, in plain English: the line before a click,
 * and the sentence after a refusal. No id, table name or env name ever reaches a reader.
 */

export const IGNORE_NOTE =
  "Only for money that is not a client's payment (a refund, a move between our accounts). A client's payment left here keeps the case waiting. You can put it back from Done today \u203A Linked and ignored.";

export const LINK_NOTE =
  "Links this transfer to the payment already recorded on the invoice. If the invoice is then fully paid, the case starts. You can reopen it later.";

export const CONFIRM_EMAIL_NOTE =
  "The client and the team get a 'payment received' email.";

export const NO_EMAIL_NOTE = "No email will be sent.";

export const CASH_EMAIL_NOTE = "The client gets a 'payment received' email.";

export const HISTORICAL_LABEL = "Record without emails (old payments)";

export const GENERIC_ERROR =
  "Something went wrong. Reload the page and try again; if it happens again, tell Zero.";

const ASK_ZERO = "Ask Zero.";

const BY_CODE: Record<string, string> = {
  not_confirmed:
    "This payment is not confirmed, so there is nothing to undo. Reload the page to see where it stands.",
  nothing_to_undo:
    "There is nothing to undo here. Reload the page to see where it stands.",
  newer_entry_first:
    "A newer change was recorded on this case after this payment. Undo the newer change first, then this one.",
  link_reopened_since: `A linked transfer on this case was reopened after this payment, so it can no longer be undone here. ${ASK_ZERO}`,
  case_moved_on: `The case has moved on since this payment started it, so it can no longer be undone here. ${ASK_ZERO}`,
  undo_not_recordable: `This payment was confirmed before undo was available, so it can't be undone here. ${ASK_ZERO}`,
  not_unmatched:
    "This transfer was already handled. Reload the page to see where it is now.",
};

// Today's detail texts, for a backend that does not send a code yet. First match wins.
const BY_TEXT: Array<[RegExp, string]> = [
  [/had a link reopened after this confirmation/i, BY_CODE.link_reopened_since],
  [/has moved on since this confirmation/i, BY_CODE.case_moved_on],
  [/before its undo could be recorded/i, BY_CODE.undo_not_recordable],
  [/has changed since this confirmation/i, BY_CODE.newer_entry_first],
  [
    /confirmed before today|justified before today/i,
    `This was done on an earlier day, so it can't be undone here. ${ASK_ZERO}`,
  ],
  [/has no confirmation to undo/i, BY_CODE.nothing_to_undo],
  [
    /no justification to undo|batch has nothing to undo/i,
    BY_CODE.nothing_to_undo,
  ],
  [/is not confirmed/i, BY_CODE.not_confirmed],
  [/is not unmatched/i, BY_CODE.not_unmatched],
  [
    /has confirmations: undo its confirmations first/i,
    "Payments were confirmed on this transfer. Undo those first (Done today), then reopen it.",
  ],
  [
    /would exceed the amount of invoice/i,
    "This transfer is more than the invoice, above the allowance. Pick another invoice or leave it for now.",
  ],
  [
    /reason must be/i,
    "Write a reason of 3 to 200 characters, using letters and numbers.",
  ],
  [
    /Cash is already recorded/i,
    "Cash was already recorded on this invoice, so this payment is more than what is left. Check the invoice first.",
  ],
  [
    /already justified/i,
    "This debit is already justified. Reload the page; to change it, undo it first.",
  ],
  [
    /category other needs a note/i,
    'Write a note: the category "Other" needs one.',
  ],
  [
    /cash withdrawal needs a recipient/i,
    "A cash withdrawal needs a recipient, a note and at least one line.",
  ],
  [/every line needs a note/i, "Every line needs a note."],
  [
    /every line amount must be above zero/i,
    "Every line needs an amount above zero.",
  ],
  [
    /lines must sum to the withdrawal/i,
    "The lines do not add up to the withdrawal. Check the amounts so they match the total.",
  ],
  [
    /a transfer fee follows its transfer/i,
    "A transfer fee is justified together with its transfer. Justify the transfer instead.",
  ],
  [
    /case id does not exist/i,
    "One of the cases chosen no longer exists. Choose the case again.",
  ],
  [
    /Accounting access denied/i,
    `You do not have access to accounting. ${ASK_ZERO}`,
  ],
  [
    /Authentication required/i,
    "Your session ended. Sign in again, then retry.",
  ],
  [
    /Request timeout/i,
    "The server took too long to answer. Reload the page to see whether it went through before you try again.",
  ],
];

// Texts the cash receipt already writes in plain words with the next step: shown as they are.
const AS_WRITTEN =
  /^(Select an issuing company\.|Enter a positive amount and a receipt date no later than today\.|This receipt reference was already used for a different payment\.|There is no outstanding invoice for this company\. Refresh the invoice list\.|The invoice balance requires review before recording whole rupiah\.|The amount exceeds the current invoice balance\. Refresh the invoice list\.)$/;

/** The sentence for a failed accounting call: by its code, else by today's text, else generic. */
export function accountingMessage(err: unknown): string {
  const code = (err as { code?: unknown } | null)?.code;
  if (typeof code === "string" && BY_CODE[code]) return BY_CODE[code];
  const text = err instanceof Error ? err.message : "";
  if (AS_WRITTEN.test(text)) return text;
  for (const [pattern, sentence] of BY_TEXT) {
    if (pattern.test(text)) return sentence;
  }
  return GENERIC_ERROR;
}
