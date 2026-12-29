"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Check,
  Copy,
  ExternalLink,
  Mail,
  MessageCircle,
  RefreshCw,
  Send,
  StickyNote,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";
import { Button } from "@/components/ui/button";
import type { ClientOutboundDraft } from "@/lib/api/crm/crm.types";

const INFLIGHT_POLL_INTERVAL_MS = 10_000;

const CASE_MESSAGES = new Map([
  ["sending_invoice", "Invoice reminder"],
  ["waiting_documents", "Request for documents"],
  ["on_process", "Update on the work"],
  ["inquiry", "Follow-up on a question"],
]);

/**
 * What an automation prepared here, or null when it is not one of these: the same rule as the
 * server's `is_automatic`, for what can be sent. It names the message and not the state of the
 * client: its reason may be gone since, and only Messages knows. There its words are written from
 * today's facts, and it leaves from there only.
 */
function automaticMessage(draft: ClientOutboundDraft): string | null {
  // A note is never sent, so Messages does not have it: it is read and settled here.
  if (draft.channel === "note") return null;
  const marker = draft.dedup_marker ?? "";
  if (/^\[naga:draft-compliance:alert_visa_expiry_[a-z0-9_]+\]$/.test(marker))
    return "Visa expiry reminder";
  const status = /^\[naga:draft-practice:\d+:([a-z_]+)\]$/.exec(marker)?.[1];
  return CASE_MESSAGES.get(status ?? "") ?? null;
}

const NO_MAILBOX = "Not sent. Connect your own mailbox first, in Messages.";

/** What the server answers when a draft cannot leave, in words. */
const REFUSED: Record<string, string> = {
  mailbox_other: NO_MAILBOX,
  "Zoho Mail is not connected for this staff account": NO_MAILBOX,
  send_from_messages: "Not sent from here. Open Messages to send it.",
  channel_changed: "Not recorded: this draft is an email now.",
  message_incomplete:
    "Not sent. A line has only a dash: complete it or remove it.",
};

/** Why the last send failed, for the reasons a person can do something about. */
const FAILED: Record<string, string> = {
  mailbox_other: "another mailbox was connected",
  zoho_mail_not_connected: "no mailbox was connected",
};

interface ClientDraftsCardProps {
  clientId: number;
  clientWhatsapp?: string | null;
  onSent?: () => Promise<void> | void;
}

function buildWaMeUrl(
  rawPhone: string | null | undefined,
  text: string,
): string | null {
  if (!rawPhone) return null;
  let digits = rawPhone.replace(/\D/g, "");
  if (digits.length < 7) return null;
  if (digits.startsWith("0") && digits.length >= 9) {
    digits = `62${digits.slice(1)}`;
  }
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

function ChannelIcon({ channel }: { channel: ClientOutboundDraft["channel"] }) {
  if (channel === "email")
    return <Mail className="h-3.5 w-3.5" aria-hidden="true" />;
  if (channel === "whatsapp") {
    return <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  return <StickyNote className="h-3.5 w-3.5" aria-hidden="true" />;
}

export function ClientDraftsCard({
  clientId,
  clientWhatsapp,
  onSent,
}: ClientDraftsCardProps) {
  const [drafts, setDrafts] = useState<ClientOutboundDraft[]>([]);
  const [edits, setEdits] = useState<
    Record<number, { subject: string; body: string }>
  >({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [manualWaIds, setManualWaIds] = useState<Record<number, boolean>>({});

  const loadDrafts = useCallback(
    async (showSpinner = false) => {
      if (typeof api.crm?.getClientDrafts !== "function") return;
      if (showSpinner) setRefreshing(true);
      try {
        const res = await api.crm.getClientDrafts(clientId, "actionable", 10);
        const list = res?.drafts ?? [];
        setDrafts(list);
        setEdits((prev) => {
          const next = { ...prev };
          for (const d of list) {
            if (!next[d.id]) {
              next[d.id] = { subject: d.subject ?? "", body: d.body };
            }
          }
          return next;
        });
      } catch (err) {
        logger.warn("Failed to load client outbound drafts", {
          component: "ClientDraftsCard",
          action: "loadDrafts",
          metadata: { clientId, error: String(err) },
        });
      } finally {
        if (showSpinner) setRefreshing(false);
      }
    },
    [clientId],
  );

  useEffect(() => {
    void loadDrafts(false);
  }, [loadDrafts]);

  const hasInflightDraft = drafts.some(
    (d) => d.status === "queued" || d.status === "approved_sending",
  );

  useEffect(() => {
    if (!hasInflightDraft) return;
    const timer = setInterval(() => {
      void loadDrafts(false);
    }, INFLIGHT_POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [hasInflightDraft, loadDrafts]);

  if (drafts.length === 0) {
    return null;
  }

  const handleApproveSend = async (
    draft: ClientOutboundDraft,
    options?: {
      confirmManualWhatsapp?: boolean;
      confirmManualSent?: boolean;
      forceRetryAfterReconciliation?: boolean;
    },
  ) => {
    const confirmManualWhatsapp = options?.confirmManualWhatsapp ?? false;
    const confirmManualSent = options?.confirmManualSent ?? false;
    const forceRetryAfterReconciliation =
      options?.forceRetryAfterReconciliation ?? false;
    const current = edits[draft.id] ?? {
      subject: draft.subject ?? "",
      body: draft.body,
    };
    setBusyId(draft.id);
    try {
      const payload: {
        subject?: string;
        body?: string;
        confirm_manual_whatsapp?: boolean;
        confirm_manual_sent?: boolean;
        force_retry_after_reconciliation?: boolean;
      } = {
        subject: draft.channel === "email" ? current.subject : undefined,
        body: current.body,
        confirm_manual_whatsapp: confirmManualWhatsapp,
      };
      if (confirmManualSent) {
        payload.confirm_manual_sent = true;
      }
      if (forceRetryAfterReconciliation) {
        payload.force_retry_after_reconciliation = true;
      }
      const updated = await api.crm.approveAndSendClientDraft(
        clientId,
        draft.id,
        payload,
      );
      toast.success(
        confirmManualSent
          ? "Draft marked as sent after manual verification"
          : draft.channel === "email"
            ? "Draft approved and sent via your Zoho Mail"
            : draft.channel === "whatsapp"
              ? updated.status === "queued"
                ? "WhatsApp reply queued for delivery"
                : "Marked as sent via WhatsApp"
              : "Internal note appended to client",
      );
      if (
        updated.status === "queued" ||
        updated.status === "approved_sending" ||
        updated.status === "needs_reconciliation"
      ) {
        setDrafts((prev) =>
          prev.map((item) => (item.id === draft.id ? updated : item)),
        );
      } else {
        setDrafts((prev) => prev.filter((item) => item.id !== draft.id));
      }
      if (onSent) {
        await onSent();
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.includes("whatsapp_24h_window_closed")) {
        setManualWaIds((prev) => ({ ...prev, [draft.id]: true }));
        toast.info(
          "24h WhatsApp window is closed — copy or open in WhatsApp, then mark sent.",
        );
      } else {
        toast.error(REFUSED[msg] ?? (msg || "Failed to send draft"));
        void loadDrafts(false);
      }
    } finally {
      setBusyId(null);
    }
  };

  const handleDismiss = async (draft: ClientOutboundDraft) => {
    setBusyId(draft.id);
    try {
      await api.crm.dismissClientDraft(clientId, draft.id);
      setDrafts((prev) => prev.filter((item) => item.id !== draft.id));
      toast.success("Draft dismissed");
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      toast.error(msg || "Failed to dismiss draft");
    } finally {
      setBusyId(null);
    }
  };

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Draft copied to clipboard");
    } catch {
      toast.error("Could not copy to clipboard");
    }
  };

  return (
    <section
      aria-label="Outbound follow-up drafts"
      data-testid="client-outbound-drafts-card"
      className="rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--tx-secondary)]">
            Approve &amp; Send Queue
          </p>
          <h3 className="text-[15px] font-semibold text-[var(--tx-pure)]">
            {drafts.length} pending follow-up{" "}
            {drafts.length === 1 ? "draft" : "drafts"}
          </h3>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={refreshing}
            onClick={() => void loadDrafts(true)}
            aria-label="Refresh drafts"
          >
            <RefreshCw
              className={`mr-1 h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh
          </Button>
          <span className="rounded border border-[var(--bz-border)] px-2 py-0.5 text-[11px] text-[var(--tx-secondary)]">
            Human approval required
          </span>
        </div>
      </div>

      <div className="space-y-4">
        {drafts.map((draft) => {
          const val = edits[draft.id] ?? {
            subject: draft.subject ?? "",
            body: draft.body,
          };
          const isBusy = busyId === draft.id;
          const isInflight =
            draft.status === "queued" || draft.status === "approved_sending";
          const isNeedsReconciliation = draft.status === "needs_reconciliation";
          const showManualWa = !!manualWaIds[draft.id];
          const automatic = automaticMessage(draft);
          // One that may have left is settled by its lead, in Messages.
          const dismiss = !isInflight &&
            !(automatic && isNeedsReconciliation) && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={`Dismiss draft ${draft.id}`}
                disabled={isBusy}
                onClick={() => void handleDismiss(draft)}
                className="ml-auto text-[var(--tx-secondary)]"
              >
                <X className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                Dismiss
              </Button>
            );
          const waUrl =
            draft.channel === "whatsapp"
              ? buildWaMeUrl(clientWhatsapp, val.body)
              : null;

          return (
            <div
              key={draft.id}
              data-testid={`client-draft-item-${draft.id}`}
              className="rounded-md border border-[var(--bz-border)] bg-[var(--bz-surface)] p-3"
            >
              <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px] text-[var(--tx-secondary)]">
                {automatic ? (
                  <span className="text-[13px] font-semibold text-[var(--tx-pure)]">
                    {automatic}
                  </span>
                ) : (
                  <>
                    <span className="inline-flex items-center gap-1 rounded border border-[var(--bz-border)] px-2 py-0.5 font-medium uppercase text-[var(--tx-pure)]">
                      <ChannelIcon channel={draft.channel} />
                      {draft.channel}
                    </span>
                    <span className="rounded border border-[var(--bz-border)] px-1.5 py-0.5 uppercase">
                      {draft.language}
                    </span>
                    {draft.owner_team && (
                      <span className="rounded border border-[var(--bz-border)] px-1.5 py-0.5">
                        team: {draft.owner_team}
                      </span>
                    )}
                  </>
                )}
                {draft.practice_id && (
                  <span>practice #{draft.practice_id}</span>
                )}
                {draft.status === "queued" && (
                  <span className="font-semibold text-[var(--state-info)]">
                    Queued for WhatsApp delivery
                  </span>
                )}
                {draft.status === "approved_sending" && (
                  <span className="font-semibold text-[var(--state-info)]">
                    Sending in progress
                  </span>
                )}
                {draft.status === "send_failed" && (
                  <span className="font-semibold text-[var(--state-warning)]">
                    Previous send failed (
                    {FAILED[draft.send_error ?? ""] ??
                      (draft.send_error || "retry")}
                    )
                  </span>
                )}
                {isNeedsReconciliation && (
                  <span className="font-semibold text-[var(--state-warning)]">
                    Delivery uncertain — verify Zoho Sent folder before retrying
                  </span>
                )}
                {!automatic && (
                  <span className="ml-auto">by {draft.created_by}</span>
                )}
              </div>

              {automatic ? (
                // On its way by WhatsApp, from before Messages: there is nothing to open there.
                draft.status !== "queued" && (
                  <div className="flex flex-wrap items-center gap-3">
                    <p className="text-[13px] text-[var(--tx-pure)]">
                      {isNeedsReconciliation
                        ? "It may have left already: who follows this client checks it in Messages."
                        : "Messages shows it only while it is still needed."}
                    </p>
                    <Link
                      href={`/messages?draft=${draft.id}`}
                      aria-label={`Open it in Messages: ${automatic}${
                        draft.practice_id
                          ? `, practice #${draft.practice_id}`
                          : ""
                      }`}
                      className="inline-flex min-h-11 items-center text-[13px] font-semibold text-[var(--tx-pure)] underline underline-offset-2"
                    >
                      Open it in Messages
                    </Link>
                    {dismiss}
                  </div>
                )
              ) : (
                <>
                  {draft.channel === "email" && (
                    <input
                      type="text"
                      aria-label={`Subject for draft ${draft.id}`}
                      value={val.subject}
                      onChange={(e) =>
                        setEdits((prev) => ({
                          ...prev,
                          [draft.id]: { ...val, subject: e.target.value },
                        }))
                      }
                      disabled={isBusy || isInflight || isNeedsReconciliation}
                      className="mb-2 w-full rounded border border-[var(--bz-border)] bg-[var(--bz-card)] px-2.5 py-1.5 text-[13px] font-medium text-[var(--tx-pure)]"
                      placeholder="Email subject"
                    />
                  )}

                  <textarea
                    aria-label={`Message body for draft ${draft.id}`}
                    rows={3}
                    value={val.body}
                    onChange={(e) =>
                      setEdits((prev) => ({
                        ...prev,
                        [draft.id]: { ...val, body: e.target.value },
                      }))
                    }
                    disabled={isBusy || isInflight || isNeedsReconciliation}
                    className="w-full rounded border border-[var(--bz-border)] bg-[var(--bz-card)] px-2.5 py-2 text-[13px] leading-relaxed text-[var(--tx-pure)]"
                  />
                  {draft.channel === "email" && !isInflight && (
                    <p className="mt-1.5 text-[13px] text-[var(--tx-secondary)]">
                      It leaves from your own mailbox. The supervisor, or the
                      operations lead, gets a copy.
                    </p>
                  )}

                  <div className="mt-2.5 flex flex-wrap items-center gap-2">
                    {!isInflight && !isNeedsReconciliation && (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={isBusy}
                        onClick={() =>
                          void handleApproveSend(draft, {
                            confirmManualWhatsapp: false,
                          })
                        }
                      >
                        <Send
                          className="mr-1.5 h-3.5 w-3.5"
                          aria-hidden="true"
                        />
                        Approve &amp; Send
                      </Button>
                    )}

                    {isNeedsReconciliation && (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          disabled={isBusy}
                          onClick={() =>
                            void handleApproveSend(draft, {
                              confirmManualSent: true,
                            })
                          }
                        >
                          <Check
                            className="mr-1.5 h-3.5 w-3.5"
                            aria-hidden="true"
                          />
                          Mark Sent Manually
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={isBusy}
                          onClick={() =>
                            void handleApproveSend(draft, {
                              forceRetryAfterReconciliation: true,
                            })
                          }
                        >
                          <Send
                            className="mr-1.5 h-3.5 w-3.5"
                            aria-hidden="true"
                          />
                          Retry Send
                        </Button>
                      </>
                    )}

                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={isBusy}
                      onClick={() => void handleCopy(val.body)}
                    >
                      <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      Copy
                    </Button>

                    {!isInflight && showManualWa && waUrl && (
                      <a
                        href={waUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--bz-border)] px-3 text-[12px] font-medium text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]"
                      >
                        <ExternalLink
                          className="h-3.5 w-3.5"
                          aria-hidden="true"
                        />
                        Open WhatsApp
                      </a>
                    )}

                    {!isInflight && showManualWa && (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={isBusy}
                        onClick={() =>
                          void handleApproveSend(draft, {
                            confirmManualWhatsapp: true,
                          })
                        }
                      >
                        <Check
                          className="mr-1.5 h-3.5 w-3.5"
                          aria-hidden="true"
                        />
                        Mark Sent Manually
                      </Button>
                    )}

                    {dismiss}
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
