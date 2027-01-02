"use client";

/**
 * One waiting document at a time: the page itself, why it waits, and one button per possible
 * client. The server picks the documents and writes the reason (GET /api/intake/review/ready);
 * the decision goes through the same claim, approve and reject as the full editor below. When
 * the list does not answer, this renders nothing and the page is what it was.
 *
 * Filing is final, so a tap is confirmed, then sent, and the next document comes only after the
 * answer. A document that was not filed stays here with the reason above it. The claim taken to
 * send it is never released from here: it ends on its own after 15 minutes, and a release could
 * take the document away from another tab or person.
 */

import {
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { logger } from "@/lib/logger";
import { cn } from "@/lib/utils";
import { FOCUS, Notice } from "@/components/workspace/r19";

import { classifyResolvedDecideError } from "./decide-error";

/** Same budget as the full editor: two deliveries with one retry each. */
const APPROVE_TIMEOUT_MS = 280_000;
const PAGE = 50;
/** "Yes" takes a tap only after it was on the screen this long: a double tap decides nothing. */
export const YES_AFTER_MS = 700;

interface ReadyClient {
  client_id: number;
  full_name: string | null;
  phone?: string | null;
  nationality?: string | null;
}

interface ReadyItem {
  proposal_id: number;
  doc_type: string | null;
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

/** `now`: it still waits here, another person holds it, or it left the queue. */
interface Problem {
  id: number;
  text: string;
  now: "here" | "held" | "decided";
}

const BUTTON = cn(
  "min-h-11 rounded-md border border-[var(--bz-border)] px-4 py-2 text-left text-[14px]",
  "text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]",
  FOCUS,
);

function docName(item: ReadyItem): string {
  return (item.doc_type || "document").replace(/_/g, " ");
}

/** Two cards can have one name: then the card number tells them apart. */
function cardName(client: ReadyClient, { clients }: ReadyItem): string {
  const label = (c: ReadyClient) =>
    c.full_name?.replace(/\s+/g, " ").trim() || "Client without a name";
  const name = label(client);
  const twin = clients.some(
    (c) => c.client_id !== client.client_id && label(c) === name,
  );
  return twin ? `${name} (card ${client.client_id})` : name;
}

async function loadText(proposalId: number): Promise<Preview> {
  try {
    const detail = await api.get<{ ocr_pages?: Array<{ text: string }> }>(
      `/api/intake/review/${proposalId}`,
    );
    return { text: (detail.ocr_pages ?? []).map((p) => p.text).join("\n\n") };
  } catch {
    return { text: "" };
  }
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
  return loadText(proposalId);
}

/** What to tell the reviewer, or null when the document is where they sent it. */
async function send({ item, client }: Decision): Promise<Problem | null> {
  const id = item.proposal_id;
  const base = `/api/intake/review/${id}`;
  const not = client ? "not filed" : "not removed";
  const say = (text: string, now: Problem["now"]): Problem => ({
    id,
    text: `${docName(item)}${client ? ` for ${cardName(client, item)}` : ""}: ${text}`,
    now,
  });
  let token = "";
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
      return say("not filed, because filing is switched off.", "here");
    if (res.outcome !== "committed")
      return say('not filed. Try another card, or "Someone else".', "here");
    if (res.status !== "routed")
      return say(
        "saved, but NOT delivered to Kita. Tell the tech team; do not file it again.",
        "decided",
      );
    return null;
  } catch (e) {
    const message = e instanceof Error ? e.message : String(e);
    const status = /not claimable \(status=(\w+)/i.exec(message)?.[1];
    if (status === "review_claimed")
      return say("another person has it open.", "held");
    if (status === "review_pending")
      return say(
        `${not}: another person was just closing it. You can try again.`,
        "here",
      );
    if (status || classifyResolvedDecideError(message))
      return say(
        "it no longer waits: you or someone else decided it, or a newer reading replaced it. If you filed it, check in Kita that it arrived.",
        "decided",
      );
    logger.error(
      "quick review decision failed",
      { component: "QuickReview" },
      e instanceof Error ? e : new Error(message),
    );
    if (e instanceof ApiError && e.code?.startsWith("kitas_holder_"))
      return say(`not filed. ${e.detail ?? ""}`.trim(), "here");
    if (e instanceof ApiError && e.status >= 400 && e.status < 500)
      return say(`${not}, the server refused it. You can try again.`, "here");
    if (!token || !client)
      return say(
        "no clear answer from the server. Try again: if it was already done, this page will say so.",
        "here",
      );
    return say(
      "no clear answer from the server. Look for it on the client's card in Kita; if it is not there, try again.",
      "here",
    );
  }
}

function YesButton({
  onClick,
  children,
}: {
  onClick: () => void;
  children: ReactNode;
}) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setReady(true), YES_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <button
      type="button"
      disabled={!ready}
      className={cn(BUTTON, "font-semibold disabled:opacity-50")}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

const REPLACED = "The document that was here is no longer in this list.";

export function QuickReview({
  inEditor,
  onOpen,
  onDecided,
  onBusy,
}: {
  /** The document the full editor shows or opens: meanwhile only the notices stay here. */
  inEditor: number | null;
  /** Opens the full editor on a document. */
  onOpen: (proposalId: number) => void;
  onDecided: (proposalId: number) => void;
  /** A decision is on its way: nothing else on the page may claim a document. */
  onBusy: (busy: boolean) => void;
}) {
  const [items, setItems] = useState<ReadyItem[]>([]);
  const [total, setTotal] = useState(0);
  const [previews, setPreviews] = useState<Record<number, Preview>>({});
  const [chosen, setChosen] = useState<Decision | null>(null);
  const [sending, setSending] = useState<Decision | null>(null);
  const [problems, setProblems] = useState<Problem[]>([]);
  // What the last decision did, until the next one starts.
  const [done, setDone] = useState<string | null>(null);
  // The editor was open on one of these: what it decided is known after the next read.
  const [stale, setStale] = useState(false);
  const busy = useRef(false);
  const reading = useRef(0);
  const skipped = useRef(new Set<number>());
  const asked = useRef(new Set<number>());
  const urls = useRef<string[] | null>([]);
  const section = useRef<HTMLElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const moveFocus = useRef(false);
  const heading = useRef<HTMLDivElement>(null);
  const shown = useRef<number>(undefined);
  // The document a person may be about to decide: none from a decision to the next document.
  const front = useRef<number>(undefined);
  const newest = useRef<HTMLDivElement>(null);
  const noticesShown = useRef(0);
  const editorOpen = inEditor !== null;

  const forget = useCallback(
    (id: number) => setProblems((prev) => prev.filter((p) => p.id !== id)),
    [],
  );

  const load = useCallback(async () => {
    const mine = ++reading.current;
    try {
      const page = await api.get<{ items: ReadyItem[]; total: number }>(
        `/api/intake/review/ready?limit=${PAGE}`,
      );
      // A newer read, or a decision, makes this answer old.
      if (mine !== reading.current) return;
      const last = (i: ReadyItem) => skipped.current.has(i.proposal_id);
      const order = [
        ...page.items.filter((i) => !last(i)),
        ...page.items.filter(last),
      ];
      // Somebody else settled the document on the screen: the one that takes its place can offer
      // the same clients, so it is brought into view and nothing asked about the old one stays.
      const here = front.current;
      if (here !== undefined && !order.some((i) => i.proposal_id === here)) {
        moveFocus.current = true;
        setChosen(null);
        setDone((prev) =>
          prev?.endsWith(REPLACED)
            ? prev
            : [prev, REPLACED].filter(Boolean).join(" "),
        );
      }
      // The document being read stays in front while it still waits.
      setItems((prev) => {
        const now = order.find((i) => i.proposal_id === prev[0]?.proposal_id);
        return now ? [now, ...order.filter((i) => i !== now)] : order;
      });
      setTotal(page.total);
    } catch (e) {
      logger.warn("quick review list not available", {
        component: "QuickReview",
        metadata: { error: String(e) },
      });
    } finally {
      if (mine === reading.current) setStale(false);
    }
  }, []);

  // Read at the start, and again when the editor closes: it may have decided one of these.
  // A question left open when the editor came up is not asked again behind it.
  useEffect(() => {
    if (editorOpen) {
      // A read that is still on its way does not know what the editor will decide.
      reading.current++;
      setChosen(null);
      setDone(null);
      setStale(true);
    } else void load();
  }, [editorOpen, load]);

  // What the editor does to a document makes an older notice about it wrong.
  useEffect(() => {
    if (inEditor !== null) forget(inEditor);
  }, [inEditor, forget]);

  useEffect(() => {
    const made = urls.current ?? [];
    urls.current = made;
    return () => {
      urls.current = null;
      made.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  useEffect(() => {
    if (!sending) return;
    const stay = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", stay);
    return () => window.removeEventListener("beforeunload", stay);
  }, [sending]);

  const item = editorOpen || stale ? undefined : items[0];

  // The buttons that were used are gone: a keyboard goes on from the new ones. Before the page is
  // drawn: a preview that arrives in between would leave the next document without the scroll.
  useLayoutEffect(() => {
    const next = item?.proposal_id;
    const moved = next !== shown.current;
    shown.current = next;
    front.current = next;
    if (!moveFocus.current) return;
    moveFocus.current = false;
    (panel.current ?? section.current)?.focus({ preventScroll: true });
    // On a phone the buttons just used are far below the top of the next document, and two in a
    // row can offer the same clients: without this the screen looks as it was.
    if (moved) heading.current?.scrollIntoView?.({ block: "start" });
  });

  // On a phone the notices are above the buttons just used, out of sight.
  useEffect(() => {
    if (problems.length > noticesShown.current)
      newest.current?.scrollIntoView?.({ block: "nearest" });
    noticesShown.current = problems.length;
  }, [problems]);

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

  const choose = (decision: Decision | null) => {
    moveFocus.current = true;
    setDone(null);
    setChosen(decision);
  };

  const confirm = async (decision: Decision) => {
    if (busy.current) return;
    busy.current = true;
    onBusy(true);
    reading.current++;
    const id = decision.item.proposal_id;
    forget(id);
    choose(null);
    setSending(decision);
    const problem = await send(decision);
    moveFocus.current = true;
    setSending(null);
    if (problem) setProblems((prev) => [...prev, problem]);
    else
      setDone(
        decision.client
          ? `Done: the ${docName(decision.item)} is on ${cardName(decision.client, decision.item)}'s card.`
          : `Done: the ${docName(decision.item)} is out of the queue.`,
      );
    busy.current = false;
    onBusy(false);
    if (problem?.now === "here") return;
    front.current = undefined;
    setItems((prev) => prev.filter((i) => i.proposal_id !== id));
    setTotal((t) => Math.max(0, t - 1));
    if (problem?.now !== "held") onDecided(id);
    void load();
  };

  const skip = (item: ReadyItem) => {
    moveFocus.current = true;
    setDone(null);
    skipped.current.add(item.proposal_id);
    setItems((prev) => [
      ...prev.filter((i) => i.proposal_id !== item.proposal_id),
      item,
    ]);
  };

  const open = (id: number) => {
    setChosen(null);
    forget(id);
    onOpen(id);
  };

  if (!item && !done && problems.length === 0) return null;
  const preview = item && previews[item.proposal_id];

  return (
    <section
      ref={section}
      tabIndex={-1}
      aria-label="Quick review"
      className="mb-8 rounded-lg border border-[var(--bz-border)] p-4 outline-none"
      style={{ background: "var(--bz-card, var(--bz-surface))" }}
    >
      {problems.map((problem) => (
        // The last one drawn is the newest. The margin keeps it clear of the top bar.
        <div key={problem.id} ref={newest} className="scroll-mt-20">
          <Notice
            tone="wait"
            role="alert"
            className="mb-3 border-[var(--state-warning)] text-[var(--state-warning)]"
          >
            {problem.text}{" "}
            <button
              type="button"
              onClick={() => {
                moveFocus.current = true;
                forget(problem.id);
              }}
              className={cn("min-h-11 px-2 font-semibold underline", FOCUS)}
            >
              Close
            </button>
          </Notice>
        </div>
      ))}
      <div ref={heading} className="scroll-mt-20">
        <div aria-live="polite">
          {done && (
            <p className="mb-3 text-[14px] font-semibold text-[var(--state-success)]">
              {done} {item && "This is the next one."}
            </p>
          )}
        </div>
        {item && (
          <>
            <p className="text-[12px] text-[var(--tx-secondary)]">
              {total === 1 ? "1 document" : `${total} documents`} to settle
            </p>
            <h2
              id="quick-review-title"
              className="mt-1 text-[17px] font-semibold text-[var(--tx-pure)] first-letter:uppercase"
            >
              {docName(item)}
            </h2>
          </>
        )}
      </div>
      {item && (
        <div key={item.proposal_id}>
          <p
            id="quick-review-why"
            className="mt-1 text-[14px] text-[var(--tx-pure)]"
          >
            {item.why}
          </p>
          <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <div className="min-h-40 min-w-0">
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
                  onError={() =>
                    void loadText(item.proposal_id).then((text) =>
                      setPreviews((prev) => ({
                        ...prev,
                        [item.proposal_id]: text,
                      })),
                    )
                  }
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
                <pre className="max-h-[60vh] overflow-auto text-[12px] break-words whitespace-pre-wrap text-[var(--tx-secondary)]">
                  {preview.text || "The document cannot be shown here."}
                </pre>
              )}
            </div>
            {sending ? (
              <p role="status" className="text-[14px] text-[var(--tx-pure)]">
                {sending.client
                  ? `Filing it on ${cardName(sending.client, sending.item)}'s card…`
                  : "Removing it from the queue…"}
              </p>
            ) : chosen?.item.proposal_id === item.proposal_id ? (
              <div
                key="confirm"
                ref={panel}
                tabIndex={-1}
                className="flex min-w-0 flex-col gap-2 outline-none"
              >
                <button
                  type="button"
                  className={BUTTON}
                  onClick={() => choose(null)}
                >
                  Back
                </button>
                <p
                  role="status"
                  className="mt-2 text-[14px] text-[var(--tx-pure)]"
                >
                  {chosen.client
                    ? `File this ${docName(chosen.item)} on ${cardName(chosen.client, chosen.item)}'s card?`
                    : `Remove this ${docName(chosen.item)} from the queue? It is not filed anywhere.`}
                </p>
                <YesButton onClick={() => void confirm(chosen)}>
                  {chosen.client ? "Yes, file it" : "Yes, remove it"}
                </YesButton>
              </div>
            ) : (
              <div
                key="choose"
                ref={panel}
                tabIndex={-1}
                role="group"
                aria-labelledby="quick-review-title quick-review-why"
                className="flex min-w-0 flex-col gap-2 outline-none"
              >
                <p className="text-[13px] text-[var(--tx-secondary)]">
                  Whose document is it?
                </p>
                {item.clients.map((client) => (
                  <button
                    key={client.client_id}
                    type="button"
                    className={BUTTON}
                    onClick={() => choose({ item, client })}
                  >
                    <span className="block font-semibold">
                      {cardName(client, item)}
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
                  onClick={() => choose({ item, client: null })}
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
