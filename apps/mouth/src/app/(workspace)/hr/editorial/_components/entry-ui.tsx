import React from "react";
import { Lock } from "lucide-react";
import { Money } from "@balizero/core";
import type { EditorialEntry } from "@/lib/api/hr/editorial";
import { entryBonus, entryStatusView } from "@/lib/hr/editorial-format";

export const CARD: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

export const FIELD: React.CSSProperties = {
  background: "var(--bz-surface)",
  borderColor: "var(--bz-border)",
  color: "var(--bz-text-1)",
};

export const BTN_PRIMARY =
  "rounded-xl bg-[var(--bz-accent)] px-4 py-2 text-sm font-semibold text-[var(--bz-on-warm)] disabled:opacity-50";

export const BTN_SECONDARY =
  "rounded-xl border border-[var(--bz-border)] px-4 py-2 text-sm font-medium text-[var(--bz-text-1)] disabled:opacity-50";

export function EntryStatusPill({ entry }: { entry: EditorialEntry }) {
  const { label, tone } = entryStatusView(entry);
  return (
    <span
      className="inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold"
      style={{
        background: `color-mix(in srgb, ${tone} 14%, transparent)`,
        color: tone,
      }}
    >
      {label}
    </span>
  );
}

export function EntryBonus({ entry }: { entry: EditorialEntry }) {
  const bonus = entryBonus(entry);
  if (!bonus) return <span>—</span>;
  return (
    <Money
      value={bonus.amount}
      className={bonus.voided ? "line-through opacity-60" : undefined}
    />
  );
}

export function ProofLink({
  href,
  label = "Open →",
}: {
  href: string;
  label?: string;
}) {
  if (!/^https?:\/\//i.test(href)) return <span>—</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="whitespace-nowrap underline-offset-2 hover:underline"
    >
      {label}
    </a>
  );
}

interface ActionProps {
  entry: EditorialEntry;
  /** The signed-in contributor wrote this entry. */
  owned: boolean;
  confirming: boolean;
  busy: boolean;
  onEdit: (entry: EditorialEntry) => void;
  onAskDelete: (id: string | null) => void;
  onDelete: (entry: EditorialEntry) => void;
}

export function EntryActions({
  entry,
  owned,
  confirming,
  busy,
  onEdit,
  onAskDelete,
  onDelete,
}: ActionProps) {
  if (entry.status !== "pending") {
    return (
      <span className="inline-flex items-center gap-1 text-[var(--bz-text-2)]">
        <Lock size={12} aria-hidden="true" />
        Locked
      </span>
    );
  }
  if (!owned) return <span>—</span>;
  const link = "font-medium underline-offset-2 hover:underline";
  if (confirming) {
    return (
      <span className="inline-flex gap-2 whitespace-nowrap">
        <button
          type="button"
          disabled={busy}
          className={`${link} text-[var(--state-danger)]`}
          onClick={() => onDelete(entry)}
        >
          Yes, delete
        </button>
        <button
          type="button"
          className={link}
          onClick={() => onAskDelete(null)}
        >
          Keep
        </button>
      </span>
    );
  }
  return (
    <span className="inline-flex gap-2 whitespace-nowrap">
      <button type="button" className={link} onClick={() => onEdit(entry)}>
        Edit
      </button>
      <span aria-hidden="true">·</span>
      <button
        type="button"
        className={link}
        onClick={() => onAskDelete(entry.id)}
      >
        Delete
      </button>
    </span>
  );
}
