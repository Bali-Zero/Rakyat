"use client";

import { useId, useState } from "react";
import type { VideoAspectRatio, VideoLanguage } from "@/lib/video-shorts";

export interface ZeroVideoPlayerProps {
  title: string;
  tag: string;
  headline: string;
  actionCue: string;
  durationSec: number;
  videoUrl: string | null;
  posterUrl: string | null;
  captionsUrl: string | null;
  transcript: string[];
  aspectRatio?: VideoAspectRatio;
  inLanguage?: VideoLanguage;
  embedUrl?: string | null;
  /** Above-the-fold primary player omits loading="lazy" so poster & metadata load immediately. */
  priority?: boolean;
  /** Render the transcript disclosure expanded by default (e.g. on standalone watch pages for GEO/AEO). */
  defaultOpenTranscript?: boolean;
}

function formatBriefingDuration(durationSec: number): string {
  if (durationSec < 60) return `${durationSec}s`;
  const mins = Math.floor(durationSec / 60);
  const secs = durationSec % 60;
  return secs > 0 ? `${mins}m ${String(secs).padStart(2, "0")}s` : `${mins}m`;
}

export function ZeroVideoPlayer({
  title,
  tag,
  headline,
  actionCue,
  durationSec,
  videoUrl,
  posterUrl,
  captionsUrl,
  transcript,
  aspectRatio = "9:16",
  inLanguage = "en",
  embedUrl = null,
  priority = false,
  defaultOpenTranscript = false,
}: ZeroVideoPlayerProps) {
  const [mediaError, setMediaError] = useState(false);
  const headingId = useId();
  const transcriptId = useId();

  const isWide = aspectRatio === "16:9";
  const canPlayVideo = Boolean(videoUrl) && !mediaError;
  const lazyAttr = !priority ? ({ loading: "lazy" } as Record<string, string>) : {};
  const durationLabel = formatBriefingDuration(durationSec);

  return (
    <figure className={`w-full mx-auto ${isWide ? "max-w-[680px]" : "max-w-[380px]"}`}>
      <figcaption id={headingId} className="sr-only">
        {title} ({durationSec} seconds)
      </figcaption>

      <div
        className={`relative w-full ${isWide ? "aspect-video" : "aspect-[9/16]"} rounded-2xl overflow-hidden border shadow-2xl`}
        style={{
          background: "var(--surface-ink, #0a0a0a)",
          borderColor: "var(--border-subtle, rgba(255,255,255,0.12))",
        }}
      >
        {canPlayVideo && videoUrl ? (
          <video
            {...lazyAttr}
            controls
            playsInline
            preload="metadata"
            crossOrigin="anonymous"
            width={isWide ? 1920 : 1080}
            height={isWide ? 1080 : 1920}
            poster={posterUrl ?? undefined}
            aria-labelledby={headingId}
            aria-details={transcriptId}
            onError={() => setMediaError(true)}
            className="w-full h-full object-cover"
            style={{ background: "var(--surface-ink, #0a0a0a)" }}
          >
            <source src={videoUrl} type="video/mp4" />
            {captionsUrl ? (
              <track
                src={captionsUrl}
                kind="captions"
                srcLang={inLanguage}
                label={inLanguage === "id" ? "Bahasa Indonesia" : "English"}
                default
              />
            ) : null}
          </video>
        ) : embedUrl ? (
          <iframe
            src={embedUrl}
            title={title}
            loading={priority ? "eager" : "lazy"}
            referrerPolicy="strict-origin-when-cross-origin"
            allow="accelerometer; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
            className="w-full h-full border-0"
          />
        ) : (
          <div
            className="w-full h-full flex flex-col justify-between p-6"
            style={{
              background: "var(--surface-ink, #0a0a0a)",
              color: "var(--r19-cta-ink, #ffffff)",
            }}
          >
            <div
              className="inline-flex items-center gap-2 self-start rounded px-2.5 py-1 border-l-2 text-[11px] font-bold tracking-[0.08em] uppercase opacity-95"
              style={{
                background: "var(--surface-ink-subtle, rgba(255,255,255,0.1))",
                borderColor: "var(--r19-gold, #F4C430)",
              }}
            >
              {tag}
            </div>

            <div className="space-y-4 text-center px-2">
              <div
                aria-hidden="true"
                className="w-10 h-0.5 mx-auto"
                style={{ background: "var(--r19-gold, #F4C430)" }}
              />
              <p className="text-xl font-bold leading-tight tracking-tight uppercase [text-wrap:balance]">
                {headline}
              </p>
              <p className="text-sm leading-relaxed opacity-80 [text-wrap:pretty]">
                {actionCue}
              </p>
            </div>

            <div className="text-center text-[11px] tracking-[0.14em] uppercase opacity-60">
              Bali Zero · Kerobokan · {durationLabel} Briefing
            </div>
          </div>
        )}
      </div>

      <details
        id={transcriptId}
        open={defaultOpenTranscript || undefined}
        className="mt-4 rounded-xl border border-current/15 bg-current/[0.03] px-4 py-2"
      >
        <summary className="min-h-[44px] flex items-center justify-between cursor-pointer text-sm font-semibold select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--r19-copper)]">
          <span>Read full transcript ({durationLabel})</span>
        </summary>
        <div className="pb-3 pt-1 space-y-2 text-sm leading-relaxed opacity-85 [text-wrap:pretty]">
          {transcript.map((line, index) => (
            <p key={index}>{line}</p>
          ))}
        </div>
      </details>
    </figure>
  );
}
