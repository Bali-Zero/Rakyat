"use client";

/**
 * One payment proof, opened. The bytes come from the accounting route with her own session and are
 * shown from an object URL, so no storage address ever reaches the page. A proof whose file is not
 * stored yet says so; the row stays in the list. The browser blocks a page frame on a blob address
 * here, so a PDF opens in its own tab from a link.
 */

import { useEffect, useState } from "react";
import { FileText, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { useDialogFocus } from "./useDialogFocus";
import { ProofAttachPicker, type AttachTarget, type Side } from "./ProofAttachPicker";
import { PROOF_ATTACH_NOTE } from "./accountingMessages";

export type ProofFileState =
  | { status: "loading"; url: null }
  | { status: "missing"; url: null }
  | { status: "ready"; url: string };

/** The proof's file as an object URL, for as long as the caller wants it. */
export function useProofFile(id: number, wanted: boolean): ProofFileState {
  const [state, setState] = useState<ProofFileState>({ status: "loading", url: null });
  useEffect(() => {
    if (!wanted) return;
    let alive = true;
    let url: string | null = null;
    const headers: Record<string, string> = {};
    const csrf = api.getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
    const token = api.getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    setState({ status: "loading", url: null });
    fetch(`${api.getBaseUrl()}/api/crm/accounting/payment-proofs/${id}/file`, {
      headers,
      credentials: "include",
    })
      .then(async (resp) => {
        if (!resp.ok) throw new Error("not available");
        const made = URL.createObjectURL(await resp.blob());
        // Answered after the cleanup ran: nobody will show it, so release it here, not never.
        if (!alive) {
          URL.revokeObjectURL(made);
          return;
        }
        url = made;
        setState({ status: "ready", url });
      })
      .catch(() => {
        if (alive) setState({ status: "missing", url: null });
      });
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, wanted]);
  return state;
}

export const FILE_MISSING = "File not available yet";

/** What the opened proof offers: attach it by hand (evidence only). Absent when both places are taken. */
export interface ViewerAttach {
  postedAt: string;
  suggestedAmountIdr?: number | null;
  hasFile: boolean;
  sides: Side[];
  busy: boolean;
  startOpen: boolean;
  refused: string | null;
  onPick: (target: AttachTarget) => void;
}

export function ProofViewer({
  id,
  isPdf,
  who,
  onClose,
  attach,
}: {
  attach?: ViewerAttach;
  id: number;
  isPdf: boolean;
  /** Who sent it, in her words, for the dialog's name. */
  who: string;
  onClose: () => void;
}) {
  const file = useProofFile(id, true);
  const [picking, setPicking] = useState(attach?.startOpen ?? false);
  const box = useDialogFocus(true);
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label={`Payment proof from ${who}`}
        tabIndex={-1}
        className="relative max-h-[90vh] w-full max-w-3xl overflow-auto rounded-lg border bg-[var(--bz-card)] p-4"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
        }}
      >
        <Button
          variant="ghost"
          size="sm"
          className="absolute right-2 top-2 max-sm:min-h-11 max-sm:min-w-11"
          aria-label="Close"
          onClick={onClose}
        >
          <X className="h-4 w-4" />
        </Button>
        <div className="flex min-h-40 items-center justify-center pt-6">
          {file.status === "loading" ? (
            <Loader2 className="h-5 w-5 animate-spin text-[var(--bz-text-2)]" aria-label="Loading the file" />
          ) : file.status === "missing" ? (
            <p className="text-sm text-[var(--bz-text-2)]">{FILE_MISSING}</p>
          ) : isPdf ? (
            <a
              href={file.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 text-sm font-semibold underline max-sm:min-h-11"
            >
              <FileText className="h-4 w-4" /> Open the PDF in a new tab
            </a>
          ) : (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={file.url} alt="Payment proof" className="max-h-[75vh] max-w-full object-contain" />
          )}
        </div>
        {attach && (
          <div className="mt-3 space-y-2 border-t pt-3">
            <p className="text-sm text-[var(--bz-text-2)]">{PROOF_ATTACH_NOTE}</p>
            {picking ? (
              <ProofAttachPicker postedAt={attach.postedAt} suggestedAmountIdr={attach.suggestedAmountIdr} hasFile={attach.hasFile} sides={attach.sides} busy={attach.busy} onPick={attach.onPick} />
            ) : (
              <Button size="sm" className="max-sm:min-h-11" onClick={() => setPicking(true)}>
                Attach to…
              </Button>
            )}
            {attach.refused && (
              <p role="alert" className="text-sm">
                {attach.refused}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
