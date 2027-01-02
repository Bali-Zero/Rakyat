"use client";

/**
 * One waiting document at a time: the page itself, why it waits in one sentence, and one
 * button per possible client. The server picks the documents and writes the sentence
 * (GET /api/intake/review/ready); the decision goes through the same claim, approve and reject
 * as the full editor below. When the list does not answer, this renders nothing and the page
 * is what it was.
 *
 * A tap is sent after UNDO_MS, so a wrong tap costs nothing: approving is final.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { logger } from "@/lib/logger";
import { cn } from "@/lib/utils";
import { FOCUS, Notice } from "@/components/workspace/r19";

import { classifyResolvedDecideError } from "./decide-error";

export const UNDO_MS = 6_000;
/** Same budget as the full editor: two deliveries with one retry each. */
const APPROVE_TIMEOUT_MS = 280_000;
const PAGE = 20;
const CLIENTS_SHOWN = 4;

interface ReadyClient {
  client_id: number;
  full_name: string;
  phone?: string | null;
  email?: string | null;
  nationality?: string | null;
}

interface ReadyItem {
  proposal_id: number;
  doc_type: string | null;
  subject: string | null;
  why: string;
  clients: ReadyClient[];
}

interface Preview {
  url?: string;
  pdf?: boolean;
  text?: string;
}

/** `client: null` = this is not a client's document. */
interface Decision {
  item: ReadyItem;
  client: ReadyClient | null;
}

const BUTTON = cn(
  "min-h-11 rounded-md border border-[var(--bz-border)] px-4 py-2 text-left text-[14px]",
  "text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]",
  FOCUS,
);

function docName(item: ReadyItem): string {
  const type = (item.doc_type || "document").replace(/_/g, " ");
  return item.subject ? `${type}, ${item.subject}` : type;
}

async function loadPreview(proposalId: number): Promise<Preview> {
  const token = api.getToken();
  try {
    const res = await fetch(`/api/intake/review/${proposalId}/blob`, {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      credentials: "include",
    });
    if (!res.ok) throw new Error(`blob HTTP ${res.status}`);
    const blob = await res.blob();
    const pdf = blob.type === "application/pdf";
    if (pdf || blob.type.startsWith("image/"))
      return { url: URL.createObjectURL(blob), pdf };
  } catch (e) {
    logger.warn("quick review preview failed", {
      component: "QuickReview",
      metadata: { proposalId, error: String(e) },
    });
  }
  try {
    const detail = await api.get<{ ocr_pages?: Array<{ text: string }> }>(
      `/api/intake/review/${proposalId}`,
    );
    return { text: (detail.ocr_pages ?? []).map((p) => p.text).join("\n\n") };
  } catch {
    return { text: "" };
  }
}

/** What to tell the reviewer, or null when the document is where they sent it. */
async function send({ item, client }: Decision): Promise<string | null> {
  const base = `/api/intake/review/${item.proposal_id}`;
  const name = docName(item);
  try {
    const claim = await api.post<{ claim_token: string }>(`${base}/claim`, {});
    if (!client) {
      await api.post(`${base}/reject`, {
        claim_token: claim.claim_token,
        reason: "Not a client document",
      });
      return null;
    }
    const res = await api.post<{
      outcome: string;
      status: string;
      dry_run: boolean;
    }>(
      `${base}/approve`,
      {
        claim_token: claim.claim_token,
        client_id: client.client_id,
        // Explicit null: the case the routing guessed can be another client's.
        practice_id: null,
      },
      APPROVE_TIMEOUT_MS,
    );
    if (res.dry_run) return `${name}: recorded only, filing is switched off.`;
    if (res.outcome !== "committed")
      return `${name}: not filed. Open it in the list below.`;
    if (res.status !== "routed")
      return `${name}: saved, but NOT delivered to Kita. Tell the tech team; do not file it again.`;
    return null;
  } catch (e) {
    const message = e instanceof Error ? e.message : String(e);
    if (/not claimable/i.test(message) || classifyResolvedDecideError(message))
      return `${name}: another person has already taken it.`;
    if (
      e instanceof ApiError &&
      (e.code === "kitas_holder_conflict" ||
        e.code === "kitas_holder_lookup_unavailable") &&
      e.detail
    )
      return `${name}: not filed. ${e.detail}`;
    logger.error(
      "quick review decision failed",
      { component: "QuickReview" },
      e instanceof Error ? e : new Error(message),
    );
    return `${name}: no clear answer from the server. Check in Kita before you file it again.`;
  }
}

export function QuickReview({
  onOpen,
  onDecided,
}: {
  /** Opens the full editor on a document. */
  onOpen: (proposalId: number) => void;
  onDecided: (proposalId: number) => void;
}) {
  const [items, setItems] = useState<ReadyItem[]>([]);
  const [total, setTotal] = useState(0);
  const [previews, setPreviews] = useState<Record<number, Preview>>({});
  const [pending, setPending] = useState<Decision | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const waiting = useRef<{ decision: Decision; timer: number } | null>(null);
  const gone = useRef(new Set<number>());
  const asked = useRef(new Set<number>());
  const urls = useRef<string[]>([]);

  const load = useCallback(async () => {
    try {
      const page = await api.get<{ items: ReadyItem[]; total: number }>(
        `/api/intake/review/ready?limit=${PAGE}`,
      );
      const left = page.items.filter((i) => !gone.current.has(i.proposal_id));
      setItems(left);
      setTotal(page.total - (page.items.length - left.length));
    } catch (e) {
      logger.warn("quick review list not available", {
        component: "QuickReview",
        metadata: { error: String(e) },
      });
    }
  }, []);

  const flush = useCallback(() => {
    const now = waiting.current;
    if (!now) return;
    window.clearTimeout(now.timer);
    waiting.current = null;
    setPending(null);
    void send(now.decision).then((problem) => {
      if (problem) setProblems((prev) => [...prev, problem]);
      else onDecided(now.decision.item.proposal_id);
    });
  }, [onDecided]);

  useEffect(() => void load(), [load]);

  // Leaving the page is not an undo.
  const flushRef = useRef(flush);
  useEffect(() => {
    flushRef.current = flush;
  }, [flush]);
  useEffect(() => {
    const made = urls.current;
    return () => {
      flushRef.current();
      made.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  // The next document loads while this one is being read.
  useEffect(() => {
    for (const { proposal_id: id } of items.slice(0, 2)) {
      if (asked.current.has(id)) continue;
      asked.current.add(id);
      void loadPreview(id).then((preview) => {
        if (preview.url) urls.current.push(preview.url);
        setPreviews((prev) => ({ ...prev, [id]: preview }));
      });
    }
  }, [items]);

  const leave = (item: ReadyItem) => {
    gone.current.add(item.proposal_id);
    const left = items.filter((i) => i.proposal_id !== item.proposal_id);
    setItems(left);
    setTotal((t) => t - 1);
    if (left.length === 0 && total > 1) void load();
  };

  const decide = (item: ReadyItem, client: ReadyClient | null) => {
    flush();
    const decision = { item, client };
    waiting.current = {
      decision,
      timer: window.setTimeout(() => flushRef.current(), UNDO_MS),
    };
    setPending(decision);
    leave(item);
  };

  const undo = () => {
    const now = waiting.current;
    if (!now) return;
    window.clearTimeout(now.timer);
    waiting.current = null;
    setPending(null);
    gone.current.delete(now.decision.item.proposal_id);
    setItems((prev) => [now.decision.item, ...prev]);
    setTotal((t) => t + 1);
  };

  const item = items[0];
  if (!item && !pending && problems.length === 0) return null;
  const preview = item && previews[item.proposal_id];

  return (
    <section
      aria-label="Quick review"
      className="mb-8 rounded-lg border border-[var(--bz-border)] p-4"
      style={{ background: "var(--bz-card, var(--bz-surface))" }}
    >
      {problems.map((problem, i) => (
        <Notice
          key={i}
          tone="wait"
          role="alert"
          className="mb-3 border-[var(--state-warning)] text-[var(--state-warning)]"
        >
          {problem}
        </Notice>
      ))}
      {pending && (
        <Notice tone="ok" role="status" className="mb-3">
          {pending.client
            ? `${docName(pending.item)}: filing to ${pending.client.full_name}. `
            : `${docName(pending.item)}: marked as not a client document. `}
          <button
            type="button"
            onClick={undo}
            className={cn("min-h-11 px-2 font-semibold underline", FOCUS)}
          >
            Undo
          </button>
        </Notice>
      )}
      {item && (
        <>
          <p className="text-[12px] text-[var(--tx-secondary)]">
            {total === 1 ? "1 document" : `${total} documents`} to settle
          </p>
          <h2 className="mt-1 text-[17px] font-semibold text-[var(--tx-pure)] first-letter:uppercase">
            {docName(item)}
          </h2>
          <p className="mt-1 text-[14px] text-[var(--tx-pure)]">{item.why}</p>
          <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <div className="min-h-40">
              {!preview && (
                <p className="text-[13px] text-[var(--tx-secondary)]">
                  Loading the document…
                </p>
              )}
              {preview?.url && !preview.pdf && (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={preview.url}
                  alt={docName(item)}
                  className="max-h-[60vh] w-full rounded-md object-contain"
                />
              )}
              {preview?.url && preview.pdf && (
                <iframe
                  src={preview.url}
                  title={docName(item)}
                  className="h-[60vh] w-full rounded-md border border-[var(--bz-border)]"
                />
              )}
              {preview && !preview.url && (
                <pre className="max-h-[60vh] overflow-auto text-[12px] whitespace-pre-wrap text-[var(--tx-secondary)]">
                  {preview.text || "The document cannot be shown here."}
                </pre>
              )}
            </div>
            <div className="flex flex-col gap-2">
              <p className="text-[13px] text-[var(--tx-secondary)]">
                Whose document is it?
              </p>
              {item.clients.slice(0, CLIENTS_SHOWN).map((client) => (
                <button
                  key={client.client_id}
                  type="button"
                  className={BUTTON}
                  onClick={() => decide(item, client)}
                >
                  <span className="block font-semibold">
                    {client.full_name}
                  </span>
                  <span className="block text-[12px] text-[var(--tx-secondary)]">
                    {[client.phone, client.email, client.nationality]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </button>
              ))}
              <button
                type="button"
                className={BUTTON}
                onClick={() => {
                  leave(item);
                  onOpen(item.proposal_id);
                }}
              >
                Someone else
              </button>
              <button
                type="button"
                className={BUTTON}
                onClick={() => decide(item, null)}
              >
                Not a client document
              </button>
              <button
                type="button"
                className={cn(
                  "min-h-11 px-4 text-left text-[13px] text-[var(--tx-secondary)] underline",
                  FOCUS,
                )}
                onClick={() => leave(item)}
              >
                Skip for now
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
