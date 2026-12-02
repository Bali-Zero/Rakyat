"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";

import {
  getEditorialQueue,
  listEditorialHistorical,
  type EditorialQueue,
} from "@/lib/api/hr/editorial";
import { useEditorialAccess } from "@/lib/hr/use-editorial-access";
import { EditorialArchive } from "./editorial-archive";
import { EditorialQueueView } from "./editorial-queue";

export type BonusTab = "all" | "queue" | "archive";

export function useEditorialTabs() {
  const { access } = useEditorialAccess();
  const canReview = access.can_review;
  const [tab, setTab] = useState<BonusTab>("all");
  const [queue, setQueue] = useState<EditorialQueue | null>(null);
  const [queueFailed, setQueueFailed] = useState(false);
  const [archiveTotal, setArchiveTotal] = useState<number | null>(null);

  const latestQueueRequest = useRef(0);

  const reloadQueue = useCallback(async () => {
    // Only the newest refresh may write: a slower, older answer could restore a reviewed card.
    const mine = ++latestQueueRequest.current;
    try {
      const data = await getEditorialQueue();
      if (mine !== latestQueueRequest.current) return;
      setQueue(data);
      setQueueFailed(false);
    } catch {
      if (mine !== latestQueueRequest.current) return;
      // A stale queue must not stay actionable.
      setQueue(null);
      setQueueFailed(true);
    }
  }, []);

  useEffect(() => {
    if (!canReview) return;
    void reloadQueue();
    listEditorialHistorical({ limit: 1 })
      .then((page) => setArchiveTotal(page.total))
      .catch(() => setArchiveTotal(null));
  }, [canReview, reloadQueue]);

  return {
    canReview,
    tab: canReview ? tab : ("all" as BonusTab),
    setTab,
    queue,
    queueFailed,
    reloadQueue,
    archiveTotal,
  };
}

export type EditorialTabsState = ReturnType<typeof useEditorialTabs>;

export function EditorialTabs({ state }: { state: EditorialTabsState }) {
  if (!state.canReview) return null;
  const pending = state.queue?.items.filter((i) => i.status === "pending");
  const tabs: { id: BonusTab; label: string }[] = [
    { id: "all", label: "All Bonuses" },
    {
      id: "queue",
      label: pending
        ? `Editorial Queue (${pending.length})`
        : "Editorial Queue",
    },
    {
      id: "archive",
      label:
        state.archiveTotal != null
          ? `Historical Archive (${state.archiveTotal})`
          : "Historical Archive",
    },
  ];
  return (
    <div
      role="tablist"
      aria-label="Bonus views"
      className="flex gap-5 overflow-x-auto border-b border-[var(--bz-border)]"
    >
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={state.tab === t.id}
          onClick={() => state.setTab(t.id)}
          className={`-mb-px whitespace-nowrap border-b-2 pb-2 text-sm font-medium ${
            state.tab === t.id
              ? "border-[var(--bz-accent)] text-[var(--bz-text-1)]"
              : "border-transparent text-[var(--bz-text-2)]"
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function EditorialTabPanel({
  state,
  onBooked,
}: {
  state: EditorialTabsState;
  /** A review may have written a ledger row. */
  onBooked: () => void;
}) {
  if (state.tab === "archive") return <EditorialArchive />;
  return (
    <EditorialQueueView
      queue={state.queue}
      failed={state.queueFailed}
      onRetry={() => void state.reloadQueue()}
      onReviewed={async () => {
        onBooked();
        await state.reloadQueue();
      }}
    />
  );
}
