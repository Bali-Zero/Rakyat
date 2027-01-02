"use client";

/**
 * One waiting document at a time: the page itself, why it waits in one sentence, and one
 * button per possible client. The server picks the documents and writes the sentence
 * (GET /api/intake/review/ready); the decision goes through the same claim, approve and reject
 * as the full editor below. When the list does not answer, this renders nothing and the page
 * is what it was.
 *
 * Filing is final, so a tap is confirmed and then sent at once: nothing waits in the page. A
 * document that was not filed is given back and the notice opens it in the full editor.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { logger } from "@/lib/logger";
import { cn } from "@/lib/utils";
import { FOCUS, Notice } from "@/components/workspace/r19";

import { classifyResolvedDecideError } from "./decide-error";

/** Same budget as the full editor: two deliveries with one retry each. */
const APPROVE_TIMEOUT_MS = 280_000;
const PAGE = 50;
const RELOAD_BELOW = 5;

interface ReadyClient {
  client_id: number;
  full_name: string;
  phone?: string | null;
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

/** `open` = the document still waits, and the full editor can take it. */
interface Problem {
  id: number;
  text: string;
  open: boolean;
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
async function send({ item, client }: Decision): Promise<Problem | null> {
  const id = item.proposal_id;
  const base = `/api/intake/review/${id}`;
  const say = (text: string, open: boolean): Problem => ({
    id,
    text: `${docName(item)}: ${text}`,
    open,
  });
  let token = "";
  const giveBack = async (text: string) => {
    try {
      await api.post(
        `${base}/release?claim_token=${encodeURIComponent(token)}`,
        {},
      );
    } catch {
      /* the claim ends on its own */
    }
    return say(text, true);
  };
  try {
    token = (await api.post<{ claim_token: string }>(`${base}/claim`, {}))
      .claim_token;
    if (!client) {
      await api.post(`${base}/reject`, {
        claim_token: token,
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
        claim_token: token,
        client_id: client.client_id,
        // Explicit null: the case the routing guessed can be another client's.
        practice_id: null,
      },
      APPROVE_TIMEOUT_MS,
    );
    if (res.dry_run)
      return await giveBack("not filed, because filing is switched off.");
    if (res.outcome !== "committed") return await giveBack("not filed.");
    if (res.status !== "routed")
      return say(
        "saved, but NOT delivered to Kita. Tell the tech team; do not file it again.",
        false,
      );
    return null;
  } catch (e) {
    const message = e instanceof Error ? e.message : String(e);
    if (/status=review_claimed/.test(message))
      return say("another person has it open.", false);
    if (/not claimable/i.test(message) || classifyResolvedDecideError(message))
      return say("it was already decided, by you or someone else.", false);
    logger.error(
      "quick review decision failed",
      { component: "QuickReview" },
      e instanceof Error ? e : new Error(message),
    );
    if (e instanceof ApiError && e.code?.startsWith("kitas_holder_"))
      return giveBack(`not filed. ${e.detail ?? ""}`.trim());
    if (e instanceof ApiError && e.status >= 400 && e.status < 500)
      return giveBack("not filed, the server refused it.");
    return say(
      "no clear answer from the server. Check in Kita before you file it again.",
      true,
    );
  }
}

export function QuickReview({
  editorOpen,
  onOpen,
  onDecided,
}: {
  /** The full editor shows a document: only the notices stay here. */
  editorOpen: boolean;
  /** Opens the full editor on a document. */
  onOpen: (proposalId: number) => void;
  onDecided: (proposalId: number) => void;
}) {
  const [items, setItems] = useState<ReadyItem[]>([]);
  const [total, setTotal] = useState(0);
  const [previews, setPreviews] = useState<Record<number, Preview>>({});
  const [chosen, setChosen] = useState<Decision | null>(null);
  const [sending, setSending] = useState<Decision[]>([]);
  const [problems, setProblems] = useState<Problem[]>([]);
  // Sent from here, or put last: a list read a moment ago does not know it yet.
  const gone = useRef(new Set<number>());
  const skipped = useRef(new Set<number>());
  const asked = useRef(new Set<number>());
  const urls = useRef<string[] | null>([]);

  const load = useCallback(async () => {
    try {
      const page = await api.get<{ items: ReadyItem[]; total: number }>(
        `/api/intake/review/ready?limit=${PAGE}`,
      );
      const left = page.items.filter((i) => !gone.current.has(i.proposal_id));
      const last = (i: ReadyItem) => skipped.current.has(i.proposal_id);
      const order = [...left.filter((i) => !last(i)), ...left.filter(last)];
      // The document being read stays in front while it still waits.
      setItems((prev) => {
        const now = order.find((i) => i.proposal_id === prev[0]?.proposal_id);
        return now ? [now, ...order.filter((i) => i !== now)] : order;
      });
      setTotal(page.total - (page.items.length - left.length));
    } catch (e) {
      logger.warn("quick review list not available", {
        component: "QuickReview",
        metadata: { error: String(e) },
      });
    }
  }, []);

  // Read at the start, and again when the editor closes: it may have decided one of these.
  useEffect(() => {
    if (!editorOpen) void load();
  }, [editorOpen, load]);

  useEffect(() => {
    const made = urls.current ?? [];
    urls.current = made;
    return () => {
      urls.current = null;
      made.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    if (sending.length === 0) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [sending.length]);

  // The next document loads while this one is being read.
  useEffect(() => {
    for (const { proposal_id: id } of items.slice(0, 2)) {
      if (asked.current.has(id)) continue;
      asked.current.add(id);
      void loadPreview(id).then((preview) => {
        if (preview.url && !urls.current) URL.revokeObjectURL(preview.url);
        else if (preview.url) urls.current?.push(preview.url);
        setPreviews((prev) => ({ ...prev, [id]: preview }));
      });
    }
  }, [items]);

  const confirm = async (decision: Decision) => {
    const id = decision.item.proposal_id;
    const left = items.filter((i) => i.proposal_id !== id);
    gone.current.add(id);
    setChosen(null);
    setItems(left);
    setTotal((t) => t - 1);
    setSending((prev) => [...prev, decision]);
    const problem = await send(decision);
    setSending((prev) => prev.filter((d) => d !== decision));
    if (problem) setProblems((prev) => [...prev, problem]);
    if (!problem?.open) onDecided(id);
    if (left.length < RELOAD_BELOW && total > left.length + 1) void load();
  };

  const skip = (item: ReadyItem) => {
    skipped.current.add(item.proposal_id);
    setItems([...items.filter((i) => i !== item), item]);
  };

  const open = (id: number) => {
    setChosen(null);
    setProblems((prev) => prev.filter((p) => p.id !== id));
    onOpen(id);
  };

  const item = editorOpen ? undefined : items[0];
  if (!item && sending.length === 0 && problems.length === 0) return null;
  const preview = item && previews[item.proposal_id];

  return (
    <section
      aria-label="Quick review"
      className="mb-8 rounded-lg border border-[var(--bz-border)] p-4"
      style={{ background: "var(--bz-card, var(--bz-surface))" }}
    >
      {problems.map((problem) => (
        <Notice
          key={problem.id}
          tone="wait"
          role="alert"
          className="mb-3 border-[var(--state-warning)] text-[var(--state-warning)]"
        >
          {problem.text}{" "}
          {problem.open && (
            <button
              type="button"
              onClick={() => open(problem.id)}
              className={cn("min-h-11 px-2 font-semibold underline", FOCUS)}
            >
              Open it
            </button>
          )}
        </Notice>
      ))}
      {sending.map((decision) => (
        <Notice
          key={decision.item.proposal_id}
          tone="ok"
          role="status"
          className="mb-3"
        >
          {docName(decision.item)}:{" "}
          {decision.client
            ? `filing to ${decision.client.full_name}…`
            : "removing from the queue…"}
        </Notice>
      ))}
      {item && (
        <div key={item.proposal_id}>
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
                <>
                  <iframe
                    src={preview.url}
                    title={docName(item)}
                    className="h-[60vh] w-full rounded-md border border-[var(--bz-border)] max-md:hidden"
                  />
                  <a
                    href={preview.url}
                    target="_blank"
                    rel="noreferrer"
                    className={cn(BUTTON, "inline-block md:hidden")}
                  >
                    Open the PDF
                  </a>
                </>
              )}
              {preview && !preview.url && (
                <pre className="max-h-[60vh] overflow-auto text-[12px] whitespace-pre-wrap text-[var(--tx-secondary)]">
                  {preview.text || "The document cannot be shown here."}
                </pre>
              )}
            </div>
            {chosen?.item === item ? (
              // Back comes first, where the tapped button was: a double tap decides nothing.
              <div key="confirm" className="flex flex-col gap-2">
                <button
                  type="button"
                  className={BUTTON}
                  onClick={() => setChosen(null)}
                >
                  Back
                </button>
                <p
                  role="status"
                  className="mt-2 text-[14px] text-[var(--tx-pure)]"
                >
                  {chosen.client
                    ? `File it on ${chosen.client.full_name}'s card?`
                    : "Remove it from the queue? It is not filed anywhere."}
                </p>
                <button
                  type="button"
                  className={cn(BUTTON, "font-semibold")}
                  onClick={() => void confirm(chosen)}
                >
                  {chosen.client ? "Yes, file it" : "Yes, remove it"}
                </button>
              </div>
            ) : (
              <div key="choose" className="flex flex-col gap-2">
                <p className="text-[13px] text-[var(--tx-secondary)]">
                  Whose document is it?
                </p>
                {item.clients.map((client) => (
                  <button
                    key={client.client_id}
                    type="button"
                    className={BUTTON}
                    onClick={() => setChosen({ item, client })}
                  >
                    <span className="block font-semibold">
                      {client.full_name}
                    </span>
                    <span className="block text-[12px] text-[var(--tx-secondary)]">
                      {[client.phone, client.nationality]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </button>
                ))}
                <button
                  type="button"
                  className={BUTTON}
                  onClick={() => open(item.proposal_id)}
                >
                  Someone else
                </button>
                <button
                  type="button"
                  className={BUTTON}
                  onClick={() => setChosen({ item, client: null })}
                >
                  Not a client document
                </button>
                <button
                  type="button"
                  className={cn(
                    "min-h-11 px-4 text-left text-[13px] text-[var(--tx-secondary)] underline",
                    FOCUS,
                  )}
                  onClick={() => skip(item)}
                >
                  Skip for now
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
