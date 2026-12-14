"use client";

import { useEffect, useRef, useState, useMemo } from "react";
import { intelligenceApi } from "@/lib/api/intelligence.api";
import { detectionKind } from "@/lib/api/detection-kind";
import type { PublishPosition, StagingItem } from "@/lib/api/intelligence.api";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { cn, renderMiniMarkdown } from "@/lib/utils";
import { safeMiniMarkdown } from "@/lib/utils/safe-html";
import { logger } from "@/lib/logger";
import {
  Loader2,
  ExternalLink,
  Calendar,
  RefreshCw,
  Sparkles,
  Flame,
  Filter,
  ArrowUpDown,
  Search,
  CheckSquare,
  Square,
  Check,
  X,
  Eye,
  Edit,
  Image as ImageIcon,
  MapPin,
} from "lucide-react";
import { ArticleEditor } from "./components/ArticleEditor";
import { CoverImageUploader } from "./components/CoverImageUploader";
import { getArticlePalette } from "./article-palette";

type FilterType = "all" | "NEW" | "UPDATED";

const isQueuedOrPublished = (item: StagingItem) =>
  item.status === "published" ||
  item.status === "publication_pending" ||
  item.status === "publishing";
type SortType = "date-desc" | "date-asc" | "title-asc" | "title-desc";

const UNIQUE_HOMEPAGE_POSITIONS = new Set<PublishPosition>([
  "hero_main",
  "hero_2",
  "hero_3",
  "hero_4",
  "hero_5",
  "insight_1",
  "insight_2",
  "insight_3",
]);

// The proxied cover of an uploaded staging item. A cover the backend cannot
// serve (missing file, session gone) falls back to a line of text, not a
// broken-image icon.
function CoverPreview({ src, alt }: { src: string; alt: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <p className="text-[12px] mb-4" style={{ color: "var(--bz-text-2)" }}>
        Cover uploaded (preview could not be loaded)
      </p>
    );
  }
  return (
    <div className="w-full h-64 rounded-lg overflow-hidden mb-4">
      <img
        src={src}
        alt={alt}
        className="w-full h-full object-cover"
        onError={() => setFailed(true)}
      />
    </div>
  );
}

export default function NewsRoomPage() {
  const [items, setItems] = useState<StagingItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [publishingIds, setPublishingIds] = useState<Set<string>>(new Set());
  // Articles being sent right now, by a card, the preview or a "Publish all"
  // run. The ref is what the handlers read (state is stale inside a running
  // handler); publishingIds mirrors it so the buttons are disabled.
  const inFlightRef = useRef<Set<string>>(new Set());
  // Ids this page has sent successfully. Outside React state so it holds before
  // the next render, and after a Sync that still reads the old status.
  const queuedRef = useRef<Set<string>>(new Set());
  // One "Publish all" run at a time: a second click while one runs would send
  // every target again (the targets are captured before any of them is queued).
  const [bulkPublishing, setBulkPublishing] = useState(false);
  const [selectedItems, setSelectedItems] = useState<Set<string>>(new Set());
  const [filterType, setFilterType] = useState<FilterType>("all");
  const [sortType, setSortType] = useState<SortType>("date-desc");
  const [searchQuery, setSearchQuery] = useState("");
  const [previewItem, setPreviewItem] = useState<StagingItem | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [editingItem, setEditingItem] = useState<StagingItem | null>(null);
  const [coverUploadItem, setCoverUploadItem] = useState<StagingItem | null>(
    null,
  );
  const toast = useToast();
  const [publishPosition, setPublishPosition] = useState<
    Record<string, PublishPosition>
  >({});
  const getPosition = (id: string) => publishPosition[id];

  // Filtered and sorted items
  const filteredAndSortedItems = useMemo(() => {
    let filtered = items;

    // Apply search filter
    if (searchQuery.trim()) {
      const query = searchQuery.toLowerCase();
      filtered = filtered.filter(
        (item) =>
          item.title.toLowerCase().includes(query) ||
          item.id.toLowerCase().includes(query) ||
          (item.source && item.source.toLowerCase().includes(query)),
      );
    }

    // Apply type filter — the backend sends "scraper_auto", not "NEW":
    // only an exact "UPDATED" is an update, everything else is new.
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

  useEffect(() => {
    logger.componentMount("NewsRoomPage");
    loadNews();

    return () => {
      logger.componentUnmount("NewsRoomPage");
    };
  }, []);

  const loadNews = async () => {
    logger.info("Loading news items", {
      component: "NewsRoomPage",
      action: "load_news",
    });
    setLoading(true);
    try {
      const res = await intelligenceApi.getPendingItems("all");
      setItems(res.items);
      logger.info(`Loaded ${res.count} news items`, {
        component: "NewsRoomPage",
        action: "load_news_success",
        metadata: { count: res.count },
      });
    } catch (error) {
      logger.error(
        "Failed to load news items",
        {
          component: "NewsRoomPage",
          action: "load_news_error",
        },
        error as Error,
      );
      toast.error("Error", "Failed to load news drafts");
    } finally {
      setLoading(false);
    }
  };

  // What "Publish all" sends: the selected cards that are on screen and not
  // already queued. A selection outlives a search or a filter, and a card stays
  // selected after it is queued; neither is something the operator is looking at.
  const bulkTargets = useMemo(
    () =>
      filteredAndSortedItems.filter(
        (item) => selectedItems.has(item.id) && !isQueuedOrPublished(item),
      ),
    [filteredAndSortedItems, selectedItems],
  );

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
    if (selectedItems.size === filteredAndSortedItems.length) {
      setSelectedItems(new Set());
    } else {
      setSelectedItems(new Set(filteredAndSortedItems.map((item) => item.id)));
    }
  };

  const markInFlight = (ids: string[]) => {
    for (const id of ids) inFlightRef.current.add(id);
    setPublishingIds((prev) => new Set([...prev, ...ids]));
  };

  const releaseInFlight = (id: string) => {
    inFlightRef.current.delete(id);
    setPublishingIds((prev) => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  };

  const handleBulkPublish = async () => {
    if (selectedItems.size === 0) {
      toast.error("No items selected", "Please select items to publish.");
      return;
    }

    // An article already being sent (by its card or the preview) is not sent again.
    const targets = bulkTargets.filter(
      (item) =>
        !inFlightRef.current.has(item.id) && !queuedRef.current.has(item.id),
    );
    if (targets.length === 0) {
      toast.error(
        "Nothing to publish",
        "None of the selected articles is on screen and still waiting to be published.",
      );
      return;
    }

    const ids = targets.map((item) => item.id);
    const missingPositions = ids.filter((id) => !getPosition(id));
    if (missingPositions.length > 0) {
      toast.error(
        "Position required",
        "Choose Latest, a Hero slot, or an Insight slot for every selected article.",
      );
      return;
    }

    const assignedUniqueSlots = ids
      .map((id) => getPosition(id))
      .filter(
        (position): position is PublishPosition =>
          position !== undefined && UNIQUE_HOMEPAGE_POSITIONS.has(position),
      );
    if (new Set(assignedUniqueSlots).size !== assignedUniqueSlots.length) {
      toast.error(
        "Duplicate homepage slot",
        "Each Hero or Insight slot can be assigned only once per operation.",
      );
      return;
    }

    logger.info("Starting bulk publish", {
      component: "NewsRoomPage",
      action: "bulk_publish_start",
      metadata: { count: ids.length },
    });

    const results = { success: 0, failed: 0 };
    const queuedIds: string[] = [];
    let firstReason = "";

    setBulkPublishing(true);
    // Every target is in flight before the first request, so no card or dialog
    // can send one of them while the run is still working through the list.
    markInFlight(ids);
    // The targets this run still owns. A target's own request releases it and
    // leaves this set; whatever is left when the run ends was never sent.
    const held = new Set(ids);
    try {
      for (const item of targets) {
        const id = item.id;
        try {
          const bulkResponse = await intelligenceApi.publishItem(
            item.type,
            id,
            getPosition(id),
          );
          if (bulkResponse?.success === false) {
            throw new Error(
              bulkResponse.message || "Publication was not queued",
            );
          }
          queuedRef.current.add(id);
          results.success++;
          queuedIds.push(id);
          setItems((prev) =>
            prev.map((i) =>
              i.id === id ? { ...i, status: "publication_pending" } : i,
            ),
          );
        } catch (error) {
          results.failed++;
          if (!firstReason) {
            firstReason =
              error instanceof Error ? error.message : String(error);
          }
          logger.error(
            "Bulk publish failed for item",
            {
              component: "NewsRoomPage",
              action: "bulk_publish_error",
              itemId: id,
            },
            error as Error,
          );
        } finally {
          held.delete(id);
          releaseInFlight(id);
        }
      }
    } catch (error) {
      // Nothing unexpected may leave the button disabled or an id stuck.
      toast.error(
        "Bulk publication stopped",
        "An unexpected error ended the run. Check the cards and try again.",
      );
      logger.error(
        "Bulk publish aborted",
        { component: "NewsRoomPage", action: "bulk_publish_abort" },
        error as Error,
      );
    } finally {
      for (const id of held) releaseInFlight(id);
      setBulkPublishing(false);
    }

    // What failed stays selected, so it can be sent again.
    setSelectedItems((prev) => {
      const next = new Set(prev);
      for (const id of queuedIds) next.delete(id);
      return next;
    });
    if (results.failed > 0) {
      toast.error(
        "Bulk publication incomplete",
        `${results.success} queued, ${results.failed} failed${firstReason ? `: ${firstReason}` : "."}`,
      );
    } else {
      toast.success(
        "Bulk publication requests completed",
        `${results.success} queued, ${results.failed} failed.`,
      );
    }

    logger.info("Bulk publish completed", {
      component: "NewsRoomPage",
      action: "bulk_publish_complete",
      metadata: results,
    });
  };

  const handlePreview = async (item: StagingItem) => {
    setPreviewLoading(true);
    try {
      const fullItem = await intelligenceApi.getPreview(item.type, item.id);
      // The preview route returns the raw staging JSON: source_url and
      // item_id, no source or id. The id and type stay the ones the preview
      // was fetched with (the file-name id the list and the backend routes
      // use); only the source is mapped from the raw payload.
      const raw = fullItem as Partial<StagingItem> & {
        source_url?: string;
        url?: string;
        item_id?: string;
      };
      setPreviewItem({
        ...(raw as StagingItem),
        id: item.id,
        type: item.type,
        source: raw.source ?? raw.source_url ?? raw.url ?? "",
      });
    } catch (error) {
      logger.error(
        "Failed to load preview",
        {
          component: "NewsRoomPage",
          action: "preview_error",
          itemId: item.id,
        },
        error as Error,
      );
      toast.error("Error", "Failed to load article preview");
    } finally {
      setPreviewLoading(false);
    }
  };

  const handlePublish = async (item: StagingItem) => {
    // Already being sent from this tab (card, preview or Publish all): the
    // disabled attribute is not the only guard.
    if (inFlightRef.current.has(item.id)) return;

    // An article is published once. The item handed in can be the preview's
    // stale snapshot, so check both it and the live list entry: a card queued
    // since the list was fetched must not be sent again from this page.
    const liveItem = items.find((i) => i.id === item.id);
    if (
      queuedRef.current.has(item.id) ||
      isQueuedOrPublished(item) ||
      (liveItem && isQueuedOrPublished(liveItem))
    ) {
      toast.error(
        "Already queued",
        "This article is already queued or published.",
      );
      return;
    }

    const position = getPosition(item.id);
    if (!position) {
      toast.error(
        "Position required",
        "Choose Latest, a Hero slot, or an Insight slot before publishing.",
      );
      return;
    }

    logger.info("Publishing item", {
      component: "NewsRoomPage",
      action: "publish_item",
      itemId: item.id,
      metadata: { title: item.title, position },
    });

    markInFlight([item.id]);

    try {
      const response = await intelligenceApi.publishItem(
        item.type,
        item.id,
        position,
      );

      // The backend answers HTTP 200 `{ success: false, message }` when the
      // GitHub PR could not be opened (publisher unconfigured, slug exists, ...).
      // That is NOT a queued publication: never mark the card "Queued".
      if (response?.success === false) {
        logger.warn("Publication was not queued", {
          component: "NewsRoomPage",
          action: "publish_not_queued",
          itemId: item.id,
          metadata: { message: response.message },
        });
        toast.error(
          "Not queued",
          response.message ||
            "The article could not be queued for publication.",
        );
        return;
      }

      queuedRef.current.add(item.id);

      logger.info("Item queued for publication", {
        component: "NewsRoomPage",
        action: "publish_success",
        itemId: item.id,
        metadata: { published_url: response.published_url, position },
      });

      toast.success(
        "Queued for publication",
        `"${response.title}" is queued${position !== "latest" ? ` for ${position.replace("_", " ")}` : ""}. It is not live until verification succeeds.`,
      );

      // A successful request opens a PR. Only the live verifier may mark it published.
      setItems((prev) =>
        prev.map((i) =>
          i.id === item.id ? { ...i, status: "publication_pending" } : i,
        ),
      );
      // The preview holds a stale copy of the item; close it so the article
      // just queued is not offered Publish again from the dialog.
      setPreviewItem((p) => (p?.id === item.id ? null : p));
    } catch (error) {
      logger.error(
        "Failed to publish item",
        {
          component: "NewsRoomPage",
          action: "publish_error",
          itemId: item.id,
        },
        error as Error,
      );

      toast.error("Error", "Failed to publish article");
    } finally {
      releaseInFlight(item.id);
    }
  };

  // previewItem is a snapshot taken when the dialog opened; the publication
  // state is read from the live list so an article queued or published since
  // is never offered Publish again. Fall back to the snapshot's own status
  // when the item is not in the list.
  const previewLiveItem = previewItem
    ? (items.find((i) => i.id === previewItem.id) ?? previewItem)
    : null;
  const previewIsQueued = previewLiveItem
    ? isQueuedOrPublished(previewLiveItem)
    : false;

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
          Gathering Intelligence...
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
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
            placeholder="Search articles..."
            aria-label="Search articles"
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

        {/* Sync button */}
        <button
          onClick={loadNews}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-medium transition-all hover:bg-white/[0.04]"
          style={{
            color: "var(--bz-text-2)",
            border: "1px solid var(--bz-border)",
          }}
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Sync
        </button>
      </div>

      {loading ? (
        <div className="flex flex-col items-center justify-center py-20">
          <Loader2
            className="w-8 h-8 animate-spin mb-3"
            style={{ color: "var(--bz-accent-warm)" }}
          />
          <p className="text-sm" style={{ color: "var(--bz-text-2)" }}>
            Loading news items...
          </p>
        </div>
      ) : items.length === 0 || filteredAndSortedItems.length === 0 ? (
        /* Empty state */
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
              background:
                "color-mix(in srgb, var(--bz-accent) 8%, transparent)",
              border:
                "1px solid color-mix(in srgb, var(--bz-accent) 15%, transparent)",
            }}
          >
            <Sparkles
              className="w-8 h-8"
              style={{ color: "var(--bz-accent)" }}
            />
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
            {items.length === 0
              ? "The intelligence scraper hasn't flagged any new items for review. Check back later or run a manual scrape."
              : "No items match your current filters. Try adjusting your search or filters."}
          </p>
          <button
            onClick={loadNews}
            className="flex items-center gap-1.5 px-4 py-2 rounded-xl text-[12px] font-medium transition-all hover:bg-white/[0.04]"
            style={{
              color: "var(--bz-text-2)",
              border: "1px solid var(--bz-border)",
            }}
          >
            <RefreshCw className="w-3.5 h-3.5" /> Check Again
          </button>
        </div>
      ) : (
        /* Article card grid — vivid liquid glassmorphism */
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-3">
          {filteredAndSortedItems.map((item) => {
            // P1.5: accent driven by article state (critical/NEW/UPDATED),
            // not by list index — see article-palette.ts.
            const pal = getArticlePalette(item);

            return (
              <div
                key={item.id}
                className="group relative rounded-[18px] overflow-hidden transition-all duration-500 hover:-translate-y-1.5 flex flex-col"
                style={{
                  background: pal.gradient,
                  backdropFilter: "blur(24px) saturate(1.5)",
                  WebkitBackdropFilter: "blur(24px) saturate(1.5)",
                  border: `1px solid ${pal.border}`,
                  boxShadow: `inset 0 1px 0 rgba(255,255,255,0.08), 0 4px 24px -4px rgba(0,0,0,0.25), 0 0 0 0 ${pal.glow}`,
                }}
              >
                {/* Hover glow */}
                <div
                  className="absolute inset-0 rounded-[18px] opacity-0 group-hover:opacity-100 transition-opacity duration-500 pointer-events-none"
                  style={{
                    boxShadow: `0 8px 40px -8px ${pal.glow}, inset 0 0 30px -15px ${pal.glow}`,
                  }}
                />

                {/* Top accent bar */}
                <div
                  className="h-1 w-full"
                  style={{
                    background: `linear-gradient(90deg, ${pal.accent}, transparent)`,
                  }}
                />

                {/* Light refraction */}
                <div
                  className="absolute top-1 left-0 right-0 h-px opacity-30 group-hover:opacity-60 transition-opacity duration-500 pointer-events-none"
                  style={{
                    background: `linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.5) 20%, rgba(255,255,255,0.1) 60%, transparent 100%)`,
                  }}
                />

                {/* Critical ribbon — --status-critical is spec-sanctioned
                    as a fill with white text (semantic.css usage constraint) */}
                {item.is_critical && (
                  <div className="absolute top-1 right-0 z-10">
                    <div
                      className="flex items-center gap-1 px-2 py-0.5 text-[7px] font-bold tracking-wider rounded-bl-xl rounded-tr-[18px]"
                      style={{
                        background: "var(--status-critical)",
                        color: "var(--bz-text-pure)",
                        boxShadow:
                          "0 2px 12px color-mix(in srgb, var(--state-danger) 40%, transparent)",
                      }}
                    >
                      <Flame className="w-2 h-2" /> CRITICAL
                    </div>
                  </div>
                )}

                {/* Honest publication-state ribbon */}
                {(item.status === "published" ||
                  item.status === "publication_pending" ||
                  item.status === "publishing") && (
                  <div
                    className="absolute z-20 pointer-events-none"
                    style={{
                      top: 18,
                      right: -32,
                      width: 120,
                      transform: "rotate(45deg)",
                      background:
                        "linear-gradient(135deg, color-mix(in srgb, var(--state-success) 85%, transparent), color-mix(in srgb, var(--state-success) 65%, transparent))",
                      backdropFilter: "blur(8px)",
                      textAlign: "center",
                      padding: "2px 0",
                      boxShadow:
                        "0 2px 8px color-mix(in srgb, var(--state-success) 30%, transparent)",
                    }}
                  >
                    <span
                      style={{
                        color: "var(--bz-text-pure)",
                        fontSize: 7,
                        fontWeight: 700,
                        letterSpacing: "0.1em",
                        textTransform: "uppercase",
                      }}
                    >
                      {item.status === "published" ? "Published" : "Queued"}
                    </span>
                  </div>
                )}

                {/* Checkbox */}
                <div className="absolute top-2.5 left-2.5 z-10">
                  <button
                    onClick={() => toggleSelectItem(item.id)}
                    className="w-5 h-5 rounded-md flex items-center justify-center transition-all duration-200 hover:scale-110"
                    style={{
                      background: selectedItems.has(item.id)
                        ? pal.bg
                        : "rgba(0,0,0,0.3)",
                      backdropFilter: "blur(12px)",
                      border: selectedItems.has(item.id)
                        ? `1.5px solid ${pal.accent}`
                        : "1px solid var(--bz-glass-highlight)",
                      boxShadow: selectedItems.has(item.id)
                        ? `0 0 10px ${pal.glow}`
                        : "none",
                    }}
                    aria-label={`Select ${item.title}`}
                  >
                    {selectedItems.has(item.id) ? (
                      <Check
                        className="w-3 h-3"
                        style={{ color: pal.accent }}
                      />
                    ) : (
                      <Square
                        className="w-3 h-3 opacity-40"
                        style={{ color: "var(--bz-text-pure)" }}
                      />
                    )}
                  </button>
                </div>

                {/* Card body — no image, just content */}
                <div className="px-3 pt-7 pb-1 flex-1 flex flex-col gap-2">
                  {/* Source + date */}
                  <div className="flex items-center justify-between">
                    <span
                      className="text-[8px] font-bold uppercase tracking-widest px-1.5 py-[2px] rounded-md"
                      style={{
                        background: pal.bg,
                        color: pal.accent,
                        border: `1px solid ${pal.border}`,
                      }}
                    >
                      {item.source && item.source.startsWith("http")
                        ? (() => {
                            try {
                              return new URL(item.source).hostname.replace(
                                "www.",
                                "",
                              );
                            } catch {
                              return item.source;
                            }
                          })()
                        : item.source || "intel"}
                    </span>
                    <span
                      className="text-[9px] flex items-center gap-0.5"
                      style={{ color: "var(--bz-text-3)" }}
                    >
                      <Calendar className="w-2.5 h-2.5" />
                      {new Date(item.detected_at).toLocaleDateString("en-US", {
                        month: "short",
                        day: "numeric",
                      })}
                    </span>
                  </div>

                  {/* Title — big and visible */}
                  <h3
                    className="text-[13px] font-bold leading-snug line-clamp-3"
                    style={{ color: "var(--bz-text-pure)" }}
                  >
                    {item.title}
                  </h3>

                  {/* Type badge */}
                  <div className="flex items-center gap-1 mt-auto">
                    <span
                      className="text-[7px] font-bold uppercase tracking-widest px-1 py-[1px] rounded"
                      style={{
                        background: "var(--surface-raised)",
                        color: "var(--bz-text-3)",
                        border: "1px solid var(--bz-border)",
                      }}
                    >
                      {item.type}
                    </span>
                  </div>
                </div>

                {/* Hover action row */}
                <div className="px-3 py-1.5 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity duration-300">
                  <button
                    onClick={() => handlePreview(item)}
                    className="p-1.5 rounded-lg transition-all hover:scale-110"
                    style={{
                      background: "var(--surface-raised)",
                      border: "1px solid var(--bz-border)",
                    }}
                  >
                    <Eye className="w-3 h-3 text-white/70" />
                  </button>
                  <button
                    onClick={() => setEditingItem(item)}
                    className="p-1.5 rounded-lg transition-all hover:scale-110"
                    style={{
                      background: "var(--surface-raised)",
                      border: "1px solid var(--bz-border)",
                    }}
                  >
                    <Edit className="w-3 h-3 text-white/70" />
                  </button>
                  <button
                    onClick={() => setCoverUploadItem(item)}
                    className="p-1.5 rounded-lg transition-all hover:scale-110"
                    style={{
                      background: "var(--surface-raised)",
                      border: "1px solid var(--bz-border)",
                    }}
                  >
                    <ImageIcon className="w-3 h-3 text-white/70" />
                  </button>
                </div>

                {/* Footer — position select + publish (or published badge) */}
                <div className="px-3 pb-3 space-y-1.5">
                  {item.status === "published" ||
                  item.status === "publication_pending" ||
                  item.status === "publishing" ? (
                    <div
                      className="w-full flex items-center justify-center gap-1.5 py-2 rounded-xl text-[10px] font-semibold tracking-wide"
                      style={{
                        background:
                          "color-mix(in srgb, var(--state-success) 10%, transparent)",
                        color: "var(--state-success)",
                        border:
                          "1px solid color-mix(in srgb, var(--state-success) 20%, transparent)",
                      }}
                    >
                      <Check className="w-3 h-3" />
                      {item.status === "published" ? "Published" : "Queued"}
                    </div>
                  ) : (
                    <>
                      <Select
                        value={getPosition(item.id)}
                        onValueChange={(v) =>
                          setPublishPosition((prev) => ({
                            ...prev,
                            [item.id]: v as PublishPosition,
                          }))
                        }
                      >
                        <SelectTrigger
                          className="h-7 text-[10px] rounded-lg font-medium"
                          style={{
                            background: "var(--bz-card)",
                            borderColor: "var(--bz-border)",
                            color: "var(--bz-text-1)",
                          }}
                        >
                          <MapPin
                            className="w-3 h-3 mr-1"
                            style={{ color: pal.accent }}
                          />
                          <SelectValue placeholder="Choose position" />
                        </SelectTrigger>
                        <SelectContent
                          className="rounded-xl"
                          style={{
                            background: "rgba(35,35,40,0.95)",
                            border: "1px solid var(--bz-glass-highlight)",
                            backdropFilter: "blur(20px)",
                          }}
                        >
                          <SelectItem value="latest">Latest</SelectItem>
                          <SelectItem value="hero_main">Hero Main</SelectItem>
                          <SelectItem value="hero_2">Hero 2</SelectItem>
                          <SelectItem value="hero_3">Hero 3</SelectItem>
                          <SelectItem value="hero_4">Hero 4</SelectItem>
                          <SelectItem value="hero_5">Hero 5</SelectItem>
                          <SelectItem value="insight_1">Insight 1</SelectItem>
                          <SelectItem value="insight_2">Insight 2</SelectItem>
                          <SelectItem value="insight_3">Insight 3</SelectItem>
                        </SelectContent>
                      </Select>
                      <button
                        onClick={() => handlePublish(item)}
                        disabled={
                          publishingIds.has(item.id) || !getPosition(item.id)
                        }
                        className="w-full flex items-center justify-center gap-1 py-2 rounded-xl text-[10px] font-bold tracking-wide transition-all duration-300 disabled:opacity-50"
                        style={{
                          background: `linear-gradient(135deg, ${pal.accentSoft}, ${pal.glow})`,
                          color: pal.accent,
                          border: `1px solid ${pal.border}`,
                          boxShadow: `0 2px 12px -2px ${pal.glow}`,
                        }}
                      >
                        {publishingIds.has(item.id) ? (
                          <>
                            <Loader2 className="w-3 h-3 animate-spin" />{" "}
                            Publishing...
                          </>
                        ) : (
                          <>
                            <Sparkles className="w-3 h-3" /> Publish
                          </>
                        )}
                      </button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Bulk actions — floating glass bar */}
      {selectedItems.size > 0 && (
        <div
          className="fixed bottom-6 left-1/2 -translate-x-1/2 flex items-center gap-3 px-5 py-3 rounded-2xl z-50 animate-in slide-in-from-bottom-4 duration-300"
          style={{
            background: "var(--bz-card)",
            backdropFilter: "blur(32px) saturate(1.5)",
            WebkitBackdropFilter: "blur(32px) saturate(1.5)",
            border: "1px solid var(--bz-border)",
            boxShadow:
              "0 20px 60px -10px rgba(0,0,0,0.5), inset 0 1px 0 rgba(255,255,255,0.06)",
          }}
        >
          <span
            className="text-[12px] font-bold tabular-nums"
            style={{
              background:
                "linear-gradient(135deg, var(--bz-text-1) 0%, var(--bz-accent) 100%)",
              WebkitBackgroundClip: "text",
              WebkitTextFillColor: "transparent",
              backgroundClip: "text",
            }}
          >
            {selectedItems.size} selected
          </span>
          {bulkTargets.length !== selectedItems.size && (
            <span className="text-[11px]" style={{ color: "var(--bz-text-2)" }}>
              {bulkTargets.length} to publish
            </span>
          )}
          <div
            className="w-px h-4"
            style={{ background: "var(--surface-raised)" }}
          />
          <button
            onClick={handleBulkPublish}
            disabled={bulkPublishing}
            className="text-[11px] font-bold px-4 py-1.5 rounded-xl transition-all duration-300 hover:shadow-[0_4px_20px_-4px_var(--bz-accent-glow)] disabled:opacity-50"
            style={{
              background:
                "linear-gradient(135deg, color-mix(in srgb, var(--bz-accent) 20%, transparent) 0%, color-mix(in srgb, var(--bz-accent) 10%, transparent) 100%)",
              color: "var(--bz-accent)",
              border:
                "1px solid color-mix(in srgb, var(--bz-accent) 25%, transparent)",
            }}
          >
            Publish all
          </button>
          <button
            onClick={() => setSelectedItems(new Set())}
            className="text-[11px] px-3 py-1.5 rounded-xl transition-all hover:bg-white/[0.06]"
            style={{ color: "var(--bz-text-2)" }}
          >
            Deselect
          </button>
        </div>
      )}

      {/* Preview Dialog */}
      <Dialog
        open={!!previewItem}
        onOpenChange={(open) => !open && setPreviewItem(null)}
      >
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-2xl">{previewItem?.title}</DialogTitle>
            <DialogDescription>
              {previewItem && (
                <div
                  className="flex items-center gap-4 text-sm mt-2"
                  style={{ color: "var(--bz-text-2)" }}
                >
                  <span>
                    {new Date(previewItem.detected_at).toLocaleDateString(
                      "en-US",
                      {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                      },
                    )}
                  </span>
                  <span>•</span>
                  <span>
                    {(previewItem as any).source_name || previewItem.source}
                  </span>
                  <span>•</span>
                  <span style={{ color: "var(--bz-accent)" }}>
                    {detectionKind(previewItem.detection_type)}
                  </span>
                </div>
              )}
            </DialogDescription>
          </DialogHeader>
          {previewItem?.cover_image &&
            (/^(https?:\/\/|data:)/i.test(previewItem.cover_image) ? (
              <div className="w-full h-64 rounded-lg overflow-hidden mb-4">
                <img
                  src={previewItem.cover_image}
                  alt={previewItem.title}
                  className="w-full h-full object-cover"
                />
              </div>
            ) : /^covers\/[^/]+$/.test(previewItem.cover_image) ? (
              // An uploaded cover is a staging-relative path ('covers/<id>.jpg');
              // the backend serves it to a signed-in session through the proxy.
              <CoverPreview
                // one remount per item, so a failed load never sticks to the next
                key={previewItem.id}
                src={`/api/intel/staging/${encodeURIComponent(previewItem.type)}/${encodeURIComponent(previewItem.id)}/cover`}
                alt={previewItem.title}
              />
            ) : (
              <p
                className="text-[12px] mb-4"
                style={{ color: "var(--bz-text-2)" }}
              >
                Cover uploaded (no preview in this dialog)
              </p>
            ))}
          {previewItem?.content && (
            <div
              className="prose prose-sm max-w-none mt-4"
              style={{ color: "var(--bz-text-1)" }}
            >
              <div
                className="whitespace-pre-wrap"
                dangerouslySetInnerHTML={safeMiniMarkdown(
                  renderMiniMarkdown(previewItem.content),
                )}
              />
            </div>
          )}
          <div className="flex gap-2 mt-6">
            {!previewIsQueued && (
              <Select
                value={previewItem ? getPosition(previewItem.id) : undefined}
                onValueChange={(value) =>
                  previewItem &&
                  setPublishPosition((prev) => ({
                    ...prev,
                    [previewItem.id]: value as PublishPosition,
                  }))
                }
              >
                <SelectTrigger
                  className="w-[160px] rounded-xl"
                  style={{
                    background: "var(--surface-raised)",
                    borderColor: "var(--bz-border)",
                    color: "var(--bz-text-2)",
                  }}
                >
                  <MapPin
                    className="w-3 h-3 mr-1 shrink-0"
                    style={{ color: "var(--bz-text-3)" }}
                  />
                  <SelectValue placeholder="Choose position" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="latest">Latest</SelectItem>
                  <SelectItem value="hero_main">Hero Main</SelectItem>
                  <SelectItem value="hero_2">Hero 2</SelectItem>
                  <SelectItem value="hero_3">Hero 3</SelectItem>
                  <SelectItem value="hero_4">Hero 4</SelectItem>
                  <SelectItem value="hero_5">Hero 5</SelectItem>
                  <SelectItem value="insight_1">Insight 1</SelectItem>
                  <SelectItem value="insight_2">Insight 2</SelectItem>
                  <SelectItem value="insight_3">Insight 3</SelectItem>
                </SelectContent>
              </Select>
            )}
            <button
              className="flex-1 flex items-center justify-center gap-2 py-2 rounded-xl text-[12px] font-semibold transition-all disabled:opacity-50"
              style={{
                background:
                  "color-mix(in srgb, var(--bz-accent) 12%, transparent)",
                color: "var(--bz-accent)",
                border:
                  "1px solid color-mix(in srgb, var(--bz-accent) 20%, transparent)",
              }}
              onClick={() => previewItem && handlePublish(previewItem)}
              disabled={
                previewItem
                  ? publishingIds.has(previewItem.id) ||
                    !getPosition(previewItem.id) ||
                    previewIsQueued
                  : true
              }
            >
              {previewIsQueued ? (
                <>
                  <Check className="h-4 w-4" />
                  {previewLiveItem?.status === "published"
                    ? "Published"
                    : "Queued"}
                </>
              ) : previewItem && publishingIds.has(previewItem.id) ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Publishing...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Publish Article
                </>
              )}
            </button>
            {previewItem?.source && previewItem.source.startsWith("http") && (
              <a
                href={previewItem.source}
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-2 px-3 py-2 rounded-xl text-[12px] font-medium transition-all hover:bg-white/[0.04]"
                style={{
                  color: "var(--bz-text-2)",
                  border: "1px solid var(--bz-border)",
                }}
              >
                <ExternalLink className="h-4 w-4" />
                View Source
              </a>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* Edit Dialog */}
      {editingItem && (
        <ArticleEditor
          item={editingItem}
          open={!!editingItem}
          onOpenChange={(open) => !open && setEditingItem(null)}
          onSaved={() => {
            loadNews();
            setEditingItem(null);
          }}
        />
      )}

      {/* Cover Image Upload Dialog */}
      {coverUploadItem && (
        <CoverImageUploader
          item={coverUploadItem}
          open={!!coverUploadItem}
          onOpenChange={(open) => !open && setCoverUploadItem(null)}
          onUploaded={() => {
            loadNews();
            setCoverUploadItem(null);
          }}
        />
      )}
    </div>
  );
}
