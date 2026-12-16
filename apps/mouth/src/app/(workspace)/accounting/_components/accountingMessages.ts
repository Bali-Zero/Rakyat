/**
 * What the accounting screens tell the accountant, in plain English: the line before a click,
 * and the sentence after a refusal. No id, table name or env name ever reaches a reader.
 */

export const IGNORE_NOTE =
  "Moves no money and marks no invoice. It leaves your to-do list with this label. You can undo it from Done today.";

/** A set-aside transfer is listed in the agent's own tab and nowhere else: the tab is named by its label. */
export const setAsideNote = (label: string) =>
  `For a transfer that belongs to the agent's clients. It leaves your daily work and moves no money. You can undo it from the ${label} tab.`;

/** Proofs: attaching is evidence only. The words never say "link", which writes cash-out on this page. */
export const PROOF_ATTACH_NOTE =
  "This attaches the proof as evidence. It moves no money and marks nothing paid. You can undo it.";
export const PROOF_DONE =
  "Attached. Nothing was marked paid. Undo is under Attached.";
export const PROOF_BACK =
  "Taken back. The proof is under Proofs to attach again.";
export const PROOF_CHANGED =
  "This proof was just changed by someone else. The page has refreshed it.";
export const PROOF_NOT_FOUND =
  "That item could not be found. Reload the page and try again.";
export const PROOF_NOT_RECEIVED = "Only money received can be chosen here.";

/** The bank transfer search: what was not read, and which bank movements are in Kita. */
export const PROOF_NOT_READ =
  "The amount on this proof was not read. Read it on the proof. You can type it in rupiah to search the bank statements in Kita; for a transfer in another currency search without an amount; a cash receipt is attached to the invoice.";
export const PROOF_NO_FILE =
  "The file of this proof is not in Kita yet, so its amount cannot be shown.";
export const PROOF_EMPTY_AMOUNT =
  "Nothing of this amount in the bank statements in Kita for these days.";
export const PROOF_EMPTY_DAYS =
  "Nothing in the bank statements in Kita for these days.";
export const PROOF_SPAN_LEAD = "Bank movements in Kita, first and last day: ";
export const PROOF_SPAN_UNKNOWN = "Some statements may not be in Kita.";
export const PROOF_FIRST_50 =
  "Only the latest 50 are shown; there may be more in these days. Searching an amount narrows the list.";
export const PROOF_FIRST_50_OF_AMOUNT =
  "Only the latest 50 of this amount are shown; there may be more in these days.";
export const PROOF_CENTS = "Type the amount in whole rupiah.";

/** The sentence for a refused attach or undo, by what the server answered (409, 404, 422), else the generic one. */
export function proofMessage(err: unknown): string {
  const status = err as { statusCode?: unknown; status?: unknown } | null;
  const code = status?.statusCode ?? status?.status;
  if (code === 409) return PROOF_CHANGED;
  if (code === 404) return PROOF_NOT_FOUND;
  if (code === 422) return PROOF_NOT_RECEIVED;
  return accountingMessage(err);
}

export const LINK_NOTE =
  "Links this transfer to the payment already recorded on the invoice. If the invoice is then fully paid, the case starts. You can undo the link from Done today; a case that has started stays started.";

/**
 * A link that asks the 'payment received' question (it would start a case waiting for this
 * payment, and nobody was told of the payment yet), for each answer: Yes starts the case and sends
 * the emails; No, an old payment, leaves the case waiting, as a confirmation without emails does.
 */
export const LINK_STARTS_NOTE =
  "Links this transfer to the payment already recorded on the invoice. The invoice is then fully paid, so the case waiting for it starts. You can undo the link from Done today; the case stays started.";
export const LINK_WAITS_NOTE =
  "Links this transfer to the payment already recorded on the invoice. The case keeps waiting. Choose Yes to start it and send emails now. Accounting can start it later from its page without emailing anyone. You can undo the link from Done today.";

/** After an Undo: a linked, ignored or set-aside transfer taken back to the inbox says TRANSFER_REOPENED; any refused Undo, a confirmation's included, is titled UNDO_FAILED. */
export const TRANSFER_REOPENED = "Transfer reopened";
export const UNDO_FAILED = "Undo failed";

export const CONFIRM_EMAIL_NOTE =
  "The team gets a 'payment received' email, and so does the client if they have an email address on file and the case is not hidden from them.";

export const NO_EMAIL_NOTE = "No email will be sent.";

/**
 * What a confirmation paid in full does to a case waiting for the payment, said for both answers
 * to the 'payment received' question, which every paid-in-full confirmation asks (a recent
 * payment starts on Yes, an old one on No): Yes starts the case; No, a payment confirmed without
 * emails (the request carries `historical`), moves no case (reconcile_service `starts`). The CRM refuses on_process by hand (practice_state_machine
 * `require_editable_status`), so Yes, the way to start it with this click, is said before it;
 * the case keeps waiting. Accounting can then start a fully settled case on the case page
 * without changing any receipt or sending any email. Ordinary edits remain locked.
 */
export const CASE_STARTS_NOTE = "A case waiting for this payment starts.";
export const CASE_STAYS_NOTE =
  "The case keeps waiting. Choose Yes to start it and send emails now. Accounting can start a fully settled case later from its page without emailing anyone.";

export const oldPaymentEmailQuestion = (day: string) =>
  `This payment arrived on ${day}. Send the 'payment received' emails?`;

export const SEND_OLD_PAYMENT_EMAILS = "Yes, send them";
export const SKIP_OLD_PAYMENT_EMAILS = "No, it is an old payment";

/** The same question without the day, as a recent payment (not yet 8 days old) asks it: it starts on Yes. */
export const PAYMENT_EMAIL_QUESTION = "Send the 'payment received' emails?";
export const SKIP_PAYMENT_EMAILS = "No, do not send them";

export const CASH_EMAIL_NOTE =
  "If this cash completes the invoice, the team gets a 'payment received' email, and so does the client if they have an email address on file and the case is not hidden from them. A part payment sends no email.";

export const PART_PAYMENT_EMAIL_NOTE =
  "No email yet: the 'payment received' email goes out when the invoice is paid in full.";

export const GENERIC_ERROR =
  "Something went wrong. Reload the page and try again; if it happens again, tell Zero.";

const ASK_ZERO = "Ask Zero.";

/** Today's text of the refusal of a confirmation whose invoice changed (its code: invoice_changed). */
const INVOICE_CHANGED_TEXT =
  /^the invoice balance changed since you opened the list\.$/i;

/**
 * The notice the page keeps on a transfer whose confirmation was refused because the invoice
 * changed, once it has asked for the invoices again. It promises nothing about that reading:
 * if it fails, the panel says so next to it.
 */
export const INVOICE_CHANGED_NOTICE =
  "Another payment or a correction changed this invoice after you opened it, so nothing was recorded. Look at the invoices again and decide.";

const BY_CODE: Record<string, string> = {
  start_changed:
    "The case or its payment changed. Reload the page and check the case before starting it.",
  // Where nothing reads the invoices again (no page around the panel), only a reload does.
  invoice_changed:
    "Another payment or a correction changed this invoice after you opened the list. Reload the page to see the current balance and decide again.",
  not_confirmed:
    "This payment is not confirmed, so there is nothing to undo. Reload the page to see where it stands.",
  nothing_to_undo:
    "There is nothing to undo here. Reload the page to see where it stands.",
  newer_entry_first:
    "A newer change was recorded on this case after this payment. Undo the newer change first, then this one.",
  link_reopened_since: `A linked transfer on this case was reopened after this payment, so it can no longer be undone here. ${ASK_ZERO}`,
  case_moved_on: `The case has moved on since this payment started it, so it can no longer be undone here. ${ASK_ZERO}`,
  undo_not_recordable: `This payment was confirmed before undo was available, so it can't be undone here. ${ASK_ZERO}`,
  not_set_asideable:
    "This transfer can't be set aside: only an incoming transfer that is still open or ignored can.",
  not_unmatched:
    "This transfer was already handled. Reload the page to see where it is now.",
  link_asks_emails:
    "This link would now start the case. Reload the page to say whether to send the 'payment received' emails.",
  started_case: `This payment started the case and the team is working on it, so it can't be undone here. ${ASK_ZERO}`,
  started_case_moved_on: `This payment started the case and the case has moved on since, so it can't be undone here. ${ASK_ZERO}`,
  not_found:
    "That item was not found any more. Reload the page to see the current list.",
  practice_not_found:
    "The case of this payment was not found any more. Reload the page to see the current list.",
  not_undoable_here: `This payment was recorded in a way that can't be undone from here. ${ASK_ZERO}`,
  nested_transaction:
    "The action could not start safely. Reload the page and try again.",
  bad_request:
    "The request does not fit what is on screen. Reload the page and try again.",
};

const PLAIN_CASHOUT =
  "This PDF could not be read as a weekly cashout worksheet (GABUNGAN). Check that it is the right, complete file and upload it again.";
export const PLAIN_STATEMENT =
  "This bank statement could not be read, or its numbers do not add up. Upload the original, complete file from the bank (CSV or PDF) for one account; if it fails again, tell Zero.";
const GONE =
  "That item was not found any more. Reload the page to see the current list.";
const BY_HAND = "Justify it by hand instead.";

// Today's detail texts of the accounting routers and services, for a backend that does not send
// a code. First match wins; the order matters (specific before broad).
const BY_TEXT: Array<[RegExp, string]> = [
  [/^type at least 2 characters$/i, "Type at least two characters to search."],
  [
    /^type at most 80 characters$/i,
    "Shorten your search to eighty characters or fewer.",
  ],
  [INVOICE_CHANGED_TEXT, BY_CODE.invoice_changed],
  [
    /^the case or its payment changed\. reload the case\.$/i,
    BY_CODE.start_changed,
  ],
  [
    /^an identified accountant is required\.$/i,
    "Sign in with your Accounting account to start this case.",
  ],
  // undo / reopen
  [/this payment started the case on/i, BY_CODE.started_case],
  [/has a newer confirmation/i, BY_CODE.newer_entry_first],
  [
    /recorded neither against a transfer nor as cash/i,
    BY_CODE.not_undoable_here,
  ],
  [
    /send bank_txn_id or log_id|name the transfer or the confirmation to undo/i,
    "Choose one payment to undo, not two. Reload the page and try again.",
  ],
  [/send month or since, not both/i, BY_CODE.bad_request],
  [
    /^Choose a day as YYYY-MM-DD\.$|^Choose today or an earlier day\.$/,
    "That day can't be shown. Pick today or an earlier day.",
  ],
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
  [/is not unmatched or ignored/i, BY_CODE.not_set_asideable],
  [/is not unmatched/i, BY_CODE.not_unmatched],
  [
    /is not manual or ignored/i,
    "This transfer is already back in your to-do list. Reload the page to see it.",
  ],
  [
    /has confirmations: undo its confirmations first/i,
    `Payments were confirmed on this transfer. Undo those first, then try again. They are in Done today: today's under Today, an earlier day's under its day.`,
  ],
  // confirm / link
  [
    /this link would start the case: say whether to send/i,
    BY_CODE.link_asks_emails,
  ],
  [
    /issued by another company than the owner of the account/i,
    "This invoice belongs to another company than the one whose bank account received the transfer. Pick an invoice of the same company.",
  ],
  [
    /reached an account no issuing company owns/i,
    `This transfer reached a bank account that none of our companies owns. ${ASK_ZERO}`,
  ],
  [
    /would exceed the amount of invoice/i,
    "This transfer would pass the allowed amount for this invoice. Pick another invoice or leave it for now.",
  ],
  [
    /Cash is already recorded/i,
    "Cash was already recorded on this invoice, so this payment is more than what is left. Check the invoice first.",
  ],
  [
    /invoice is already paid: this payment would exceed/i,
    "This invoice is already paid, and this transfer would go over its amount. Reload the page and pick another invoice, or leave this transfer for now.",
  ],
  // the guards of a confirmation (POST /confirm)
  [
    /^A payment without a bank transfer is recorded as a cash receipt\.$/,
    'A payment that did not come by bank transfer is recorded as cash: use "Record cash receipt".',
  ],
  [
    /^The case is already paid\.$/,
    "This case is already paid, so nothing was recorded. Reload the page to see where it stands.",
  ],
  [
    /^The amount exceeds the current invoice balance\.$/,
    "The amount is more than what is still owed on this invoice, so nothing was recorded. Reload the page to see the current balance.",
  ],
  [
    /^The amount to apply must be more than zero\.$/,
    "The amount to apply must be more than zero. Check the amount you typed.",
  ],
  [
    /^Withholding, fee and price parts cannot be negative\.$/,
    "Withholding, fee and price parts cannot be below zero. Check the numbers you typed.",
  ],
  [
    /^An amount is larger than the system accepts\.$/,
    "An amount is far too large to be right. Check the numbers you typed.",
  ],
  [
    /^The payment could not be recorded: check the values entered\.$/,
    "The payment could not be recorded, so nothing changed. Check the numbers you typed and try again.",
  ],
  [/^payment_method must be one of/i, BY_CODE.bad_request],
  // the export of the cashout sheet
  [
    /^Too many rows to export at once \(more than \d+\)\. Nothing was written; export one week at a time\.$/,
    "There are too many rows to export at once, so nothing was written. Export one week at a time.",
  ],
  [
    /^export has \d+ columns; the clear range supports 1\.\.26$/,
    "The export could not be prepared, so nothing was written. Try again later; if it keeps failing, report it.",
  ],
  [
    /has only .* left to apply/i,
    "This transfer has less money left to match than the amount you tried. Reload the page and check what remains.",
  ],
  [
    /is not a credit|only incoming \(credit\)/i,
    "Only money received can be matched to an invoice; this transfer is a payment out.",
  ],
  [
    /does not belong to practice/i,
    "That invoice does not belong to this case. Pick the invoice again.",
  ],
  [
    /BankConfig has no usable amount mode/i,
    `This bank statement format isn't set up yet. ${ASK_ZERO}`,
  ],
  [/has no usable amount/i, `That invoice has no usable amount. ${ASK_ZERO}`],
  [
    /has no invoice for bank transaction/i,
    `This case has no invoice to settle with this transfer. ${ASK_ZERO}`,
  ],
  [
    /has no recorded payment/i,
    "This case has no recorded payment to link to. Pick another invoice.",
  ],
  [
    /new_status must be/i,
    "The payment status is not valid. Reload the page and try again.",
  ],
  [
    /reason must be/i,
    "Write a reason of a few words, in plain letters and numbers: not too short and not a whole paragraph.",
  ],
  [/not found$|no such debit/i, GONE],
  [
    /reconciliation action could not be completed/i,
    "The action could not be completed. Reload the page to see whether it went through, then try again.",
  ],
  // outgoings
  [
    /category other needs a note/i,
    'Write a note: the category "Other" needs one.',
  ],
  [
    /a cash withdrawal needs a recipient/i,
    "A cash withdrawal needs a recipient, a note and at least one line.",
  ],
  [
    /a cash withdrawal is justified as a cash withdrawal/i,
    "This debit is a cash withdrawal: justify it as a cash withdrawal, with a recipient, a note and lines.",
  ],
  [
    /lines are only for a cash withdrawal/i,
    "Lines are only for a cash withdrawal. Remove them or choose Cash withdrawal.",
  ],
  [
    /category must be one of|line category must be one of/i,
    "Choose a category from the list.",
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
    /only PNBP debits are justified in one go/i,
    "Only PNBP debits can be justified together. Take the others out of the selection.",
  ],
  [
    /without an e-billing code is justified by hand/i,
    `A PNBP debit without an e-billing code can't be justified together. ${BY_HAND}`,
  ],
  [
    /tax or customs billing code is not a PNBP/i,
    `A tax or customs payment is not a PNBP, so it can't be justified together. ${BY_HAND}`,
  ],
  [
    /e-billing code on more than one debit/i,
    `The same e-billing code is on more than one debit. ${BY_HAND}`,
  ],
  [/no debit to justify/i, "Select at least one debit first."],
  [
    /debit is listed twice/i,
    "A debit was selected twice. Reload the page and select again.",
  ],
  [
    /at most .* debits in one go/i,
    "Too many debits at once. Select fewer and try again.",
  ],
  [
    /already justified/i,
    "This debit is already justified. Reload the page; to change it, undo it first.",
  ],
  [
    /state must be one of|company_key must identify one bank account/i,
    "Reload the page and choose the company again.",
  ],
  // uploads, export
  [
    /only \.pdf cashout worksheets are accepted/i,
    "Only PDF cashout worksheets can be imported.",
  ],
  [
    /only \.csv or \.pdf bank statements are accepted/i,
    "Only CSV or PDF bank statements can be uploaded.",
  ],
  [/^empty file$/i, "The file is empty. Choose the right file."],
  [
    /file too large/i,
    "The file is too large. Upload the original bank file without other pages.",
  ],
  [
    /bank statement history could not be checked/i,
    "We couldn’t check which transactions are already in Kita. Try uploading the file again.",
  ],
  [
    /bank statement could not be stored/i,
    "The statement could not be saved. Try again; if it happens again, tell Zero.",
  ],
  [
    /^confirm the BNI IDR account for this statement$/i,
    "Choose the file again and confirm its BNI account before importing.",
  ],
  [
    /^no unique BNI statement account is available$/i,
    "We could not identify a single registered BNI account. Upload the BNIdirect Transaction Inquiry PDF with the account number.",
  ],
  [
    /^(invalid|repeated) BNI statement/i,
    "Check the original BNIdirect Transaction Inquiry CSV for missing or repeated rows. Download it again without editing it, or use the Transaction Inquiry PDF.",
  ],
  [
    /in a different order than the statement already stored/i,
    `This statement lists a day in a different order than the one already uploaded, so nothing was imported. Upload the bank's original PDF for the whole period, or ask Zero.`,
  ],
  [
    /statement already stored/i,
    "This statement was already stored, so nothing was imported.",
  ],
  [
    /disagrees with rows already stored/i,
    `This statement does not agree with rows already stored for the same period. Check it is the right file. ${ASK_ZERO}`,
  ],
  [/cashout|GABUNGAN|week title/i, PLAIN_CASHOUT],
  [
    /is not configured|SHEET|service account|Google Sheets|credentials/i,
    `Export to Google Sheets is not ready. ${ASK_ZERO}`,
  ],
  [
    /statement|Permata|CIMB|file line|unreadable as CSV|not a readable PDF|valid UTF-8|byte order mark|Post Date|bank_code|Balance column|rows do not add up|opening balance does not follow|opening balance|closing balance|posting (date|time)|transaction history|cannot parse|not a plain decimal|header|no transactions|row has both|delimiter/i,
    PLAIN_STATEMENT,
  ],
  // access, session, network
  [
    /Accounting access denied/i,
    `You do not have access to accounting. ${ASK_ZERO}`,
  ],
  [
    /Authentication required/i,
    "Your session ended. Sign in again, then retry.",
  ],
  [
    /runs in a transaction of its own/i,
    "The action could not start safely. Reload the page and try again.",
  ],
  [
    /invalid reconciled_status/i,
    "That list filter is not valid. Reload the page and try again.",
  ],
  [
    /Request timeout/i,
    "The server took too long to answer. Reload the page to see whether it went through before you try again.",
  ],
];

// Texts the cash receipt already writes in plain words with the next step: shown as they are.
const AS_WRITTEN =
  /^(Select an issuing company\.|Enter a positive amount and a receipt date no later than today\.|This receipt reference was already used for a different payment\.|This receipt was undone\. Enter it again as a new receipt\.|There is no outstanding invoice for this company\. Refresh the invoice list\.|The invoice balance requires review before recording whole rupiah\.|The amount exceeds the current invoice balance\. Refresh the invoice list\.)$/;

/**
 * A confirmation refused because its invoice changed: exactly when the sentence for the failure
 * is that refusal's, so the code and today's text are resolved in one place.
 */
export function isInvoiceChanged(err: unknown): boolean {
  return accountingMessage(err) === BY_CODE.invoice_changed;
}

/**
 * The sentence for a failed accounting call: by its code, else by today's text, else the
 * fallback (the generic sentence unless the caller knows better for its own screen).
 */
export function accountingMessage(
  err: unknown,
  fallback: string = GENERIC_ERROR,
): string {
  const code = (err as { code?: unknown } | null)?.code;
  if (
    typeof code === "string" &&
    Object.prototype.hasOwnProperty.call(BY_CODE, code)
  )
    return BY_CODE[code];
  const status = err as { statusCode?: unknown; status?: unknown } | null;
  if (status?.statusCode === 401 || status?.status === 401)
    return "Your session expired. Sign in again.";
  const text = err instanceof Error ? err.message : "";
  if (AS_WRITTEN.test(text)) return text;
  for (const [pattern, sentence] of BY_TEXT) {
    if (pattern.test(text)) return sentence;
  }
  // Unknown server text is never shown: it may carry anything internal.
  return fallback;
}
