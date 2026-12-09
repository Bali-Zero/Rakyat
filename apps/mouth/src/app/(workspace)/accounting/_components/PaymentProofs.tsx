"use client";

/**
 * The payment proofs the team posted in the three payment groups, as they arrived: who sent it,
 * which group, when, the message sent with it and the file. Nothing is read from the file and
 * nothing here marks anything paid. A proof not attached stays under "Proofs to attach" until it is.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { Money } from "@balizero/core";
import { logger } from "@/lib/logger";
import { FILE_MISSING, ProofViewer, useProofFile } from "./ProofViewer";

export interface ProofRow {
  id: number;
  group: string;
  sender: string | null;
  posted_at: string;
  caption: { text: string; with_file: boolean; seconds: number }[];
  has_file: boolean;
  file_type: "image" | "pdf";
  link: {
    invoice: { number: string | null; client: string | null } | null;
    transfer: { day: string; amount_idr: number; account: string } | null;
  } | null;
}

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

function ProofCard({ row }: { row: ProofRow }) {
  const [open, setOpen] = useState(false);
  const who = row.sender ?? NO_SENDER;
  const withFile = row.caption.filter((c) => c.with_file);
  const others = row.caption.filter((c) => !c.with_file);
  const link = row.link;
  return (
    <li className="flex gap-3 rounded-lg border bg-[var(--bz-card)] p-3" data-testid="payment-proof">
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
          <p className="text-[var(--bz-text-2)]">
            {link.invoice && `Attached to invoice ${link.invoice.number ?? ""}${link.invoice.client ? ` (${link.invoice.client})` : ""}. `}
            {link.transfer && (
              <>
                Attached to the bank transfer of {link.transfer.day}, <Money value={link.transfer.amount_idr} />, {link.transfer.account}.
              </>
            )}
          </p>
        )}
      </div>
      {open && <ProofViewer id={row.id} isPdf={row.file_type === "pdf"} who={who} onClose={() => setOpen(false)} />}
    </li>
  );
}

type Load = { status: "loading" | "failed" } | { status: "ok"; rows: ProofRow[] };

function useProofs(state: "to_link" | "linked", wanted: boolean) {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const request = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++request.current;
    setLoad({ status: "loading" });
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
  const [shown, setShown] = useState(PAGE);
  const [attachedOpen, setAttachedOpen] = useState(false);
  const attached = useProofs("linked", attachedOpen);
  const rows = load.status === "ok" ? load.rows : [];
  return (
    <section className="mb-4 space-y-3" aria-label="Payment proofs" data-testid="payment-proofs">
      <h2 className="text-base font-semibold">
        Proofs to attach{load.status === "ok" ? ` (${rows.length})` : ""}
      </h2>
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
      <ul className="space-y-2">
        {rows.slice(0, shown).map((r) => (
          <ProofCard key={r.id} row={r} />
        ))}
      </ul>
      {rows.length > shown && (
        <Button variant="outline" size="sm" className="max-sm:min-h-11" onClick={() => setShown((n) => n + 20)}>
          Show more ({rows.length - shown} left)
        </Button>
      )}
      <details onToggle={(e) => setAttachedOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer text-sm font-semibold max-sm:min-h-11">Attached</summary>
        {attached.load.status === "loading" && <p className="text-sm text-[var(--bz-text-2)]">Getting the attached proofs…</p>}
        {attached.load.status === "failed" && <p className="text-sm">The attached proofs could not be loaded.</p>}
        {attached.load.status === "ok" && attached.load.rows.length === 0 && (
          <p className="text-sm text-[var(--bz-text-2)]">No proof is attached yet.</p>
        )}
        {attached.load.status === "ok" && (
          <ul className="mt-2 space-y-2">
            {attached.load.rows.map((r) => (
              <ProofCard key={r.id} row={r} />
            ))}
          </ul>
        )}
      </details>
    </section>
  );
}
