"use client";

/**
 * The payment proofs the team posted in the three payment groups, as they arrived: who sent it,
 * which group, when, the message sent with it and the file. A proof may carry one suggested amount,
 * used only by the bank transfer search; nothing here marks anything paid. A proof not attached stays
 * under "Proofs to attach" until it is.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { Money } from "@balizero/core";
import { logger } from "@/lib/logger";
import { FILE_MISSING, ProofViewer, useProofFile } from "./ProofViewer";
import type { AttachTarget, Side } from "./ProofAttachPicker";
import { PROOF_BACK, PROOF_DONE, proofMessage } from "./accountingMessages";

export interface ProofRow {
  id: number;
  group: string;
  sender: string | null;
  posted_at: string;
  caption: { text: string; with_file: boolean; seconds: number }[];
  has_file: boolean;
  file_type: "image" | "pdf";
  version: number;
  suggested_amount_idr?: number | null;
  link: {
    invoice: { number: string | null; client: string | null } | null;
    transfer: { day: string; amount_idr: number; account: string } | null;
  } | null;
}

export interface ProofActions {
  busy: boolean;
  /** Resolves to a sentence when the attach was refused, null when it was done. */
  attach: (row: ProofRow, target: AttachTarget) => Promise<string | null>;
  undo: (row: ProofRow, side: Side) => Promise<string | null>;
}

const BASE = "/api/crm/accounting/payment-proofs";
const PAGE = 5;
const WHEN = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Makassar",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});
const NO_SENDER = "Sender not shown";

function Thumb({ row, who, onOpen }: { row: ProofRow; who: string; onOpen: () => void }) {
  const image = row.has_file && row.file_type === "image";
  const file = useProofFile(row.id, image);
  const tile = "flex h-24 w-24 shrink-0 items-center justify-center rounded border text-center text-xs text-[var(--bz-text-2)]";
  if (!row.has_file || (image && file.status === "missing")) return <div className={tile}>{FILE_MISSING}</div>;
  if (row.file_type === "pdf")
    return (
      <button type="button" className={`${tile} flex-col gap-1 max-sm:min-h-11`} onClick={onOpen} aria-label={`Open the PDF from ${who}`}>
        <FileText className="h-5 w-5" /> PDF
      </button>
    );
  if (file.status !== "ready") return <div className={tile}>…</div>;
  return (
    <button type="button" className="shrink-0 max-sm:min-h-11" onClick={onOpen} aria-label={`Enlarge the proof from ${who}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={file.url} alt={`Payment proof from ${who}`} className="h-24 w-24 rounded border object-cover" />
    </button>
  );
}

function ProofCard({ row, actions }: { row: ProofRow; actions?: ProofActions }) {
  const [open, setOpen] = useState(false);
  const [picking, setPicking] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const open_ = (pick: boolean) => {
    setRefused(null);
    setPicking(pick);
    setOpen(true);
  };
  const who = row.sender ?? NO_SENDER;
  const withFile = row.caption.filter((c) => c.with_file);
  const others = row.caption.filter((c) => !c.with_file);
  const link = row.link;
  // No actions = a read-only post (the other posts): no attach, no undo.
  const sides: Side[] = !actions ? [] : [...(link?.invoice ? [] : (["invoice"] as const)), ...(link?.transfer ? [] : (["bank_txn"] as const))];
  return (
    <li className="flex gap-3 rounded-lg border bg-[var(--bz-card)] p-3" data-testid="payment-proof" data-proof-id={row.id} tabIndex={-1}>
      <Thumb row={row} who={who} onOpen={() => setOpen(true)} />
      <div className="min-w-0 space-y-1 text-sm">
        <p className="font-semibold">{who}</p>
        <p className="text-[var(--bz-text-2)]">
          {row.group} · {WHEN.format(new Date(row.posted_at))}
        </p>
        {withFile.map((c, i) => (
          <p key={i} className="whitespace-pre-wrap break-words">{c.text}</p>
        ))}
        {others.length > 0 && (
          <div className="text-[var(--bz-text-2)]">
            <p className="text-xs">Other messages from the same person within 3 minutes</p>
            {others.map((c, i) => (
              <p key={i} className="whitespace-pre-wrap break-words">{c.text}</p>
            ))}
          </div>
        )}
        {link && (
          <p className="text-[var(--bz-text-2)]" data-testid="proof-attached-to">
            {link.invoice && `Attached to invoice ${link.invoice.number ?? ""}${link.invoice.client ? ` (${link.invoice.client})` : ""}. `}
            {link.transfer && (
              <>
                Attached to the bank transfer of {link.transfer.day}, <Money value={link.transfer.amount_idr} />, {link.transfer.account}.
              </>
            )}
          </p>
        )}
        <div className="flex flex-wrap gap-2 pt-1">
          {sides.length > 0 && (
            <Button size="sm" className="max-sm:min-h-11" onClick={() => open_(true)}>
              Attach to…
            </Button>
          )}
          {(["invoice", "bank_txn"] as const)
            .filter((s) => actions && (s === "invoice" ? link?.invoice : link?.transfer))
            .map((s) => (
              <Button
                key={s}
                size="sm"
                variant="outline"
                className="max-sm:min-h-11"
                disabled={actions?.busy}
                onClick={async () => setRefused((await actions?.undo(row, s)) ?? null)}
              >
                {link?.invoice && link?.transfer ? (s === "invoice" ? "Undo invoice" : "Undo bank transfer") : "Undo"}
              </Button>
            ))}
        </div>
        {refused && (
          <p role="alert" className="text-sm">
            {refused}
          </p>
        )}
      </div>
      {open && (
        <ProofViewer
          id={row.id}
          isPdf={row.file_type === "pdf"}
          who={who}
          onClose={() => setOpen(false)}
          attach={
            sides.length > 0
              ? {
                  postedAt: row.posted_at,
                  suggestedAmountIdr: row.suggested_amount_idr,
                  hasFile: row.has_file,
                  sides,
                  busy: actions?.busy ?? false,
                  startOpen: picking,
                  refused,
                  onPick: async (target) => {
                    const sentence = (await actions?.attach(row, target)) ?? null;
                    setRefused(sentence);
                    if (!sentence) setOpen(false);
                  },
                }
              : undefined
          }
        />
      )}
    </li>
  );
}

/**
 * Which rows show, as two sets. P = the pinned ids (acted on in this mount): always visible, wherever
 * they sit, and outside the page counter. U = the rows not in P, in server order: only U[0:k] show.
 * `left` counts U beyond k, and `nextFocusId` is U[k], the first unpinned card the next "Show more"
 * reveals. A pinned id that is not in `rows` is ignored. Rows keep server order.
 */
export function selectVisible(rows: ProofRow[], pinned: ReadonlySet<number>, k: number) {
  const visible: ProofRow[] = [];
  let unpinned = 0;
  let nextFocusId: number | null = null;
  for (const r of rows) {
    if (pinned.has(r.id)) visible.push(r);
    else {
      if (unpinned < k) visible.push(r);
      else if (nextFocusId === null) nextFocusId = r.id;
      unpinned++;
    }
  }
  return { visible, left: Math.max(0, unpinned - k), nextFocusId };
}

/**
 * Five unpinned cards at first, twenty more per "Show more": each card fetches its file, so the rest
 * waits. A proof in `pinned` stays visible wherever it sits, so its Undo and its remaining attach
 * action never fall behind the pagination, and it is not counted in the page. "Show more" moves focus
 * to the first card it reveals, because the button itself goes away when the last cards appear.
 */
function usePaged(rows: ProofRow[], pinned: ReadonlySet<number>) {
  const [shown, setShown] = useState(PAGE);
  const list = useRef<HTMLUListElement>(null);
  const focusId = useRef<number | null>(null);
  const { visible, left, nextFocusId } = selectVisible(rows, pinned, shown);
  const more = () => {
    focusId.current = nextFocusId;
    setShown((n) => n + 20);
  };
  useEffect(() => {
    if (focusId.current === null) return;
    const card = list.current?.querySelector<HTMLElement>(`[data-proof-id="${focusId.current}"]`);
    // A press while the list is still mounting runs this effect once before the new cards are there.
    if (!card) return;
    card.focus();
    focusId.current = null;
  }, [shown]);
  return { visible, left, list, more };
}

function ShowMore({ left, onClick, className }: { left: number; onClick: () => void; className: string }) {
  if (left <= 0) return null;
  return (
    <Button variant="outline" size="sm" className={className} onClick={onClick}>
      Show more ({left} left)
    </Button>
  );
}

/** A read-only or attached list. */
function ProofList({ rows, actions, pinned }: { rows: ProofRow[]; actions?: ProofActions; pinned: ReadonlySet<number> }) {
  const { visible, left, list, more } = usePaged(rows, pinned);
  return (
    <>
      <ul ref={list} className="mt-2 space-y-2">
        {visible.map((r) => (
          <ProofCard key={r.id} row={r} actions={actions} />
        ))}
      </ul>
      <ShowMore left={left} onClick={more} className="mt-2 max-sm:min-h-11" />
    </>
  );
}

type Load = { status: "loading" | "failed" } | { status: "ok"; rows: ProofRow[] };

function useProofs(state: "to_link" | "linked" | "other", wanted: boolean) {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const request = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++request.current;
    setLoad((was) => (was.status === "ok" ? was : { status: "loading" }));
    try {
      const rows = await api.get<ProofRow[]>(`/api/crm/accounting/payment-proofs?state=${state}`);
      if (request.current === mine) setLoad(Array.isArray(rows) ? { status: "ok", rows } : { status: "failed" });
    } catch (err) {
      logger.error("accounting payment proofs load failed", {}, err as Error);
      if (request.current === mine) setLoad({ status: "failed" });
    }
  }, [state]);
  useEffect(() => {
    if (wanted) void reload();
  }, [wanted, reload]);
  return { load, reload };
}

export function PaymentProofs() {
  const { load, reload } = useProofs("to_link", true);
  const [pinned, setPinned] = useState<ReadonlySet<number>>(new Set());
  const [attachedOpen, setAttachedOpen] = useState(false);
  const attached = useProofs("linked", attachedOpen);
  const [otherOpen, setOtherOpen] = useState(false);
  const other = useProofs("other", otherOpen);
  const rows = load.status === "ok" ? load.rows : [];
  const paged = usePaged(rows, pinned);
  const [busy, setBusy] = useState(false);
  const working = useRef(false);
  const [notice, setNotice] = useState<string | null>(null);
  const refresh = async () => {
    await Promise.all([reload(), attachedOpen ? attached.reload() : Promise.resolve()]);
  };
  // One write at a time; a refused or stale attach re-reads both lists so the page shows what is true.
  const write = async (id: number, path: string, body: Record<string, unknown>, done: string, opensAttached: boolean) => {
    if (working.current) return null;
    working.current = true;
    setPinned((was) => new Set(was).add(id));
    setBusy(true);
    setNotice(null);
    try {
      await api.post(path, body);
      if (opensAttached && !attachedOpen) setAttachedOpen(true);
      await refresh();
      setNotice(done);
      return null;
    } catch (err) {
      logger.error("accounting payment proof attach failed", {}, err as Error);
      if ((err as { statusCode?: unknown })?.statusCode === 409) await refresh();
      return proofMessage(err);
    } finally {
      working.current = false;
      setBusy(false);
    }
  };
  const actions: ProofActions = {
    busy,
    attach: (row, target) => write(row.id, `${BASE}/${row.id}/link`, { ...target, version: row.version }, PROOF_DONE, true),
    undo: (row, side) => write(row.id, `${BASE}/${row.id}/unlink`, { what: side, version: row.version }, PROOF_BACK, false),
  };
  return (
    <section className="mb-4 space-y-3" aria-label="Payment proofs" data-testid="payment-proofs">
      <h2 className="text-base font-semibold">
        Proofs to attach{load.status === "ok" ? ` (${rows.length})` : ""}
      </h2>
      {notice && (
        <p role="status" className="text-sm font-semibold" data-testid="proof-notice">
          {notice}
        </p>
      )}
      {load.status === "loading" && <p className="text-sm text-[var(--bz-text-2)]">Getting the payment proofs…</p>}
      {load.status === "failed" && (
        <p className="text-sm">
          The payment proofs could not be loaded.{" "}
          <Button variant="outline" size="sm" className="max-sm:min-h-11" onClick={() => void reload()}>Try again</Button>
        </p>
      )}
      {load.status === "ok" && rows.length === 0 && (
        <p className="text-sm text-[var(--bz-text-2)]">No payment proofs are waiting.</p>
      )}
      <ul ref={paged.list} className="space-y-2">
        {paged.visible.map((r) => (
          <ProofCard key={r.id} row={r} actions={actions} />
        ))}
      </ul>
      <ShowMore left={paged.left} onClick={paged.more} className="max-sm:min-h-11" />
      <details open={attachedOpen} onToggle={(e) => setAttachedOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-semibold max-sm:min-h-11">Attached</summary>
        {attached.load.status === "loading" && <p className="text-sm text-[var(--bz-text-2)]">Getting the attached proofs…</p>}
        {attached.load.status === "failed" && <p className="text-sm">The attached proofs could not be loaded.</p>}
        {attached.load.status === "ok" && attached.load.rows.length === 0 && (
          <p className="text-sm text-[var(--bz-text-2)]">No proof is attached yet.</p>
        )}
        {attached.load.status === "ok" && <ProofList rows={attached.load.rows} actions={actions} pinned={pinned} />}
      </details>
      <details open={otherOpen} onToggle={(e) => setOtherOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-semibold max-sm:min-h-11">
          Other posts in the payment groups{other.load.status === "ok" ? ` (${other.load.rows.length})` : ""}
        </summary>
        <p className="text-sm text-[var(--bz-text-2)]">Files and photos the team posted that are not payment proofs. They can be opened but not attached.</p>
        {other.load.status === "loading" && <p className="text-sm text-[var(--bz-text-2)]">Getting the other posts…</p>}
        {other.load.status === "failed" && <p className="text-sm">The other posts could not be loaded.</p>}
        {other.load.status === "ok" && other.load.rows.length === 0 && (
          <p className="text-sm text-[var(--bz-text-2)]">No other posts yet.</p>
        )}
        {other.load.status === "ok" && <ProofList rows={other.load.rows} pinned={pinned} />}
      </details>
    </section>
  );
}
