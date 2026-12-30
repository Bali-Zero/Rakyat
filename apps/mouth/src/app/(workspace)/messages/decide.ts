import { toast } from "sonner";

import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { readSessionIdentity } from "@/lib/auth/session-identity";

import {
  isSend,
  memoryOf,
  moment,
  remember,
  write,
  type Decided,
} from "./memory";

/** Read from storage at that moment: another tab may have signed somebody else in. */
export const isStill = (sub: string) => readSessionIdentity()?.sub === sub;

const SETTLED =
  "Nothing was changed: this message is being sent, or was already settled.";

/** The server could not tell, or the answer never came: the email may have left. */
function mayHaveLeft(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true;
  const detail = String(error.detail);
  if (detail.endsWith("draft marked send_failed")) return false;
  return (
    error.statusCode === 0 ||
    error.statusCode >= 500 ||
    /verify_(zoho_)?sent|'approved_sending'/.test(detail)
  );
}

const wasSent = (error: unknown) =>
  error instanceof ApiError && String(error.detail).endsWith("status 'sent'");

/** What to tell a person when a send did not go through. */
function notSent(error: unknown): string {
  if (mayHaveLeft(error))
    return "We do not know yet whether it left. If it needs you again, the list will say so.";
  const { detail, statusCode } = error as ApiError;
  if (detail === "reason_gone")
    return "No longer needed: the case changed after this was written.";
  if (detail === "facts_changed")
    return "Not sent: something changed since you opened it. Read it again before you send it.";
  if (detail === "message_incomplete")
    return "Not sent. Write the documents you need in the list.";
  // The mailbox is not connected, or did not answer just now.
  if (
    detail === "mailbox_missing" ||
    detail === "mailbox_other" ||
    statusCode === 400 ||
    statusCode >= 500
  )
    return "Not sent: your mailbox is not ready. Connect it if this page asks for it, or try again in a minute.";
  if (statusCode === 422)
    return "Not sent. Check the client's email address, the subject and the message.";
  if (statusCode === 409)
    return "Not sent again: this message was already being handled.";
  return "Not sent. Open the message again and retry.";
}

function notSaved(error: unknown): string {
  if (error instanceof ApiError && error.statusCode === 409) return SETTLED;
  return mayHaveLeft(error)
    ? "We do not know whether it was saved. If the message is still here, try again."
    : "Nothing was changed. Try again.";
}

/** Asks the server, and takes for done only what it says is. */
async function ask({ message, decision, subject, body }: Decided) {
  const { client_id, draft_id, facts } = message;
  const aside = decision === "aside";
  const answer = aside
    ? await api.crm.dismissClientDraft(client_id, draft_id)
    : await api.crm.approveAndSendClientDraft(client_id, draft_id, {
        by_email: true,
        ...(decision === "was-sent"
          ? { confirm_manual_sent: true }
          : { facts, subject: subject.trim(), body: body.trim() }),
        ...(decision === "send-again"
          ? { force_retry_after_reconciliation: true }
          : {}),
      });
  // As good as no answer: something on the way gave its own.
  if (answer?.status !== (aside ? "dismissed" : "sent"))
    throw new ApiError("The answer could not be read.", 0);
}

/**
 * Asks once, never twice by itself: an email cannot be taken back. It belongs to no page, so the
 * person can go elsewhere while it waits.
 */
export async function decide(sub: string, wanted: Omit<Decided, "ended">) {
  const { message, decision } = wanted;
  const { draft_id, client_name } = message;
  const before = memoryOf(sub).decided[draft_id];
  if (before && !before.ended) return;
  // Nobody decides with the session of somebody else.
  if (!isStill(sub)) return;

  const one: Decided = { ...wanted, ended: null };
  remember(sub, one);
  let how: "done" | "unsure" | "refused" = "done";
  let left = before?.mayHaveLeft;
  let tell = () => {
    toast.success(
      decision === "aside"
        ? "Set aside."
        : decision === "was-sent"
          ? "Noted as sent."
          : `Sent to ${client_name}.`,
    );
  };
  try {
    await ask(one);
  } catch (error) {
    how = isSend(decision) && mayHaveLeft(error) ? "unsure" : "refused";
    // "sent": it did leave, with these words or with others.
    if (how === "unsure" || (isSend(decision) && wasSent(error))) left = true;
    const why = isSend(decision) ? notSent(error) : notSaved(error);
    tell = () => {
      toast.error(why);
    };
  }
  // Somebody else is here now: they have a memory of their own, and hear nothing of this.
  if (memoryOf(sub).decided[draft_id] === one) {
    remember(sub, { ...one, ended: { how, at: moment() }, mayHaveLeft: left });
    if (how === "done") write(sub, draft_id, null);
  }
  if (isStill(sub)) tell();
}
