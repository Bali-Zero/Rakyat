"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { AlertCircle, Loader2, PlayCircle, RotateCcw, X } from "lucide-react";

import { api } from "@/lib/api";
import type {
  PortalVideoGuide,
  PortalVideoPlayPayload,
} from "@/lib/api/portal/portal.types";

interface PortalVideoGuideDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const CATEGORY_LABELS: Record<string, string> = {
  onboarding: "Getting Started",
  documents: "Documents",
  visa: "Visas & Stay Permits",
  company: "Company Setup",
  compliance: "Compliance",
  tax: "Taxes",
  billing: "Billing",
  property: "Property",
  support: "Support",
};

function formatDuration(seconds: number): string {
  const total = Math.max(1, Math.round(seconds));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return mins > 0 ? `${mins}:${String(secs).padStart(2, "0")}` : `${secs}s`;
}

export function PortalVideoGuideDrawer({
  open,
  onOpenChange,
}: PortalVideoGuideDrawerProps) {
  const [guides, setGuides] = useState<PortalVideoGuide[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [listLoaded, setListLoaded] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [playData, setPlayData] = useState<PortalVideoPlayPayload | null>(null);
  const [playLoading, setPlayLoading] = useState(false);
  const [playError, setPlayError] = useState<string | null>(null);

  const requestSeqRef = useRef(0);

  const loadGuides = useCallback(async () => {
    setListLoading(true);
    setListError(null);
    try {
      const response = await api.portal.getVideoGuides();
      setGuides(response.items);
      setListLoaded(true);
    } catch {
      setListError(
        "Unable to load video guides right now. Please try again in a moment.",
      );
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) {
      requestSeqRef.current += 1;
      setPlayData(null);
      setPlayError(null);
      setPlayLoading(false);
      setListError(null);
      return;
    }
    if (!listLoaded && !listLoading && !listError) {
      void loadGuides();
    }
  }, [open, listLoaded, listLoading, listError, loadGuides]);

  const selectGuide = useCallback(async (videoId: string) => {
    const seq = ++requestSeqRef.current;
    setSelectedId(videoId);
    setPlayData(null);
    setPlayLoading(true);
    setPlayError(null);
    try {
      const signed = await api.portal.getVideoGuidePlay(videoId);
      if (requestSeqRef.current !== seq) return;
      setPlayData(signed);
    } catch {
      if (requestSeqRef.current !== seq) return;
      setPlayError(
        "Unable to prepare video playback right now. Try again to refresh your private link.",
      );
    } finally {
      if (requestSeqRef.current === seq) {
        setPlayLoading(false);
      }
    }
  }, []);

  const handleOpenChange = (nextOpen: boolean) => {
    onOpenChange(nextOpen);
  };

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay
          className="fixed inset-0 backdrop-blur-sm z-40"
          style={{ background: "var(--surface-scrim, rgba(0, 0, 0, 0.6))" }}
        />
        <Dialog.Content
          aria-describedby="portal-video-guides-description"
          className="fixed right-0 top-0 bottom-0 w-full max-w-[540px] bg-[var(--bz-elevated)] border-l border-[var(--bz-border-accent)] z-50 flex flex-col focus:outline-none"
        >
          <div className="p-6 flex items-start justify-between gap-4 border-b border-[var(--bz-border)]">
            <div>
              <Dialog.Title className="text-lg font-medium text-[var(--tx-pure)]">
                Milestone Video Guides
              </Dialog.Title>
              <Dialog.Description
                id="portal-video-guides-description"
                className="text-xs mt-1 text-[var(--tx-secondary)]"
              >
                Short private walkthroughs for every stage of your process.
              </Dialog.Description>
            </div>
            <Dialog.Close
              type="button"
              aria-label="Close video guides"
              className="p-2 rounded hover:bg-[var(--glass-highlight)] focus:outline-none focus:ring-2 focus:ring-[var(--bz-accent-warm)]"
            >
              <X className="w-5 h-5" />
            </Dialog.Close>
          </div>

          <div className="flex-1 overflow-y-auto p-6 space-y-5">
            {selectedId && (
              <div
                className="rounded-xl border border-[var(--bz-border)] p-4 space-y-3"
                style={{ background: "var(--bz-card)" }}
              >
                {playLoading ? (
                  <div className="aspect-video rounded-lg flex items-center justify-center bg-black/20">
                    <div className="flex items-center gap-2 text-xs text-[var(--tx-secondary)]">
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Preparing private video...</span>
                    </div>
                  </div>
                ) : playError ? (
                  <div className="aspect-video rounded-lg flex flex-col items-center justify-center gap-3 p-4 text-center border border-[var(--bz-border)]">
                    <AlertCircle
                      className="w-5 h-5"
                      style={{ color: "var(--state-danger)" }}
                    />
                    <p className="text-xs text-[var(--tx-secondary)]">
                      {playError}
                    </p>
                    <button
                      type="button"
                      onClick={() => void selectGuide(selectedId)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[var(--bz-border)] hover:bg-[var(--glass-highlight)]"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      Retry playback
                    </button>
                  </div>
                ) : playData ? (
                  <div className="space-y-2">
                    <video
                      key={playData.video_id}
                      controls
                      playsInline
                      preload="metadata"
                      poster={playData.poster_url}
                      src={playData.video_url}
                      onError={() => {
                        setPlayData(null);
                        setPlayError(
                          "Your private video link expired or could not load. Refresh the link to try again.",
                        );
                      }}
                      className="w-full rounded-lg bg-black aspect-video"
                    />
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-medium text-[var(--tx-pure)]">
                        {playData.title}
                      </h3>
                      <span className="text-xs text-[var(--tx-secondary)]">
                        {formatDuration(playData.duration_sec)}
                      </span>
                    </div>
                    <p className="text-xs text-[var(--tx-secondary)]">
                      {playData.summary}
                    </p>
                  </div>
                ) : null}
              </div>
            )}

            {listLoading ? (
              <div className="py-12 flex items-center justify-center gap-2 text-xs text-[var(--tx-secondary)]">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading milestone guides...</span>
              </div>
            ) : listError ? (
              <div className="rounded-xl border border-[var(--bz-border)] p-6 text-center space-y-3">
                <AlertCircle
                  className="w-5 h-5 mx-auto"
                  style={{ color: "var(--state-danger)" }}
                />
                <p className="text-xs text-[var(--tx-secondary)]">{listError}</p>
                <button
                  type="button"
                  onClick={() => void loadGuides()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[var(--bz-border)] hover:bg-[var(--glass-highlight)]"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Try again
                </button>
              </div>
            ) : listLoaded && guides.length === 0 ? (
              <div className="rounded-xl border border-[var(--bz-border)] p-6 text-center">
                <p className="text-xs text-[var(--tx-secondary)]">
                  No video guides are available right now.
                </p>
              </div>
            ) : (
              <ul className="space-y-2.5" aria-label="Available video guides">
                {guides.map((guide) => {
                  const isActive = selectedId === guide.video_id;
                  return (
                    <li key={guide.video_id}>
                      <button
                        type="button"
                        onClick={() => void selectGuide(guide.video_id)}
                        aria-pressed={isActive}
                        className="w-full text-left rounded-xl border p-3.5 transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--bz-accent-warm)]"
                        style={{
                          background: "var(--bz-card)",
                          borderColor: isActive
                            ? "var(--bz-accent)"
                            : "var(--bz-border)",
                        }}
                      >
                        <div className="flex items-start gap-3">
                          <PlayCircle
                            className="w-5 h-5 shrink-0 mt-0.5"
                            style={{ color: "var(--bz-accent)" }}
                          />
                          <div className="flex-1 min-w-0 space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-sm font-medium text-[var(--tx-pure)]">
                                {guide.title}
                              </span>
                              <span className="text-xs shrink-0 text-[var(--tx-secondary)]">
                                {formatDuration(guide.duration_sec)}
                              </span>
                            </div>
                            <p className="text-xs text-[var(--tx-secondary)]">
                              {guide.summary}
                            </p>
                            <span className="inline-block text-xs font-medium text-[var(--bz-copper-text,var(--tx-secondary))]">
                              {CATEGORY_LABELS[guide.category] ??
                                guide.category}
                            </span>
                          </div>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
