"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Image from "next/image";
import * as Dialog from "@radix-ui/react-dialog";
import { AlertCircle, CheckCircle2, Film, Loader2, Search, Send, X } from "lucide-react";

import { api } from "@/lib/api";
import type { WaVideoClip } from "@/lib/api/whatsapp/whatsapp.types";

const SAFE_POSTER_RE =
  /^https:\/\/media\.balizero\.com\/posters\/[A-Za-z0-9/_.-]+\.jpg$/;

export interface WaVideoClipPickerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  recipientPhone?: string;
  onInsertClip: (clip: WaVideoClip) => void;
}

function formatDuration(sec: number): string {
  const rounded = Math.max(1, Math.round(sec));
  return `${rounded}s`;
}

export function WaVideoClipPicker({
  open,
  onOpenChange,
  recipientPhone,
  onInsertClip,
}: WaVideoClipPickerProps) {
  const [query, setQuery] = useState("");
  const [language, setLanguage] = useState<"" | "en" | "id">("");
  const [clips, setClips] = useState<WaVideoClip[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [sendFeedback, setSendFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  const reqSeqRef = useRef(0);

  const fetchClips = useCallback(
    async (qText: string, lang: "" | "en" | "id") => {
      const seq = ++reqSeqRef.current;
      setLoading(true);
      setLoadError(null);
      try {
        const res = await api.whatsapp.getVideoClips({
          q: qText || undefined,
          language: lang || undefined,
          limit: 12,
        });
        if (reqSeqRef.current !== seq) return;
        setClips(res.items);
        setTotal(res.total);
      } catch {
        if (reqSeqRef.current !== seq) return;
        setLoadError("Unable to load WhatsApp video clips right now.");
      } finally {
        if (reqSeqRef.current === seq) {
          setLoading(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    if (!open) {
      reqSeqRef.current += 1;
      setSendFeedback(null);
      setLoadError(null);
      return;
    }
    const timer = setTimeout(() => {
      void fetchClips(query, language);
    }, query ? 180 : 0);
    return () => clearTimeout(timer);
  }, [open, query, language, fetchClips]);

  const handleSendDirect = useCallback(
    async (clip: WaVideoClip) => {
      if (!recipientPhone || sendingId) return;
      setSendingId(clip.video_id);
      setSendFeedback(null);
      try {
        await api.whatsapp.sendVideo({
          phone: recipientPhone,
          videoId: clip.video_id,
        });
        setSendFeedback({
          kind: "success",
          text: `Sent ${clip.video_id} via WhatsApp.`,
        });
      } catch {
        setSendFeedback({
          kind: "error",
          text: `Failed to send ${clip.video_id} via WhatsApp.`,
        });
      } finally {
        setSendingId(null);
      }
    },
    [recipientPhone, sendingId],
  );

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/50 backdrop-blur-sm z-40" />
        <Dialog.Content
          aria-describedby="wa-video-picker-desc"
          className="fixed right-0 top-0 bottom-0 w-full max-w-[520px] bg-[var(--background)] border-l border-[var(--border)] z-50 flex flex-col focus:outline-none"
        >
          <div className="p-4 flex items-start justify-between gap-3 border-b border-[var(--border)]">
            <div>
              <Dialog.Title className="text-base font-semibold text-[var(--foreground)] flex items-center gap-2">
                <Film className="w-4 h-4" />
                WhatsApp Video Clips
              </Dialog.Title>
              <Dialog.Description
                id="wa-video-picker-desc"
                className="text-xs text-[var(--foreground-muted)] mt-0.5"
              >
                Insert a verified R2 clip into the composer or send directly via
                WhatsApp.
              </Dialog.Description>
            </div>
            <Dialog.Close
              type="button"
              aria-label="Close video clip picker"
              className="p-1.5 rounded hover:bg-[var(--background-secondary)]"
            >
              <X className="w-4 h-4" />
            </Dialog.Close>
          </div>

          <div className="p-3 border-b border-[var(--border)] flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--foreground-muted)]" />
              <input
                type="search"
                aria-label="Search WhatsApp video clips"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search topic (e.g. kitas, pma, epo, tax)..."
                className="w-full pl-8 pr-3 py-1.5 text-sm rounded border border-[var(--border)] bg-[var(--background-secondary)] text-[var(--foreground)]"
              />
            </div>
            <select
              aria-label="Filter clips by language"
              value={language}
              onChange={(e) =>
                setLanguage(e.target.value as "" | "en" | "id")
              }
              className="text-xs px-2.5 py-1.5 rounded border border-[var(--border)] bg-[var(--background-secondary)] text-[var(--foreground)]"
            >
              <option value="">All ({total})</option>
              <option value="en">EN</option>
              <option value="id">ID</option>
            </select>
          </div>

          {sendFeedback && (
            <div
              role={sendFeedback.kind === "error" ? "alert" : "status"}
              className={`mx-3 mt-3 px-3 py-2 rounded text-xs flex items-center gap-2 border ${
                sendFeedback.kind === "error"
                  ? "border-red-500/40 bg-red-500/10 text-red-500"
                  : "border-emerald-500/40 bg-emerald-500/10 text-emerald-600"
              }`}
            >
              {sendFeedback.kind === "error" ? (
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              )}
              <span>{sendFeedback.text}</span>
            </div>
          )}

          <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
            {loading ? (
              <div className="py-12 flex items-center justify-center gap-2 text-xs text-[var(--foreground-muted)]">
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Loading video clips...</span>
              </div>
            ) : loadError ? (
              <div className="p-6 text-center space-y-2 border border-[var(--border)] rounded-lg">
                <p className="text-xs text-red-500">{loadError}</p>
                <button
                  type="button"
                  onClick={() => void fetchClips(query, language)}
                  className="text-xs px-3 py-1.5 rounded border border-[var(--border)] hover:bg-[var(--background-secondary)]"
                >
                  Retry
                </button>
              </div>
            ) : clips.length === 0 ? (
              <p className="text-center text-xs text-[var(--foreground-muted)] py-8">
                No matching WhatsApp video clips found.
              </p>
            ) : (
              clips.map((clip) => {
                const safePoster = SAFE_POSTER_RE.test(clip.poster_url)
                  ? clip.poster_url
                  : null;
                const isSendingThis = sendingId === clip.video_id;
                return (
                  <div
                    key={clip.video_id}
                    className="flex gap-3 p-2.5 rounded-lg border border-[var(--border)] bg-[var(--background-secondary)]"
                  >
                    {safePoster ? (
                      <Image
                        src={safePoster}
                        alt=""
                        width={48}
                        height={64}
                        unoptimized
                        className="w-12 h-16 object-cover rounded bg-black shrink-0"
                      />
                    ) : (
                      <div className="w-12 h-16 rounded bg-black/20 flex items-center justify-center shrink-0">
                        <Film className="w-4 h-4 text-[var(--foreground-muted)]" />
                      </div>
                    )}
                    <div className="flex-1 min-w-0 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-[var(--foreground)] truncate">
                          {clip.video_id} · {clip.title}
                        </span>
                        <span className="text-[10px] uppercase text-[var(--foreground-muted)] shrink-0">
                          {clip.language} · {formatDuration(clip.duration_sec)}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--foreground-muted)] line-clamp-2">
                        {clip.caption}
                      </p>
                      <div className="flex items-center gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => {
                            onInsertClip(clip);
                            onOpenChange(false);
                          }}
                          className="text-xs px-2.5 py-1 rounded border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--background-secondary)]"
                        >
                          Insert text + link
                        </button>
                        {recipientPhone && (
                          <button
                            type="button"
                            disabled={sendingId !== null}
                            onClick={() => void handleSendDirect(clip)}
                            className="text-xs px-2.5 py-1 rounded bg-[var(--accent)] text-white inline-flex items-center gap-1 disabled:opacity-50"
                          >
                            {isSendingThis ? (
                              <Loader2 className="w-3 h-3 animate-spin" />
                            ) : (
                              <Send className="w-3 h-3" />
                            )}
                            Send via WhatsApp
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
