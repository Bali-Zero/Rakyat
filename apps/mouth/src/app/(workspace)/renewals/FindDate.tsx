"use client";

import { useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";

import { FIELD } from "@/components/workspace/r19";
import { api } from "@/lib/api";
import type { Renewal } from "@/lib/api/crm/crm.types";
import { cn } from "@/lib/utils";

import { ACTION, inWords, QUIET } from "./shared";

/**
 * A stay permit with no date on file. The date is written on the paper only when
 * a person presses for it: never on its own, never guessed into the field.
 */
export function FindDate({ row }: { row: Renewal }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState("");
  const [state, setState] = useState<"saving" | "saved" | "failed">();
  const visas = `/clients/${row.client_id}?tab=visas`;
  const { document_id, suggested_date } = row;

  if (document_id === null)
    return (
      <div className="flex flex-wrap gap-2">
        <Link href={visas} className={ACTION}>
          Add the permit
        </Link>
      </div>
    );

  const save = async (expiry_date: string) => {
    setState("saving");
    try {
      await api.crm.updateDocument(row.client_id, document_id, { expiry_date });
    } catch {
      setState("failed");
      return;
    }
    setState("saved");
    await queryClient.invalidateQueries({ queryKey: ["crm", "renewals"] });
  };
  const busy = state === "saving" || state === "saved";
  const paper = (
    <Link href={visas} className={QUIET}>
      Open the paper
    </Link>
  );

  return (
    <div className="text-sm">
      {suggested_date ? (
        <>
          <p className="mb-2 text-[var(--tx-pure)]">
            The file name says {inWords(suggested_date)}
          </p>
          <div className="flex flex-wrap gap-2">
            {paper}
            <button
              type="button"
              disabled={busy}
              onClick={() => void save(suggested_date)}
              className={ACTION}
            >
              Confirm {inWords(suggested_date)}
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="mb-2 text-[var(--tx-pure)]">
            Check the name on the paper first: it may be of a relative or of
            someone else. If it is not under Immigration, look in Documents.
          </p>
          <div className="flex flex-wrap items-end gap-2">
            {paper}
            <label className="text-[var(--tx-secondary)]">
              Expiry date
              <input
                type="date"
                value={typed}
                disabled={busy}
                onChange={(e) => setTyped(e.target.value)}
                className={cn(FIELD, "block h-11 w-44")}
              />
            </label>
            <button
              type="button"
              disabled={busy || !typed}
              onClick={() => void save(typed)}
              className={ACTION}
            >
              Save
            </button>
          </div>
        </>
      )}
      {state === "saved" && (
        <p role="status" className="mt-2 text-[var(--state-success)]">
          Saved.
        </p>
      )}
      {state === "failed" && (
        <p role="alert" className="mt-2 text-[var(--bz-copper-text)]">
          The date was not saved. Try again.
        </p>
      )}
    </div>
  );
}
