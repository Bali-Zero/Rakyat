"use client";

import { useEffect, useState, useMemo } from "react";
import Link from "next/link";
import { intelligenceApi, StagingItem } from "@/lib/api/intelligence.api";
import { detectionKind } from "@/lib/api/detection-kind";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { toast as sonnerToast } from "sonner";
import { logger } from "@/lib/logger";
import {
  Loader2,
  Check,
  X,
  ExternalLink,
  Sparkles,
  AlertTriangle,
  RefreshCw,
  Eye,
  Filter,
  ArrowUpDown,
  Search,
  CheckSquare,
  Square,
} from "lucide-react";

type FilterType = "all" | "NEW" | "UPDATED";
type SortType = "date-desc" | "date-asc" | "title-asc" | "title-desc";

// The list also carries rows that are already published (the newest of the
// archive). They are no longer in the queue: nothing can approve or reject them.
const isInQueue = (item: StagingItem) => item.status !== "published";

// Approve ingests the item into the Knowledge Base with one admin approver and
// records who approved (owner decision 2026-12-15). Only an admin can approve.
const NOT_ADDED = "Nothing was added; the item is still waiting for approval.";
const ADMIN_ONLY = "Only an admin can approve an item. Nothing was added.";
// What the backend's answer proves about the write. Only a coded pre-write outcome
// proves that nothing was added; anything else leaves the outcome unknown.
const errorCode = (error: unknown) => (error as { code?: string } | null)?.code;
const errorStatus = (error: unknown) =>
  (error as { status?: number } | null)?.status;
const INGESTED_NOT_RECORDED = "ingested_not_recorded";
const APPROVED_WITHOUT_INGEST = "approved_without_ingest";
const INGEST_NOT_CONFIRMED = "ingest_not_confirmed";
const NOT_ADDED_CODES = new Set(["item_busy"]);
const UNKNOWN_OUTCOME =
  "Approval did not complete. Reload to see whether the item was added.";
const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : "";

type ApproveOutcome =
  | "added_not_recorded" // 409 ingested_not_recorded: the write happened
  | "old_flow" // 409 approved_without_ingest
  | "forbidden" // 403
  | "not_confirmed" // 502 ingest_not_confirmed: the write may or may not have happened
  | "not_added" // coded pre-write refusal (422 guard, 409 item_busy)
  | "unknown"; // uncoded 5xx, network error, unknown code

const classifyApproveError = (error: unknown): ApproveOutcome => {
  const code = errorCode(error);
  const status = errorStatus(error);
  if (code === INGESTED_NOT_RECORDED) return "added_not_recorded";
  if (code === APPROVED_WITHOUT_INGEST) return "old_flow";
  if (code === INGEST_NOT_CONFIRMED) return "not_confirmed";
  if (status === 403) return "forbidden";
  if (status === 422) return "not_added";
  if (code && NOT_ADDED_CODES.has(code)) return "not_added";
  return "unknown";
};

// What the failed items of a bulk approve mean, said for each kind of failure.
const bulkFailureNotes = (counts: Record<ApproveOutcome, number>): string[] => {
  const notes: string[] = [];
  if (counts.added_not_recorded > 0)
    notes.push(
      `${counts.added_not_recorded} failed item(s) WERE added to the Knowledge Base but their approval was not recorded; an operator must check them.`,
    );
  if (counts.old_flow > 0)
    notes.push(
      `${counts.old_flow} failed item(s) were approved by the old flow and were never added to the Knowledge Base.`,
    );
  if (counts.forbidden > 0) notes.push("Only an admin can approve an item.");
  if (counts.not_confirmed > 0)
    notes.push(
      `${counts.not_confirmed} failed item(s) were not confirmed by the Knowledge Base; they may or may not have been added and are still waiting for approval. Approving them again is safe.`,
    );
  if (counts.not_added > 0)
    notes.push(
      `${counts.not_added} failed item(s) were not added and are still waiting for approval.`,
    );
  if (counts.unknown > 0)
    notes.push(
      `${counts.unknown} failed item(s) did not complete. Reload to see whether they were added.`,
    );
  return notes;
};

// A source is offered as a link only when it is a web address.
const webAddress = (value: string | null | undefined): string | null =>
  typeof value === "string" && /^https?:\/\//i.test(value.trim())
    ? value.trim()
    : null;

export default function VisaOraclePage() {
  const [items, setItems] = useState<StagingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState<string | null>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [previewContent, setPreviewContent] = useState<string>("");
  const [selectedItems, setSelectedItems] = useState<Set<string>>(new Set());
  const [filterType, setFilterType] = useState<FilterType>("all");
  const [sortType, setSortType] = useState<SortType>("date-desc");
  const [searchQuery, setSearchQuery] = useState("");
  const toast = useToast();

  // Filtered and sorted items
  const filteredAndSortedItems = useMemo(() => {
    let filtered = items;

    // Apply search filter
    if (searchQuery.trim()) {
      const query = searchQuery.toLowerCase();
      filtered = filtered.filter(
        (item) =>
          (item.title ?? "").toLowerCase().includes(query) ||
          (item.id ?? "").toLowerCase().includes(query) ||
          (item.source ?? "").toLowerCase().includes(query),
      );
    }

    // Apply type filter
    if (filterType !== "all") {
      filtered = filtered.filter(
        (item) => detectionKind(item.detection_type) === filterType,
      );
    }

    // Apply sorting
    const sorted = [...filtered].sort((a, b) => {
      switch (sortType) {
        case "date-desc":
          return (
            new Date(b.detected_at).getTime() -
            new Date(a.detected_at).getTime()
          );
        case "date-asc":
          return (
            new Date(a.detected_at).getTime() -
            new Date(b.detected_at).getTime()
          );
        case "title-asc":
          return a.title.localeCompare(b.title);
        case "title-desc":
          return b.title.localeCompare(a.title);
        default:
          return 0;
      }
    });

    return sorted;
  }, [items, filterType, sortType, searchQuery]);

  // What a bulk action may touch: selected AND on screen. Selections hidden by
  // the search or type filter stay selected but are never acted on.
  const bulkTargets = useMemo(
    () => filteredAndSortedItems.filter((i) => selectedItems.has(i.id)),
    [filteredAndSortedItems, selectedItems],
  );
  // Selected ids that are still in the queue (a row that left it is not counted).
  const liveSelected = useMemo(
    () => items.filter((i) => selectedItems.has(i.id)),
    [items, selectedItems],
  );
  const hiddenSelected = liveSelected.length - bulkTargets.length;

  useEffect(() => {
    logger.componentMount("VisaOraclePage");
    loadItems();

    return () => {
      logger.componentUnmount("VisaOraclePage");
    };
  }, []);

  const loadItems = async () => {
    logger.info("Loading visa items", {
      component: "VisaOraclePage",
      action: "load_items",
    });
    setLoading(true);
    try {
      const res = await intelligenceApi.getPendingItems("visa");
      setItems(res.items.filter(isInQueue));
      logger.info(`Loaded ${res.count} visa items`, {
        component: "VisaOraclePage",
        action: "load_items_success",
        metadata: { count: res.count },
      });
    } catch (error) {
      logger.error(
        "Failed to load visa items",
        { component: "VisaOraclePage", action: "load_items_error" },
        error as Error,
      );
      toast.error(
        "Failed to load items",
        "Could not fetch pending visa updates.",
      );
    } finally {
      setLoading(false);
    }
  };

  const handlePreview = async (id: string, type: "visa" | "news") => {
    if (previewId === id) {
      logger.userAction("close_preview", type, id, {
        component: "VisaOraclePage",
      });
      setPreviewId(null);
      setPreviewContent("");
      return;
    }

    logger.userAction("open_preview", type, id, {
      component: "VisaOraclePage",
    });

    try {
      const item = await intelligenceApi.getPreview(type, id);
      setPreviewId(id);
      setPreviewContent(item.content || "No content available");
      logger.info(`Preview loaded for ${id}`, {
        component: "VisaOraclePage",
        action: "preview_success",
        itemType: type,
        itemId: id,
      });
    } catch (error) {
      logger.error(
        `Preview failed for ${id}`,
        {
          component: "VisaOraclePage",
          action: "preview_error",
          itemType: type,
          itemId: id,
        },
        error as Error,
      );
      toast.error("Preview failed", "Could not load content");
    }
  };

  const handleApprove = async (id: string) => {
    logger.userAction("approve_confirm_prompt", "visa", id, {
      component: "VisaOraclePage",
    });

    sonnerToast(
      "Approve and add this item to the Knowledge Base? Your name is recorded as the approver.",
      {
        action: {
          label: "Approve",
          onClick: () => void doApprove(id),
        },
        cancel: {
          label: "Cancel",
          onClick: () =>
            logger.info("Approval cancelled by user", {
              component: "VisaOraclePage",
              action: "approve_cancelled",
              itemType: "visa",
              itemId: id,
            }),
        },
      },
    );
    return;
  };

  const doApprove = async (id: string) => {
    logger.info("Starting approval process", {
      component: "VisaOraclePage",
      action: "approve_start",
      itemType: "visa",
      itemId: id,
    });

    setProcessing(id);
    try {
      const result = await intelligenceApi.approveItem("visa", id);
      const by = result.approved_by
        ? ` Approved by ${result.approved_by}.`
        : "";
      if (result.already_approved) {
        toast.success("Already approved", `Nothing was added again.${by}`);
      } else {
        toast.success(
          "Approved and added",
          `Added to the Knowledge Base.${by}`,
        );
      }
      setItems((prev) => prev.filter((i) => i.id !== id));
      dropSelection(new Set([id]));
      if (previewId === id) {
        setPreviewId(null);
        setPreviewContent("");
      }
      logger.info("Approval completed successfully", {
        component: "VisaOraclePage",
        action: "approve_success",
        itemType: "visa",
        itemId: id,
      });
    } catch (error) {
      logger.error(
        "Approval failed",
        {
          component: "VisaOraclePage",
          action: "approve_error",
          itemType: "visa",
          itemId: id,
        },
        error as Error,
      );
      const outcome = classifyApproveError(error);
      if (outcome === "added_not_recorded")
        toast.error("Added, approval not recorded", errorMessage(error));
      else if (outcome === "old_flow")
        toast.error("Not in the Knowledge Base", errorMessage(error));
      else if (outcome === "forbidden") toast.error("Admin only", ADMIN_ONLY);
      else if (outcome === "not_confirmed")
        toast.error("Approval not confirmed", errorMessage(error));
      else if (outcome === "not_added")
        toast.error("Approval failed", NOT_ADDED);
      else toast.error("Approval failed", UNKNOWN_OUTCOME);
    } finally {
      setProcessing(null);
    }
  };

  const toggleSelectItem = (id: string) => {
    setSelectedItems((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const toggleSelectAll = () => {
    const allVisibleSelected =
      filteredAndSortedItems.length > 0 &&
      bulkTargets.length === filteredAndSortedItems.length;
    setSelectedItems((prev) => {
      const next = new Set(prev);
      for (const item of filteredAndSortedItems) {
        if (allVisibleSelected) next.delete(item.id);
        else next.add(item.id);
      }
      return next;
    });
  };

  // Only the ids that went through leave the selection; failed ones stay.
  const dropSelection = (done: Set<string>) =>
    setSelectedItems(
      (prev) => new Set([...prev].filter((id) => !done.has(id))),
    );

  const handleBulkApprove = () => {
    const ids = bulkTargets.map((i) => i.id);
    if (ids.length === 0) {
      toast.error("No items selected", "Please select items to approve.");
      return;
    }
    sonnerToast(
      `Approve ${ids.length} item(s)? Each one is added to the Knowledge Base and your name is recorded as the approver.`,
      {
        action: { label: "Approve", onClick: () => void doBulkApprove(ids) },
        cancel: { label: "Cancel", onClick: () => sonnerToast.dismiss() },
      },
    );
  };

  const doBulkApprove = async (ids: string[]) => {
    logger.info("Starting bulk approval", {
      component: "VisaOraclePage",
      action: "bulk_approve_start",
      metadata: { count: ids.length },
    });

    const results = { success: 0, failed: 0 };
    const counts: Record<ApproveOutcome, number> = {
      added_not_recorded: 0,
      old_flow: 0,
      forbidden: 0,
      not_confirmed: 0,
      not_added: 0,
      unknown: 0,
    };
    const done = new Set<string>();

    for (const id of ids) {
      setProcessing(id);
      try {
        await intelligenceApi.approveItem("visa", id);
        results.success++;
        done.add(id);
        setItems((prev) => prev.filter((i) => i.id !== id));
      } catch (error) {
        results.failed++;
        counts[classifyApproveError(error)]++;
        logger.error(
          "Bulk approval failed for item",
          {
            component: "VisaOraclePage",
            action: "bulk_approve_error",
            itemId: id,
          },
          error as Error,
        );
      } finally {
        setProcessing(null);
      }
    }

    dropSelection(done);
    const summary = `${results.success} approved and added, ${results.failed} failed.`;
    if (results.failed === 0) toast.success("Bulk approval completed", summary);
    else
      toast.error(
        results.success === 0
          ? "Bulk approval failed"
          : "Bulk approval partly failed",
        [summary, ...bulkFailureNotes(counts)].join(" "),
      );

    logger.info("Bulk approval completed", {
      component: "VisaOraclePage",
      action: "bulk_approve_complete",
      metadata: results,
    });
  };

  const handleBulkReject = () => {
    const ids = bulkTargets.map((i) => i.id);
    if (ids.length === 0) {
      toast.error("No items selected", "Please select items to reject.");
      return;
    }
    sonnerToast(`Reject ${ids.length} item(s)? They will be archived.`, {
      action: { label: "Reject", onClick: () => void doBulkReject(ids) },
      cancel: { label: "Cancel", onClick: () => sonnerToast.dismiss() },
    });
  };

  const doBulkReject = async (ids: string[]) => {
    logger.info("Starting bulk rejection", {
      component: "VisaOraclePage",
      action: "bulk_reject_start",
      metadata: { count: ids.length },
    });

    const results = { success: 0, failed: 0 };
    const done = new Set<string>();

    for (const id of ids) {
      setProcessing(id);
      try {
        await intelligenceApi.rejectItem("visa", id);
        results.success++;
        done.add(id);
        setItems((prev) => prev.filter((i) => i.id !== id));
      } catch (error) {
        results.failed++;
        logger.error(
          "Bulk rejection failed for item",
          {
            component: "VisaOraclePage",
            action: "bulk_reject_error",
            itemId: id,
          },
          error as Error,
        );
      } finally {
        setProcessing(null);
      }
    }

    dropSelection(done);
    const summary = `${results.success} rejected, ${results.failed} failed.`;
    if (results.failed === 0)
      toast.success("Bulk rejection completed", summary);
    else
      toast.error(
        results.success === 0
          ? "Bulk rejection failed"
          : "Bulk rejection partly failed",
        summary,
      );

    logger.info("Bulk rejection completed", {
      component: "VisaOraclePage",
      action: "bulk_reject_complete",
      metadata: results,
    });
  };

  const handleReject = async (id: string) => {
    logger.userAction("reject_confirm_prompt", "visa", id, {
      component: "VisaOraclePage",
    });

    sonnerToast("Reject this update? It will be archived.", {
      action: {
        label: "Reject",
        onClick: () => void doReject(id),
      },
      cancel: {
        label: "Cancel",
        onClick: () =>
          logger.info("Rejection cancelled by user", {
            component: "VisaOraclePage",
            action: "reject_cancelled",
            itemType: "visa",
            itemId: id,
          }),
      },
    });
    return;
  };

  const doReject = async (id: string) => {
    logger.info("Starting rejection process", {
      component: "VisaOraclePage",
      action: "reject_start",
      itemType: "visa",
      itemId: id,
    });

    setProcessing(id);
    try {
      await intelligenceApi.rejectItem("visa", id);
      toast.success("Update rejected", "Item has been archived as rejected.");
      setItems((prev) => prev.filter((i) => i.id !== id));
      dropSelection(new Set([id]));
      if (previewId === id) {
        setPreviewId(null);
        setPreviewContent("");
      }
      logger.info("Rejection completed successfully", {
        component: "VisaOraclePage",
        action: "reject_success",
        itemType: "visa",
        itemId: id,
      });
    } catch (error) {
      logger.error(
        "Rejection failed",
        {
          component: "VisaOraclePage",
          action: "reject_error",
          itemType: "visa",
          itemId: id,
        },
        error as Error,
      );
      toast.error(
        "Rejection failed",
        "Could not archive item. Check backend logs.",
      );
    } finally {
      setProcessing(null);
    }
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center h-64 gap-4">
        <Loader2
          className="w-8 h-8 animate-spin"
          style={{ color: "var(--bz-accent)" }}
        />
        <p
          className="text-[12px] animate-pulse"
          style={{ color: "var(--bz-text-2)" }}
        >
          Scanning Intelligence Feed...
        </p>
        <Link
          href="/intelligence/visa-oracle/testing"
          className="underline text-sm"
        >
          Pengujian tim
        </Link>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div
        className="flex flex-col items-center justify-center py-24 rounded-2xl border-2 border-dashed"
        style={{
          borderColor: "var(--bz-border)",
          background: "var(--surface-raised)",
        }}
      >
        <div
          className="w-16 h-16 rounded-2xl flex items-center justify-center mb-5"
          style={{
            background: "color-mix(in srgb, var(--bz-accent) 8%, transparent)",
            border:
              "1px solid color-mix(in srgb, var(--bz-accent) 15%, transparent)",
          }}
        >
          <Sparkles className="w-8 h-8" style={{ color: "var(--bz-accent)" }} />
        </div>
        <h3
          className="text-[15px] font-semibold mb-1"
          style={{ color: "var(--bz-text-1)" }}
        >
          All Caught Up!
        </h3>
        <p
          className="text-[12px] text-center max-w-sm mb-6"
          style={{ color: "var(--bz-text-2)" }}
        >
          No pending visa updates. The agent is continuously monitoring
          imigrasi.go.id.
        </p>
        <button
          onClick={loadItems}
          className="flex items-center gap-1.5 px-4 py-2 rounded-xl text-[12px] font-medium transition-all hover:bg-white/[0.04]"
          style={{
            color: "var(--bz-text-2)",
            border: "1px solid var(--bz-border)",
          }}
        >
          <RefreshCw className="w-3.5 h-3.5" /> Check Again
        </button>
        <Link
          href="/intelligence/visa-oracle/testing"
          className="mt-4 underline text-sm"
        >
          Pengujian tim
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <Link
        href="/intelligence/visa-oracle/testing"
        className="inline-block py-2 underline text-sm"
      >
        Pengujian tim
      </Link>
      {/* Stats Bar */}
      <div
        className="flex items-center justify-between px-4 py-3 rounded-2xl border mb-2"
        style={{
          background: "var(--bz-card)",
          backdropFilter: "blur(12px)",
          WebkitBackdropFilter: "blur(12px)",
          borderColor: "var(--bz-border)",
        }}
      >
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <AlertTriangle
              className="w-4 h-4"
              style={{ color: "var(--bz-accent)" }}
            />
            <span
              className="text-[12px] font-medium"
              style={{ color: "var(--bz-text-1)" }}
            >
              {filteredAndSortedItems.length} of {items.length} pending
            </span>
          </div>
          <div
            className="h-3 w-px"
            style={{ background: "var(--bz-border)" }}
          />
          <span className="text-[11px]" style={{ color: "var(--bz-text-2)" }}>
            {
              items.filter((i) => detectionKind(i.detection_type) === "NEW")
                .length
            }{" "}
            new ·{" "}
            {
              items.filter((i) => detectionKind(i.detection_type) === "UPDATED")
                .length
            }{" "}
            updated
          </span>
          {liveSelected.length > 0 && (
            <>
              <div
                className="h-3 w-px"
                style={{ background: "var(--bz-border)" }}
              />
              <span
                className="text-[11px] font-semibold"
                style={{ color: "var(--bz-accent)" }}
              >
                {bulkTargets.length} selected
              </span>
              {hiddenSelected > 0 && (
                <span
                  className="text-[11px]"
                  style={{ color: "var(--bz-text-2)" }}
                >
                  {hiddenSelected} more selected but hidden by the filter: not
                  included
                </span>
              )}
            </>
          )}
        </div>
        <button
          onClick={loadItems}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-medium transition-all hover:bg-white/[0.04]"
          style={{
            color: "var(--bz-text-2)",
            border: "1px solid var(--bz-border)",
          }}
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {/* Filter Bar */}
      <div
        className="flex flex-col sm:flex-row gap-3 px-4 py-3 rounded-2xl border mb-6"
        style={{
          background: "var(--bz-card)",
          backdropFilter: "blur(12px)",
          WebkitBackdropFilter: "blur(12px)",
          borderColor: "var(--bz-border)",
        }}
      >
        {/* Search input */}
        <div className="flex-1 relative">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5"
            style={{ color: "var(--bz-text-3)" }}
          />
          <input
            placeholder="Search by title, ID, or source..."
            aria-label="Search visa oracle"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-2 rounded-xl text-[12px] outline-none transition-all"
            style={{
              background: "var(--surface-raised)",
              border: "1px solid var(--bz-border)",
              color: "var(--bz-text-1)",
            }}
          />
        </div>

        {/* Type filter */}
        <Select
          value={filterType}
          onValueChange={(v) => setFilterType(v as FilterType)}
        >
          <SelectTrigger
            className="w-[130px] h-8 text-[11px] rounded-xl"
            style={{
              background: "var(--surface-raised)",
              borderColor: "var(--bz-border)",
              color: "var(--bz-text-2)",
            }}
          >
            <Filter
              className="w-3 h-3 mr-1.5"
              style={{ color: "var(--bz-text-3)" }}
            />
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Types</SelectItem>
            <SelectItem value="NEW">New Only</SelectItem>
            <SelectItem value="UPDATED">Updated Only</SelectItem>
          </SelectContent>
        </Select>

        {/* Sort select */}
        <Select
          value={sortType}
          onValueChange={(v) => setSortType(v as SortType)}
        >
          <SelectTrigger
            className="w-[140px] h-8 text-[11px] rounded-xl"
            style={{
              background: "var(--surface-raised)",
              borderColor: "var(--bz-border)",
              color: "var(--bz-text-2)",
            }}
          >
            <ArrowUpDown
              className="w-3 h-3 mr-1.5"
              style={{ color: "var(--bz-text-3)" }}
            />
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="date-desc">Newest First</SelectItem>
            <SelectItem value="date-asc">Oldest First</SelectItem>
            <SelectItem value="title-asc">Title A-Z</SelectItem>
            <SelectItem value="title-desc">Title Z-A</SelectItem>
          </SelectContent>
        </Select>

        {/* Bulk actions inline */}
        {liveSelected.length > 0 && (
          <div className="flex gap-2 ml-auto">
            <button
              onClick={toggleSelectAll}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-[11px] font-medium transition-all hover:bg-white/[0.04]"
              style={{
                color: "var(--bz-text-2)",
                border: "1px solid var(--bz-border)",
              }}
            >
              {filteredAndSortedItems.length > 0 &&
              bulkTargets.length === filteredAndSortedItems.length ? (
                <>
                  <CheckSquare className="w-3.5 h-3.5" /> Deselect All
                </>
              ) : (
                <>
                  <Square className="w-3.5 h-3.5" /> Select All
                </>
              )}
            </button>
            <button
              onClick={handleBulkApprove}
              disabled={!!processing || bulkTargets.length === 0}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-[11px] font-semibold transition-all"
              style={{
                background:
                  "color-mix(in srgb, var(--state-success) 12%, transparent)",
                color: "var(--state-success)",
                border:
                  "1px solid color-mix(in srgb, var(--state-success) 20%, transparent)",
              }}
            >
              <Check className="w-3.5 h-3.5" /> Approve ({bulkTargets.length})
            </button>
            <button
              onClick={handleBulkReject}
              disabled={!!processing || bulkTargets.length === 0}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-[11px] font-semibold transition-all"
              style={{
                background:
                  "color-mix(in srgb, var(--state-danger) 8%, transparent)",
                color: "var(--state-danger)",
                border:
                  "1px solid color-mix(in srgb, var(--state-danger) 20%, transparent)",
              }}
            >
              <X className="w-3.5 h-3.5" /> Reject ({bulkTargets.length})
            </button>
          </div>
        )}
      </div>

      {/* Items Grid */}
      {filteredAndSortedItems.length === 0 && (
        <div
          className="flex flex-col items-center gap-3 py-12 rounded-2xl border-2 border-dashed"
          style={{ borderColor: "var(--bz-border)" }}
        >
          <p className="text-[12px]" style={{ color: "var(--bz-text-2)" }}>
            No items match your current filters.
          </p>
          <button
            onClick={() => {
              setSearchQuery("");
              setFilterType("all");
            }}
            className="px-4 py-2 rounded-xl text-[12px] font-medium transition-all hover:bg-white/[0.04]"
            style={{
              color: "var(--bz-text-2)",
              border: "1px solid var(--bz-border)",
            }}
          >
            Clear filters
          </button>
        </div>
      )}
      <div className="grid gap-4">
        {filteredAndSortedItems.map((item) => (
          <div
            key={item.id}
            className="rounded-2xl border overflow-hidden transition-all duration-200 hover:shadow-lg"
            style={{
              background: "var(--bz-card)",
              backdropFilter: "blur(12px)",
              WebkitBackdropFilter: "blur(12px)",
              borderColor: "var(--bz-border)",
              borderLeft: `3px solid ${detectionKind(item.detection_type) === "NEW" ? "color-mix(in srgb, var(--bz-accent) 80%, transparent)" : "color-mix(in srgb, var(--state-warning) 70%, transparent)"}`,
            }}
          >
            {/* Card header */}
            <div
              className="px-4 py-4"
              style={{ background: "var(--surface-raised)" }}
            >
              <div className="flex items-start gap-3">
                <button
                  onClick={() => toggleSelectItem(item.id)}
                  className="mt-0.5 p-1 rounded-lg transition-colors hover:bg-white/[0.04]"
                  aria-label={`Select ${item.title}`}
                >
                  {selectedItems.has(item.id) ? (
                    <CheckSquare
                      className="w-4 h-4"
                      style={{ color: "var(--bz-accent)" }}
                    />
                  ) : (
                    <Square
                      className="w-4 h-4"
                      style={{ color: "var(--bz-text-3)" }}
                    />
                  )}
                </button>
                <div className="flex-1 space-y-1.5">
                  <span
                    className="inline-flex items-center rounded-full px-2.5 py-0.5 text-[10px] font-bold"
                    style={
                      detectionKind(item.detection_type) === "NEW"
                        ? {
                            background:
                              "color-mix(in srgb, var(--bz-accent) 12%, transparent)",
                            color: "var(--bz-accent)",
                            border:
                              "1px solid color-mix(in srgb, var(--bz-accent) 20%, transparent)",
                          }
                        : {
                            background:
                              "color-mix(in srgb, var(--state-warning) 12%, transparent)",
                            color: "var(--state-warning)",
                            border:
                              "1px solid color-mix(in srgb, var(--state-warning) 20%, transparent)",
                          }
                    }
                  >
                    {detectionKind(item.detection_type) === "NEW"
                      ? "\u2726 NEW REGULATION"
                      : "\u21BA UPDATED POLICY"}
                  </span>
                  <h3
                    className="text-[13.5px] font-semibold leading-snug"
                    style={{ color: "var(--bz-text-1)" }}
                  >
                    {item.title}
                  </h3>
                  <div
                    className="flex items-center gap-3 text-[10.5px]"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    <span className="font-mono">#{item.id.slice(0, 8)}</span>
                    <div
                      className="w-px h-3"
                      style={{ background: "var(--bz-border)" }}
                    />
                    <span>
                      {new Date(item.detected_at).toLocaleDateString("en-US", {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                      })}
                    </span>
                  </div>
                </div>
                {webAddress(item.source) !== null && (
                  <a
                    href={webAddress(item.source) ?? undefined}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[10.5px] font-medium transition-all hover:bg-white/[0.04]"
                    style={{
                      color: "var(--bz-text-2)",
                      border: "1px solid var(--bz-border)",
                    }}
                  >
                    Source <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                {webAddress(item.source) === null &&
                  typeof item.source === "string" &&
                  item.source.trim() !== "" && (
                    <span
                      className="max-w-[16rem] truncate px-2.5 py-1.5 text-[10.5px] font-medium"
                      style={{ color: "var(--bz-text-2)" }}
                      title={item.source}
                    >
                      Source: {item.source}
                    </span>
                  )}
              </div>
            </div>

            {/* Preview section (when open) */}
            {previewId === item.id && (
              <div className="px-4 pb-3">
                <div
                  className="rounded-xl p-3"
                  style={{
                    background: "var(--surface-raised)",
                    border: "1px solid var(--bz-border)",
                  }}
                >
                  <div className="flex items-center justify-between mb-2">
                    <span
                      className="text-[11px] font-semibold"
                      style={{ color: "var(--bz-text-2)" }}
                    >
                      Content Preview
                    </span>
                    <button
                      onClick={() => {
                        setPreviewId(null);
                        setPreviewContent("");
                      }}
                    >
                      <X
                        className="w-3.5 h-3.5"
                        style={{ color: "var(--bz-text-3)" }}
                      />
                    </button>
                  </div>
                  <pre
                    className="text-[10.5px] whitespace-pre-wrap font-mono max-h-48 overflow-auto"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    {previewContent}
                  </pre>
                </div>
              </div>
            )}

            {/* Card footer */}
            <div
              className="flex items-center gap-2 px-4 py-3"
              style={{ borderTop: "1px solid var(--bz-border)" }}
            >
              <button
                onClick={() => handlePreview(item.id, item.type)}
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] transition-all hover:bg-white/[0.04]"
                style={{ color: "var(--bz-text-2)" }}
              >
                <Eye className="w-3.5 h-3.5" />
                {previewId === item.id ? "Hide" : "Preview"}
              </button>
              <div className="flex-1" />
              <button
                onClick={() => handleReject(item.id)}
                disabled={!!processing}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-medium transition-all"
                style={{
                  color: "var(--state-danger)",
                  border:
                    "1px solid color-mix(in srgb, var(--state-danger) 20%, transparent)",
                  background:
                    "color-mix(in srgb, var(--state-danger) 5%, transparent)",
                }}
              >
                <X className="w-3.5 h-3.5" /> Reject
              </button>
              <button
                onClick={() => handleApprove(item.id)}
                disabled={!!processing}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-semibold transition-all"
                style={{
                  background:
                    "color-mix(in srgb, var(--state-success) 15%, transparent)",
                  color: "var(--state-success)",
                  border:
                    "1px solid color-mix(in srgb, var(--state-success) 25%, transparent)",
                }}
              >
                {processing === item.id ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />{" "}
                    Ingesting...
                  </>
                ) : (
                  <>
                    <Check className="w-3.5 h-3.5" /> Approve &amp; Ingest
                  </>
                )}
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
